import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional

from PyQt5.QtCore import QObject, Qt, QThread, QTimer, pyqtSignal, QUrl
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QMenu,
    QPushButton,
    QProgressBar,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QComboBox,
    QCheckBox,
    QGroupBox,
)

from core.analyzer import AudioAnalyzer
from core.matcher import CompatibilityMatcher
from core.mixer import MixerRenderer
from core.plan_export import export_plan_json, export_plan_text
from core.presets import PRESETS
from core.utils import filter_supported, find_audio_files
from ui.theme import PLAY_NEXUS_QSS


class DroppableFileList(QListWidget):
    """List widget that accepts drag-and-drop of audio files and Delete to remove."""

    filesDropped = pyqtSignal(list)
    removeSelectedRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        paths = []
        for u in urls:
            if u.isLocalFile():
                p = u.toLocalFile()
                if p and (p.lower().endswith((".mp3", ".wav", ".flac", ".ogg", ".m4a")) or os.path.isdir(p)):
                    if os.path.isdir(p):
                        paths.extend(find_audio_files(p))
                    else:
                        paths.append(p)
        paths = filter_supported(paths) if paths else []
        if paths:
            self.filesDropped.emit(paths)
        event.acceptProposedAction()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.removeSelectedRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class MashupWorker(QObject):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(str, str, float)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(
        self,
        files: List[str],
        output_path: str,
        length_minutes: int,
        intensity: float,
        variants: int,
        target_bpm: Optional[int],
        enable_stems: bool,
        use_cache: bool,
        clean_transitions: bool,
        sidechain: bool,
        pitch_shift_overlays: bool,
        limiter_strength: float,
        output_format: str,
        output_bitrate: Optional[str],
        seed: Optional[int],
    ):
        super().__init__()
        self.files = files
        self.output_path = output_path
        self.length_minutes = length_minutes
        self.intensity = intensity
        self.variants = variants
        self.target_bpm = target_bpm
        self.enable_stems = enable_stems
        self.use_cache = use_cache
        self.clean_transitions = clean_transitions
        self.sidechain = sidechain
        self.pitch_shift_overlays = pitch_shift_overlays
        self.limiter_strength = limiter_strength
        self.output_format = output_format
        self.output_bitrate = output_bitrate
        self.seed = seed
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            # Phase 1: parallel analysis with per-file progress (5% -> 40%)
            n = len(self.files)
            analyzer = AudioAnalyzer(enable_stems=self.enable_stems, use_cache=self.use_cache)
            analyses: List[Optional[object]] = [None] * n
            done = 0
            with ThreadPoolExecutor(max_workers=max(1, min(4, n))) as pool:
                futures = {pool.submit(analyzer.analyze, path): i for i, path in enumerate(self.files)}
                for fut in as_completed(futures):
                    if self._cancelled:
                        self.cancelled.emit()
                        return
                    i = futures[fut]
                    analyses[i] = fut.result()
                    done += 1
                    pct = 5 + int(35 * done / n)
                    name = os.path.basename(self.files[i])
                    self.progress.emit(pct, f"Analyzing {done}/{n}: {name}")

            analyses = [a for a in analyses if a is not None]
            if len(analyses) < 2:
                self.failed.emit("Need at least two tracks analyzed successfully.")
                return
            if self._cancelled:
                self.cancelled.emit()
                return

            self.progress.emit(40, "Matching compatible segments")
            matcher = CompatibilityMatcher(seed=self.seed)
            if self.variants > 1:
                plan, _ = matcher.build_best_of(
                    analyses,
                    variants=self.variants,
                    target_minutes=self.length_minutes,
                    intensity=self.intensity,
                    target_bpm=self.target_bpm,
                    clean_transitions=self.clean_transitions,
                )
            else:
                plan = matcher.build_plan(
                    analyses,
                    target_minutes=self.length_minutes,
                    intensity=self.intensity,
                    target_bpm=self.target_bpm,
                    clean_transitions=self.clean_transitions,
                )
            if self._cancelled:
                self.cancelled.emit()
                return

            score = matcher.score_plan(plan)
            report = self._build_report(plan, score)

            # Export plan files next to output
            plan_txt = plan_json = ""
            try:
                plan_txt = export_plan_text(plan, score, self.output_path)
                plan_json = export_plan_json(plan, score, self.output_path)
            except Exception:
                pass
            if plan_txt:
                report += "\n\nPlan saved: " + plan_txt
                if plan_json:
                    report += ", " + plan_json

            self.progress.emit(70, "Rendering mashup")
            renderer = MixerRenderer(
                target_bpm=self.target_bpm,
                sidechain=self.sidechain,
                pitch_shift_overlays=self.pitch_shift_overlays,
                limiter_strength=self.limiter_strength,
            )
            result = renderer.render(plan)
            if self._cancelled:
                self.cancelled.emit()
                return

            self.progress.emit(85, "Exporting mix")
            renderer.export(
                result,
                self.output_path,
                format_name=self.output_format,
                bitrate=self.output_bitrate,
            )

            self.progress.emit(100, "Complete")
            self.finished.emit(self.output_path, report, score)
        except Exception as exc:
            if self._cancelled:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))

    def _build_report(self, plan, score: float) -> str:
        if not plan:
            return "No plan generated."
        styles = {}
        transitions = {}
        sections = {}
        base_labels = {}
        bpms = []
        for seg in plan:
            styles[seg.style] = styles.get(seg.style, 0) + 1
            transitions[seg.transition] = transitions.get(seg.transition, 0) + 1
            sections[seg.section_label] = sections.get(seg.section_label, 0) + 1
            bl = getattr(seg, "base_section_label", "")
            if bl:
                base_labels[bl] = base_labels.get(bl, 0) + 1
            bpms.append(seg.bpm)

        bpm_min = min(bpms) if bpms else 0
        bpm_max = max(bpms) if bpms else 0
        lines = [
            f"Plan score: {score:.2f}",
            f"BPM range: {bpm_min:.1f} - {bpm_max:.1f}",
            f"Mix arc: {sections}",
            f"Segment labels: {base_labels}" if base_labels else "",
            f"Styles: {styles}",
            f"Transitions: {transitions}",
        ]
        return "\n".join(l for l in lines if l)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Play Nexus Mashup Lab")
        self.setMinimumSize(1100, 700)

        self.setStyleSheet(PLAY_NEXUS_QSS)

        self.files: List[str] = []
        self.output_path: Optional[str] = None
        self.player = QMediaPlayer(self)

        self._build_ui()
        QTimer.singleShot(300, self._show_disclaimer)

    def _build_ui(self) -> None:
        main_widget = QWidget()
        layout = QVBoxLayout(main_widget)

        header = QLabel("Play Nexus Mashup Lab")
        header.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f0ff;")
        layout.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_input_tab(), "Input Songs")
        self.tabs.addTab(self._build_settings_tab(), "Settings")
        self.tabs.addTab(self._build_generate_tab(), "Generate")
        self.tabs.addTab(self._build_preview_tab(), "Preview")

        layout.addWidget(self.tabs)
        self.setCentralWidget(main_widget)

    def _build_input_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        button_row = QHBoxLayout()
        add_button = QPushButton("Add Audio Files")
        add_button.clicked.connect(self._add_files)
        folder_button = QPushButton("Load Folder")
        folder_button.clicked.connect(self._add_folder)
        clear_button = QPushButton("Clear List")
        clear_button.clicked.connect(self._clear_files)

        button_row.addWidget(add_button)
        button_row.addWidget(folder_button)
        button_row.addWidget(clear_button)
        layout.addLayout(button_row)

        hint = QLabel("Drag & drop audio files here, or use buttons above. Right-click or Delete to remove.")
        hint.setStyleSheet("color: rgba(0, 240, 255, 0.8); font-size: 11px;")
        layout.addWidget(hint)

        self.file_list = DroppableFileList()
        self.file_list.setAcceptDrops(True)
        self.file_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self._file_list_context_menu)
        self.file_list.filesDropped.connect(self._on_files_dropped)
        self.file_list.removeSelectedRequested.connect(self._remove_selected_files)
        self.file_list.setSelectionMode(QListWidget.ExtendedSelection)
        layout.addWidget(self.file_list)

        return tab

    def _build_settings_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        basics = QGroupBox("Mix Basics")
        basics_layout = QVBoxLayout(basics)

        length_row = QHBoxLayout()
        length_row.addWidget(QLabel("Mix Length (minutes)"))
        self.length_spin = QSpinBox()
        self.length_spin.setRange(5, 60)
        self.length_spin.setValue(12)
        length_row.addWidget(self.length_spin)
        basics_layout.addLayout(length_row)

        intensity_row = QHBoxLayout()
        intensity_row.addWidget(QLabel("Intensity"))
        self.intensity_slider = QSlider(Qt.Horizontal)
        self.intensity_slider.setRange(10, 100)
        self.intensity_slider.setValue(70)
        self.intensity_slider.valueChanged.connect(self._on_intensity_changed)
        intensity_row.addWidget(self.intensity_slider)
        self.intensity_label = QLabel("70%")
        self.intensity_label.setMinimumWidth(40)
        self.intensity_label.setStyleSheet("color: #00f0ff;")
        intensity_row.addWidget(self.intensity_label)
        basics_layout.addLayout(intensity_row)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        for preset_name in PRESETS:
            self.preset_combo.addItem(preset_name)
        self.preset_combo.setCurrentText("Tomorrowland Warm-Up")
        self.preset_combo.currentTextChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo)
        basics_layout.addLayout(preset_row)

        self.preset_label = QLabel("Preset: Tomorrowland Warm-Up")
        self.preset_label.setStyleSheet("color: #9af9ff;")
        basics_layout.addWidget(self.preset_label)

        self.notes = QTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setText(PRESETS["Tomorrowland Warm-Up"].description)
        basics_layout.addWidget(self.notes)

        layout.addWidget(basics)

        engine = QGroupBox("Engine Options")
        engine_layout = QVBoxLayout(engine)

        options_row = QHBoxLayout()
        self.stems_checkbox = QCheckBox("Enable Stem Separation (Demucs)")
        self.stems_checkbox.setChecked(True)
        self.cache_checkbox = QCheckBox("Use Analysis Cache")
        self.cache_checkbox.setChecked(True)
        self.clean_checkbox = QCheckBox("Clean Transitions (no noise FX)")
        self.clean_checkbox.setChecked(True)
        self.sidechain_checkbox = QCheckBox("Sidechain Ducking")
        self.sidechain_checkbox.setChecked(True)
        self.pitch_checkbox = QCheckBox("Pitch Shift Overlays")
        self.pitch_checkbox.setChecked(True)
        options_row.addWidget(self.stems_checkbox)
        options_row.addWidget(self.cache_checkbox)
        options_row.addWidget(self.clean_checkbox)
        engine_layout.addLayout(options_row)

        options_row2 = QHBoxLayout()
        options_row2.addWidget(self.sidechain_checkbox)
        options_row2.addWidget(self.pitch_checkbox)
        engine_layout.addLayout(options_row2)

        bpm_row = QHBoxLayout()
        bpm_row.addWidget(QLabel("Target BPM"))
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(80, 160)
        self.bpm_spin.setValue(PRESETS["Tomorrowland Warm-Up"].target_bpm)
        bpm_row.addWidget(self.bpm_spin)
        engine_layout.addLayout(bpm_row)

        variant_row = QHBoxLayout()
        variant_row.addWidget(QLabel("Variants (auto-pick best)"))
        self.variants_spin = QSpinBox()
        self.variants_spin.setRange(1, 5)
        self.variants_spin.setValue(3)
        variant_row.addWidget(self.variants_spin)
        engine_layout.addLayout(variant_row)

        limiter_row = QHBoxLayout()
        limiter_row.addWidget(QLabel("Limiter Strength"))
        self.limiter_slider = QSlider(Qt.Horizontal)
        self.limiter_slider.setRange(0, 100)
        self.limiter_slider.setValue(70)
        self.limiter_slider.valueChanged.connect(self._on_limiter_changed)
        limiter_row.addWidget(self.limiter_slider)
        self.limiter_label = QLabel("70%")
        self.limiter_label.setMinimumWidth(40)
        self.limiter_label.setStyleSheet("color: #00f0ff;")
        limiter_row.addWidget(self.limiter_label)
        engine_layout.addLayout(limiter_row)

        seed_row = QHBoxLayout()
        seed_row.addWidget(QLabel("Random Seed (0 = random)"))
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(0, 9999)
        self.seed_spin.setValue(0)
        seed_row.addWidget(self.seed_spin)
        engine_layout.addLayout(seed_row)

        layout.addWidget(engine)

        output = QGroupBox("Output Quality")
        output_layout = QVBoxLayout(output)
        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("Format"))
        self.format_combo = QComboBox()
        self.format_combo.addItems(["mp3", "wav"])
        self.format_combo.currentTextChanged.connect(self._format_changed)
        format_row.addWidget(self.format_combo)
        output_layout.addLayout(format_row)

        bitrate_row = QHBoxLayout()
        bitrate_row.addWidget(QLabel("MP3 Bitrate"))
        self.bitrate_combo = QComboBox()
        self.bitrate_combo.addItems(["128k", "192k", "256k", "320k"])
        self.bitrate_combo.setCurrentText("320k")
        bitrate_row.addWidget(self.bitrate_combo)
        output_layout.addLayout(bitrate_row)
        self._format_changed(self.format_combo.currentText())

        layout.addWidget(output)

        return tab

    def _build_generate_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        output_row = QHBoxLayout()
        self.output_line = QLineEdit()
        self.output_line.setPlaceholderText("Output path (e.g., C:\\mixes\\festival_mix.mp3)")
        browse_output = QPushButton("Choose Output")
        browse_output.clicked.connect(self._choose_output)
        output_row.addWidget(self.output_line)
        output_row.addWidget(browse_output)
        layout.addLayout(output_row)

        gen_row = QHBoxLayout()
        self.generate_button = QPushButton("Generate Mashup")
        self.generate_button.clicked.connect(self._start_generation)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel_generation)
        self.cancel_button.setEnabled(False)
        gen_row.addWidget(self.generate_button)
        gen_row.addWidget(self.cancel_button)
        layout.addLayout(gen_row)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.status_label = QLabel("Ready to generate.")
        layout.addWidget(self.status_label)

        return tab

    def _build_preview_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.preview_label = QLabel("No mix generated yet.")
        layout.addWidget(self.preview_label)

        controls = QHBoxLayout()
        play_button = QPushButton("Play")
        play_button.clicked.connect(self._play_preview)
        stop_button = QPushButton("Stop")
        stop_button.clicked.connect(self._stop_preview)
        open_folder = QPushButton("Open Output Folder")
        open_folder.clicked.connect(self._open_output_folder)
        controls.addWidget(play_button)
        controls.addWidget(stop_button)
        controls.addWidget(open_folder)
        layout.addLayout(controls)

        self.report_box = QTextEdit()
        self.report_box.setReadOnly(True)
        self.report_box.setPlaceholderText("Mix report will appear here after export.")
        layout.addWidget(self.report_box)

        return tab

    def _add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Audio Files", "", "Audio Files (*.mp3 *.wav *.flac *.ogg *.m4a)"
        )
        if not files:
            return
        supported = filter_supported(files)
        self.files.extend(supported)
        self._refresh_file_list()

    def _on_files_dropped(self, paths: List[str]) -> None:
        self.files.extend(paths)
        self._refresh_file_list()

    def _remove_selected_files(self) -> None:
        rows = sorted({i.row() for i in self.file_list.selectedIndexes()}, reverse=True)
        for row in rows:
            if 0 <= row < len(self.files):
                self.files.pop(row)
        self._refresh_file_list()

    def _file_list_context_menu(self, pos) -> None:
        menu = QMenu(self)
        remove = menu.addAction("Remove selected")
        remove_all = menu.addAction("Clear all")
        action = menu.exec_(self.file_list.mapToGlobal(pos))
        if action == remove:
            self._remove_selected_files()
        elif action == remove_all:
            self._clear_files()

    def _on_intensity_changed(self, value: int) -> None:
        self.intensity_label.setText(f"{value}%")

    def _on_limiter_changed(self, value: int) -> None:
        self.limiter_label.setText(f"{value}%")

    def _clear_files(self) -> None:
        self.files = []
        self._refresh_file_list()

    def _refresh_file_list(self) -> None:
        self.file_list.clear()
        for path in self.files:
            self.file_list.addItem(path)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder")
        if not folder:
            return
        found = find_audio_files(folder)
        if not found:
            QMessageBox.information(self, "No Audio", "No supported audio files found.")
            return
        self.files.extend(found)
        self._refresh_file_list()

    def _choose_output(self) -> None:
        fmt = self.format_combo.currentText()
        filters = "MP3 Files (*.mp3);;WAV Files (*.wav)" if fmt == "mp3" else "WAV Files (*.wav);;MP3 Files (*.mp3)"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Mashup", "", filters
        )
        if path:
            self.output_line.setText(path)
            self.output_path = path
            self.preview_label.setText(f"Output: {path}")
            if os.path.isfile(path):
                self._load_preview(path)

    def _start_generation(self) -> None:
        if len(self.files) < 2:
            QMessageBox.warning(self, "Need More Tracks", "Add at least two audio files.")
            return
        output_path = self.output_line.text().strip()
        if not output_path:
            QMessageBox.warning(self, "Output Needed", "Choose an output path.")
            return
        output_path = self._normalize_output_path(output_path)
        if not output_path:
            return
        self.output_line.setText(output_path)
        self.output_path = output_path
        intensity = self.intensity_slider.value() / 100.0
        length = self.length_spin.value()
        variants = self.variants_spin.value()
        preset = PRESETS.get(self.preset_combo.currentText())
        target_bpm = self.bpm_spin.value() if preset else None
        enable_stems = self.stems_checkbox.isChecked()
        use_cache = self.cache_checkbox.isChecked()
        clean_transitions = self.clean_checkbox.isChecked()
        sidechain = self.sidechain_checkbox.isChecked()
        pitch_shift_overlays = self.pitch_checkbox.isChecked()
        limiter_strength = self.limiter_slider.value() / 100.0
        output_format = self.format_combo.currentText()
        output_bitrate = self.bitrate_combo.currentText() if output_format == "mp3" else None
        seed = self.seed_spin.value() or None

        if output_format == "mp3" and not self._ffmpeg_available():
            QMessageBox.critical(
                self,
                "FFmpeg Missing",
                "FFmpeg is required to export MP3. Install FFmpeg and add it to PATH.",
            )
            return

        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        self.generate_button.setEnabled(False)
        self.progress.setValue(0)
        self.status_label.setText("Starting generation...")

        self.thread = QThread()
        self.worker = MashupWorker(
            self.files,
            output_path,
            length,
            intensity,
            variants,
            target_bpm,
            enable_stems,
            use_cache,
            clean_transitions,
            sidechain,
            pitch_shift_overlays,
            limiter_strength,
            output_format,
            output_bitrate,
            seed,
        )
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._update_progress)
        self.worker.finished.connect(self._generation_finished)
        self.worker.failed.connect(self._generation_failed)
        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.worker.cancelled.connect(self.thread.quit)
        self.worker.cancelled.connect(self._generation_cancelled)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()
        self.cancel_button.setEnabled(True)

    def _update_progress(self, value: int, message: str) -> None:
        self.progress.setValue(value)
        self.status_label.setText(message)

    def _generation_finished(self, output_path: str, report: str, score: float) -> None:
        self.generate_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.progress.setValue(100)
        self.status_label.setText("Mashup exported successfully.")
        self.preview_label.setText(f"Ready: {output_path}")
        self.report_box.setText(report)
        self._load_preview(output_path)

    def _generation_failed(self, message: str) -> None:
        self.generate_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.status_label.setText("Generation failed.")
        QMessageBox.critical(self, "Error", message)

    def _generation_cancelled(self) -> None:
        self.generate_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.status_label.setText("Cancelled.")
        self.progress.setValue(0)

    def _cancel_generation(self) -> None:
        if hasattr(self, "worker") and self.worker is not None:
            self.worker.cancel()

    def _load_preview(self, path: str) -> None:
        url = QUrl.fromLocalFile(path)
        self.player.setMedia(QMediaContent(url))

    def _play_preview(self) -> None:
        path = self.output_line.text().strip() or self.output_path
        if not path or not os.path.isfile(path):
            return
        self._load_preview(path)
        self.player.play()

    def _stop_preview(self) -> None:
        self.player.stop()

    def _open_output_folder(self) -> None:
        if not self.output_path:
            return
        folder = os.path.dirname(self.output_path)
        if not folder or not os.path.isdir(folder):
            return
        try:
            import subprocess
            if os.name == "nt":
                os.startfile(folder)
            elif os.name == "posix":
                subprocess.run(["open", folder] if sys.platform == "darwin" else ["xdg-open", folder], check=False)
        except Exception:
            pass

    def _apply_preset(self, preset_name: str) -> None:
        preset = PRESETS.get(preset_name)
        if not preset:
            return
        self.preset_label.setText(f"Preset: {preset.name}")
        self.notes.setText(preset.description)
        self.intensity_slider.setValue(int(preset.intensity * 100))
        self.bpm_spin.setValue(preset.target_bpm)

    def _format_changed(self, fmt: str) -> None:
        self.bitrate_combo.setEnabled(fmt == "mp3")

    def _normalize_output_path(self, path: str) -> Optional[str]:
        _, ext = os.path.splitext(path)
        fmt = self.format_combo.currentText()
        if ext.lower() in (".mp3", ".wav"):
            fmt = ext.lower().lstrip(".")
            self.format_combo.setCurrentText(fmt)
        else:
            path = f"{path}.{fmt}"
        return path

    def _ffmpeg_available(self) -> bool:
        return bool(shutil.which("ffmpeg") or shutil.which("ffmpeg.exe"))

    def _show_disclaimer(self) -> None:
        settings = QSettings("Play Nexus", "Mashup Lab")
        if settings.value("hide_legal_disclaimer", False, type=bool):
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("Legal Notice")
        msg.setText(
            "Use only audio you own or have rights to use. This app does not "
            "download or fetch copyrighted material."
        )
        msg.setIcon(QMessageBox.Information)
        dont_show = QCheckBox("Don't show this again")
        msg.setCheckBox(dont_show)
        msg.exec_()
        if dont_show.isChecked():
            settings.setValue("hide_legal_disclaimer", True)
