from typing import Dict, List, Optional, Tuple

from pydub import AudioSegment, effects
from pydub.generators import WhiteNoise

from core.matcher import PlanSegment
from core.utils import load_audio_segment, normalize_audio, apply_ceiling


class MixerRenderer:
    def __init__(
        self,
        target_dbfs: float = -16.0,
        target_bpm: Optional[float] = None,
        sidechain: bool = True,
        pitch_shift_overlays: bool = True,
        limiter_strength: float = 1.0,
    ):
        self.target_dbfs = target_dbfs
        self.target_bpm = target_bpm
        self.sidechain = sidechain
        self.pitch_shift_overlays = pitch_shift_overlays
        self.limiter_strength = limiter_strength

    def render(self, plan: List[PlanSegment]) -> AudioSegment:
        if not plan:
            return AudioSegment.silent(duration=1000)

        timeline = AudioSegment.silent(duration=0)
        for segment in plan:
            base = self._build_base(segment)
            overlay = self._build_overlay(segment)

            if overlay:
                position = self._overlay_position(segment)
                if segment.style in ("vocal_overlay", "drop_mash"):
                    base = base - 5
                if self.sidechain:
                    base = self._sidechain_duck(base, segment.beat_interval)
                base = base.overlay(overlay, position=position)

            if segment.transition == "fade":
                base = base.fade_in(400).fade_out(400)
            elif segment.transition == "echo":
                base = self._add_echo(base)
            elif segment.transition == "riser":
                riser = self._apply_riser(1800)
                base = base.overlay(riser, position=max(0, len(base) - 1800))
            elif segment.transition == "tape_stop":
                base = self._apply_tape_stop(base)
            elif segment.transition == "reverse_swell":
                base = self._apply_reverse_swell(base)

            if len(timeline) == 0:
                timeline = base
            else:
                timeline = timeline.append(base, crossfade=900)

        timeline = timeline.apply_gain(-4.0)
        if self.limiter_strength > 0:
            ratio = 2.0 + (self.limiter_strength * 2.0)
            threshold = -18.0 + (self.limiter_strength * 3.0)
            timeline = effects.compress_dynamic_range(
                timeline, threshold=threshold, ratio=ratio, attack=10, release=150
            )
        timeline = apply_ceiling(timeline, ceiling_dbfs=-2.0)
        if timeline.dBFS < -18.0:
            timeline = timeline.apply_gain(-14.0 - timeline.dBFS)
        return timeline

    def _load_segment(self, path: str, start: float, end: float) -> AudioSegment:
        audio = load_audio_segment(path)
        start_ms = max(0, int(start * 1000))
        end_ms = max(start_ms + 1, int(end * 1000))
        return audio[start_ms:end_ms]

    def _build_base(self, segment: PlanSegment) -> AudioSegment:
        if segment.style in ("vocal_overlay", "drop_mash", "beat_swap"):
            stems = segment.base_stems or {}
            if stems:
                drums = self._load_stem_slice(stems, "drums", segment.start, segment.end)
                bass = self._load_stem_slice(stems, "bass", segment.start, segment.end)
                other = self._load_stem_slice(stems, "other", segment.start, segment.end)
                vocals = self._load_stem_slice(stems, "vocals", segment.start, segment.end)

                if segment.style == "beat_swap":
                    base = self._mix_parts([other, vocals])
                elif segment.style == "drop_mash":
                    base = self._mix_parts([drums, bass, other])
                else:
                    base = self._mix_parts([drums, bass, other])
            else:
                base = self._load_segment(segment.base_path, segment.start, segment.end)
        else:
            base = self._load_segment(segment.base_path, segment.start, segment.end)

        base = self._match_bpm(base, segment.bpm)
        base = normalize_audio(base, self.target_dbfs)
        base = self._apply_pre_fx(base, segment)
        return base.fade_in(800).fade_out(1200)

    def _build_overlay(self, segment: PlanSegment) -> Optional[AudioSegment]:
        if not segment.overlay_path or segment.overlay_start is None or segment.overlay_end is None:
            return None

        if segment.style == "beat_swap" and segment.overlay_stems:
            drums = self._load_stem_slice(
                segment.overlay_stems, "drums", segment.overlay_start, segment.overlay_end
            )
            bass = self._load_stem_slice(
                segment.overlay_stems, "bass", segment.overlay_start, segment.overlay_end
            )
            overlay = self._mix_parts([drums, bass])
        elif segment.style in ("vocal_overlay", "drop_mash") and segment.overlay_stems:
            vocals = self._load_stem_slice(
                segment.overlay_stems, "vocals", segment.overlay_start, segment.overlay_end
            )
            overlay = vocals
        else:
            overlay = self._load_segment(
                segment.overlay_path, segment.overlay_start, segment.overlay_end
            )

        overlay = self._match_bpm(overlay, segment.bpm)
        overlay = normalize_audio(overlay, self.target_dbfs - 4.0)
        if self.pitch_shift_overlays:
            overlay = self._maybe_pitch_shift(overlay, segment.overlay_key, segment.key)
        overlay = self._apply_overlay_fx(overlay, segment)
        return overlay.fade_in(500).fade_out(500)

    def _load_stem_slice(
        self, stems: Dict[str, str], name: str, start: float, end: float
    ) -> Optional[AudioSegment]:
        path = stems.get(name)
        if not path:
            return None
        return self._load_segment(path, start, end)

    def _mix_parts(self, parts: List[Optional[AudioSegment]]) -> AudioSegment:
        base = AudioSegment.silent(duration=0)
        for part in parts:
            if part:
                if len(base) == 0:
                    base = part
                else:
                    base = base.overlay(part)
        if len(base) == 0:
            base = AudioSegment.silent(duration=1000)
        return base

    def _match_bpm(self, segment: AudioSegment, bpm: float) -> AudioSegment:
        if not self.target_bpm or bpm <= 0:
            return segment
        ratio = self.target_bpm / bpm
        ratio = max(0.8, min(1.25, ratio))
        if abs(ratio - 1.0) < 0.03:
            return segment
        return segment.speedup(playback_speed=ratio, chunk_size=50, crossfade=10)

    def _overlay_position(self, segment: PlanSegment) -> int:
        beats = segment.base_beats
        if not beats:
            return 0
        target_time = segment.start
        aligned = min(beats, key=lambda b: abs(b - target_time))
        position = max(0.0, aligned - segment.start)
        return int(position * 1000)

    def _apply_pre_fx(self, segment: AudioSegment, plan: PlanSegment) -> AudioSegment:
        if plan.transition == "stutter":
            return self._apply_stutter(segment, plan.beat_interval)
        if plan.transition == "filter_sweep":
            return self._apply_filter_sweep(segment)
        return segment

    def _apply_overlay_fx(self, segment: AudioSegment, plan: PlanSegment) -> AudioSegment:
        if plan.transition == "riser":
            return segment
        if plan.style == "vocal_overlay":
            return segment.apply_gain(-1)
        return segment

    def _apply_stutter(self, segment: AudioSegment, beat_interval: float) -> AudioSegment:
        slice_ms = max(80, int(beat_interval * 1000))
        if slice_ms >= len(segment):
            return segment
        tail = segment[-slice_ms:]
        stutter = tail + (tail - 2) + (tail - 4) + (tail - 6)
        return segment[:-slice_ms] + stutter

    def _apply_filter_sweep(self, segment: AudioSegment) -> AudioSegment:
        sweep_ms = min(2500, len(segment))
        head = segment[:-sweep_ms]
        tail = segment[-sweep_ms:]
        low = tail.low_pass_filter(400).apply_gain(-2)
        mid = tail.low_pass_filter(1800)
        blend = low.overlay(mid, position=int(sweep_ms * 0.4))
        return head + blend

    def _apply_riser(self, duration_ms: int, gain_db: float = -32) -> AudioSegment:
        noise = WhiteNoise().to_audio_segment(duration=duration_ms).apply_gain(gain_db)
        noise = noise.high_pass_filter(300).low_pass_filter(8000)
        noise = noise.fade_in(duration_ms).fade_out(150)
        return noise

    def _apply_tape_stop(self, segment: AudioSegment) -> AudioSegment:
        stop_ms = min(800, len(segment))
        if stop_ms < 50:
            return segment
        head = segment[:-stop_ms]
        tail = segment[-stop_ms:]
        steps = 5
        chunk = max(1, stop_ms // steps)
        slowed = AudioSegment.silent(duration=0)
        for i in range(steps):
            piece = tail[i * chunk : (i + 1) * chunk]
            rate = int(piece.frame_rate * (1 - (i / steps) * 0.6))
            piece = piece._spawn(piece.raw_data, overrides={"frame_rate": rate})
            piece = piece.set_frame_rate(segment.frame_rate)
            slowed += piece
        return head + slowed.fade_out(200)

    def _apply_reverse_swell(self, segment: AudioSegment) -> AudioSegment:
        swell_ms = min(1200, len(segment))
        head = segment[:-swell_ms]
        tail = segment[-swell_ms:]
        rev = tail.reverse().fade_in(swell_ms).fade_out(150).apply_gain(-2)
        blended = tail.overlay(rev)
        return head + blended

    def _sidechain_duck(self, segment: AudioSegment, beat_interval: float) -> AudioSegment:
        if beat_interval <= 0:
            return segment
        interval_ms = int(beat_interval * 1000)
        if interval_ms <= 0:
            return segment
        duck_ms = max(120, int(interval_ms * 0.35))
        result = AudioSegment.silent(duration=0)
        position = 0
        while position < len(segment):
            chunk = segment[position : position + interval_ms]
            if len(chunk) == 0:
                break
            ducked = chunk[:duck_ms].apply_gain(-3) + chunk[duck_ms:]
            result += ducked
            position += interval_ms
        return result

    def _maybe_pitch_shift(
        self, segment: AudioSegment, overlay_key: Optional[str], base_key: str
    ) -> AudioSegment:
        if not overlay_key or not base_key:
            return segment
        overlay_pc = self._key_to_pitch_class(overlay_key)
        base_pc = self._key_to_pitch_class(base_key)
        if overlay_pc is None or base_pc is None:
            return segment
        semitones = self._nearest_semitone_shift(overlay_pc, base_pc)
        if abs(semitones) <= 1:
            return segment
        return self._pitch_shift(segment, semitones)

    def _key_to_pitch_class(self, key_name: str) -> Optional[int]:
        key_root = key_name.split()[0].strip()
        mapping = {
            "C": 0,
            "C#": 1,
            "Db": 1,
            "D": 2,
            "D#": 3,
            "Eb": 3,
            "E": 4,
            "F": 5,
            "F#": 6,
            "Gb": 6,
            "G": 7,
            "G#": 8,
            "Ab": 8,
            "A": 9,
            "A#": 10,
            "Bb": 10,
            "B": 11,
        }
        return mapping.get(key_root)

    def _nearest_semitone_shift(self, src: int, dst: int) -> int:
        diff = (dst - src) % 12
        if diff > 6:
            diff -= 12
        return diff

    def _pitch_shift(self, segment: AudioSegment, semitones: int) -> AudioSegment:
        try:
            import librosa
            import numpy as np
        except Exception:
            return segment

        channels = segment.channels
        sample_width = segment.sample_width
        frame_rate = segment.frame_rate
        samples = np.array(segment.get_array_of_samples()).astype(np.float32)
        if channels > 1:
            samples = samples.reshape((-1, channels)).T
        else:
            samples = samples.reshape((1, -1))

        shifted_channels = []
        for ch in samples:
            shifted = librosa.effects.pitch_shift(ch, sr=frame_rate, n_steps=semitones)
            shifted_channels.append(shifted)

        stacked = np.vstack(shifted_channels).T
        stacked = np.clip(stacked, -1.0, 1.0)
        if sample_width == 2:
            int_samples = (stacked * 32767).astype(np.int16)
        else:
            int_samples = (stacked * 2147483647).astype(np.int32)

        raw = int_samples.tobytes()
        return AudioSegment(
            data=raw,
            sample_width=sample_width,
            frame_rate=frame_rate,
            channels=channels,
        )

    def _add_echo(self, segment: AudioSegment) -> AudioSegment:
        echo = segment - 6
        delayed = AudioSegment.silent(duration=150) + echo
        combined = segment.overlay(delayed)
        return combined

    def export(
        self,
        segment: AudioSegment,
        output_path: str,
        format_name: str,
        bitrate: Optional[str] = None,
    ) -> None:
        export_kwargs = {"format": format_name}
        if bitrate and format_name.lower() == "mp3":
            export_kwargs["bitrate"] = bitrate
        segment.export(output_path, **export_kwargs)
