import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import librosa
import numpy as np

from core.analysis_cache import load_analysis, save_analysis, serialize_analysis
from core.stems import StemSeparator


KEY_TEMPLATES = {
    "C major": np.array([1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0]),
    "G major": np.array([0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0]),
    "D major": np.array([0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0]),
    "A major": np.array([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0]),
    "E major": np.array([0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1]),
    "B major": np.array([1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0]),
    "F# major": np.array([0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0]),
    "C# major": np.array([0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1]),
    "F major": np.array([0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0]),
    "Bb major": np.array([0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1]),
    "Eb major": np.array([1, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0]),
    "Ab major": np.array([0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0]),
    "A minor": np.array([1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0]),
    "E minor": np.array([0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0]),
    "B minor": np.array([0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0]),
    "F# minor": np.array([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0]),
    "C# minor": np.array([0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1]),
    "G# minor": np.array([1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0]),
    "D# minor": np.array([0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0]),
    "A# minor": np.array([0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1]),
    "D minor": np.array([0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0]),
    "G minor": np.array([0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1]),
    "C minor": np.array([1, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0]),
    "F minor": np.array([0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0]),
}


@dataclass
class AnalysisResult:
    path: str
    bpm: float
    key: str
    beats: List[float]
    beat_interval: float
    downbeats: List[float]
    phrase_boundaries: List[Tuple[float, float]]
    segment_labels: List[Tuple[str, float, float]]
    energy_profile: List[float]
    energy: float
    onset_strength: List[float]
    spectral_centroid: List[float]
    spectral_contrast: List[float]
    spectral_bandwidth: List[float]
    dynamic_range: float
    groove_strength: float
    structure: Dict[str, Tuple[float, float]]
    duration: float
    stems: Dict[str, str]


class AudioAnalyzer:
    def __init__(
        self, sample_rate: int = 22050, enable_stems: bool = True, use_cache: bool = True
    ):
        self.sample_rate = sample_rate
        self.stem_separator = StemSeparator() if enable_stems else None
        self.use_cache = use_cache

    def analyze(self, path: str) -> AnalysisResult:
        if self.use_cache:
            cached = load_analysis(path)
            if cached:
                def _tuples(lst):
                    if not isinstance(lst, list) or not lst:
                        return []
                    return [tuple(x) for x in lst]
                def _structure_tuples(d):
                    if not d:
                        return {"full": (0.0, cached["duration"])}
                    return {k: (float(v[0]), float(v[1])) if isinstance(v, (list, tuple)) and len(v) == 2 else v for k, v in d.items()}
                phrase_b = cached.get("phrase_boundaries", [])
                phrase_boundaries = _tuples(phrase_b) if phrase_b else []
                seg_labels = cached.get("segment_labels")
                if seg_labels and len(seg_labels) and isinstance(seg_labels[0], (list, tuple)):
                    seg_labels = [(s[0], float(s[1]), float(s[2])) for s in seg_labels]
                else:
                    seg_labels = []
                return AnalysisResult(
                    path=cached["path"],
                    bpm=cached["bpm"],
                    key=cached["key"],
                    beats=cached["beats"],
                    beat_interval=cached.get("beat_interval", 0.5),
                    downbeats=cached.get("downbeats", []),
                    phrase_boundaries=phrase_boundaries,
                    segment_labels=seg_labels,
                    energy_profile=cached["energy_profile"],
                    energy=cached["energy"],
                    onset_strength=cached.get("onset_strength", []),
                    spectral_centroid=cached.get("spectral_centroid", []),
                    spectral_contrast=cached.get("spectral_contrast", []),
                    spectral_bandwidth=cached.get("spectral_bandwidth", []),
                    dynamic_range=cached.get("dynamic_range", 0.0),
                    groove_strength=cached.get("groove_strength", 0.5),
                    structure=_structure_tuples(cached.get("structure", {"full": [0.0, cached["duration"]]})),
                    duration=cached["duration"],
                    stems=cached.get("stems", {}),
                )
        y, sr = librosa.load(path, sr=self.sample_rate, mono=True)
        duration = librosa.get_duration(y=y, sr=sr)

        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        beats = librosa.frames_to_time(beat_frames, sr=sr).tolist()
        beat_interval = self._estimate_beat_interval(beats)

        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_avg = np.mean(chroma, axis=1)
        key = self._estimate_key(chroma_avg)

        rms = librosa.feature.rms(y=y)[0]
        energy_profile = rms.tolist()
        energy = float(np.mean(rms)) if len(rms) else 0.0

        onset_env = librosa.onset.onset_strength(y=y, sr=sr)
        onset_strength = onset_env.tolist()

        centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0].tolist()
        contrast = librosa.feature.spectral_contrast(y=y, sr=sr).mean(axis=0).tolist()
        bandwidth = librosa.feature.spectral_bandwidth(y=y, sr=sr)[0].tolist()

        rms_arr = np.array(energy_profile)
        dynamic_range = float(np.std(rms_arr)) if len(rms_arr) > 1 else 0.0

        groove_strength = self._estimate_groove(beats)

        downbeats = self._estimate_downbeats(beats)
        phrase_boundaries = self._estimate_phrase_boundaries(downbeats, beat_interval)

        structure = self._estimate_structure(energy_profile, onset_strength, duration)
        segment_labels = self._estimate_segment_labels(
            energy_profile, onset_strength, duration, phrase_boundaries
        )

        stems = self._separate_stems(path)

        result = AnalysisResult(
            path=path,
            bpm=float(np.asarray(tempo).flat[0]),
            key=key,
            beats=beats,
            beat_interval=beat_interval,
            downbeats=downbeats,
            phrase_boundaries=phrase_boundaries,
            segment_labels=segment_labels,
            energy_profile=energy_profile,
            energy=energy,
            onset_strength=onset_strength,
            spectral_centroid=centroid,
            spectral_contrast=contrast,
            spectral_bandwidth=bandwidth,
            dynamic_range=dynamic_range,
            groove_strength=groove_strength,
            structure=structure,
            duration=float(duration),
            stems=stems,
        )
        if self.use_cache:
            save_analysis(path, serialize_analysis(result))
        return result

    def _estimate_key(self, chroma_avg: np.ndarray) -> str:
        norm = chroma_avg / (np.linalg.norm(chroma_avg) + 1e-9)
        best_key = "Unknown"
        best_score = -math.inf
        for key_name, template in KEY_TEMPLATES.items():
            template_norm = template / (np.linalg.norm(template) + 1e-9)
            score = float(np.dot(norm, template_norm))
            if score > best_score:
                best_key = key_name
                best_score = score
        return best_key

    def _estimate_structure(
        self, energy_profile: List[float], onset_strength: List[float], duration: float
    ) -> Dict[str, Tuple[float, float]]:
        if not energy_profile:
            return {"full": (0.0, duration)}

        energy = np.array(energy_profile)
        peaks = np.percentile(energy, 80)
        onset = np.array(onset_strength) if onset_strength else energy
        onset_peaks = np.percentile(onset, 85)
        segments = []
        window = max(1, len(energy) // 8)
        for idx in range(0, len(energy), window):
            seg_energy = float(np.mean(energy[idx : idx + window]))
            segments.append(seg_energy)

        total = len(segments)
        section_duration = duration / max(1, total)
        structure = {}
        for i, seg_energy in enumerate(segments):
            start = i * section_duration
            end = min(duration, (i + 1) * section_duration)
            if i == 0:
                label = "intro"
            elif i == total - 1:
                label = "outro"
            elif seg_energy >= peaks or (i < len(onset) and onset[i] >= onset_peaks):
                label = "chorus"
            else:
                label = "verse"
            if label not in structure:
                structure[label] = (start, end)
        return structure

    def _separate_stems(self, path: str) -> Dict[str, str]:
        if not self.stem_separator:
            return {}
        return self.stem_separator.separate(path)

    def _estimate_beat_interval(self, beats: List[float]) -> float:
        if len(beats) < 2:
            return 0.5
        intervals = np.diff(np.array(beats))
        return float(np.median(intervals)) if len(intervals) else 0.5

    def _estimate_downbeats(self, beats: List[float]) -> List[float]:
        if len(beats) < 4:
            return beats[:1] if beats else []
        return [beats[i] for i in range(0, len(beats), 4)]

    def _estimate_phrase_boundaries(
        self, downbeats: List[float], beat_interval: float
    ) -> List[Tuple[float, float]]:
        if len(downbeats) < 2:
            return []
        phrase_len = 8
        boundaries = []
        for i in range(0, len(downbeats) - phrase_len, phrase_len):
            start = downbeats[i]
            end = downbeats[min(i + phrase_len, len(downbeats) - 1)]
            if end > start:
                boundaries.append((start, end))
        return boundaries

    def _estimate_groove(self, beats: List[float]) -> float:
        if len(beats) < 4:
            return 0.5
        intervals = np.diff(np.array(beats))
        if np.mean(intervals) <= 0:
            return 0.5
        consistency = 1.0 - min(1.0, float(np.std(intervals)) / np.mean(intervals))
        return max(0.0, consistency)

    def _estimate_segment_labels(
        self,
        energy_profile: List[float],
        onset_strength: List[float],
        duration: float,
        phrase_boundaries: List[Tuple[float, float]],
    ) -> List[Tuple[str, float, float]]:
        if not phrase_boundaries:
            return [("verse", 0.0, duration)]
        energy = np.array(energy_profile)
        onset = np.array(onset_strength) if onset_strength else energy
        n_frames = len(energy)
        if n_frames == 0:
            return [("verse", 0.0, duration)]

        labels = []
        for start, end in phrase_boundaries:
            start_idx = int(start / duration * n_frames)
            end_idx = int(end / duration * n_frames)
            start_idx = max(0, min(start_idx, n_frames - 1))
            end_idx = max(start_idx + 1, min(end_idx, n_frames))
            seg_energy = float(np.mean(energy[start_idx:end_idx]))
            seg_onset = float(np.mean(onset[start_idx:end_idx])) if len(onset) >= end_idx else seg_energy
            p75_e = np.percentile(energy, 75)
            p25_e = np.percentile(energy, 25)
            if start < duration * 0.1:
                label = "intro"
            elif end > duration * 0.9:
                label = "outro"
            elif seg_energy >= p75_e and seg_onset >= np.percentile(onset, 70):
                label = "drop"
            elif seg_energy <= p25_e:
                label = "break"
            elif seg_energy >= np.percentile(energy, 55) and start_idx > 0 and energy[start_idx - 1] < seg_energy:
                label = "build"
            elif seg_energy >= p75_e * 0.85:
                label = "chorus"
            else:
                label = "verse"
            labels.append((label, start, end))
        return labels
