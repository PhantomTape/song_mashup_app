import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from core.analyzer import AnalysisResult


KEY_DISTANCE = {
    "C major": 0,
    "G major": 1,
    "D major": 2,
    "A major": 3,
    "E major": 4,
    "B major": 5,
    "F# major": 6,
    "C# major": 7,
    "F major": -1,
    "Bb major": -2,
    "Eb major": -3,
    "Ab major": -4,
    "A minor": 0,
    "E minor": 1,
    "B minor": 2,
    "F# minor": 3,
    "C# minor": 4,
    "G# minor": 5,
    "D# minor": 6,
    "A# minor": 7,
    "D minor": -1,
    "G minor": -2,
    "C minor": -3,
    "F minor": -4,
}

# Camelot wheel: (number 1-12, mode 'A'=minor 'B'=major). Compatible: same, ±1, relative.
CAMELOT = {
    "C major": (8, "B"),
    "G major": (9, "B"),
    "D major": (10, "B"),
    "A major": (11, "B"),
    "E major": (12, "B"),
    "B major": (1, "B"),
    "F# major": (2, "B"),
    "C# major": (3, "B"),
    "F major": (7, "B"),
    "Bb major": (6, "B"),
    "Eb major": (5, "B"),
    "Ab major": (4, "B"),
    "A minor": (8, "A"),
    "E minor": (9, "A"),
    "B minor": (10, "A"),
    "F# minor": (11, "A"),
    "C# minor": (12, "A"),
    "G# minor": (1, "A"),
    "D# minor": (2, "A"),
    "A# minor": (3, "A"),
    "D minor": (7, "A"),
    "G minor": (6, "A"),
    "C minor": (5, "A"),
    "F minor": (4, "A"),
}


@dataclass
class PlanSegment:
    base_path: str
    start: float
    end: float
    bpm: float
    key: str
    beat_interval: float
    base_stems: Dict[str, str]
    base_beats: List[float]
    overlay_path: Optional[str]
    overlay_start: Optional[float]
    overlay_end: Optional[float]
    overlay_stems: Optional[Dict[str, str]]
    overlay_beats: Optional[List[float]]
    overlay_key: Optional[str]
    transition: str
    style: str
    energy: float
    intensity: float
    target_bpm: Optional[float]
    section_label: str
    next_section_label: str
    base_section_label: str


class CompatibilityMatcher:
    def __init__(self, seed: Optional[int] = None):
        self.random = random.Random(seed)

    def build_plan(
        self,
        analyses: List[AnalysisResult],
        target_minutes: int = 10,
        intensity: float = 0.7,
        target_bpm: Optional[float] = None,
        clean_transitions: bool = False,
    ) -> List[PlanSegment]:
        if not analyses:
            return []

        sorted_tracks = sorted(analyses, key=lambda a: a.bpm)
        clustered = self._cluster_by_energy(sorted_tracks)
        section_map = self._section_map(target_minutes)
        plan = []
        target_seconds = target_minutes * 60
        elapsed = 0.0
        recent_paths: List[str] = []
        recent_styles: List[str] = []
        max_recent = 4

        current = self.random.choice(sorted_tracks)
        max_energy = max((track.energy for track in sorted_tracks), default=1.0)
        while elapsed < target_seconds:
            progress = min(1.0, elapsed / max(target_seconds, 1.0))
            section_label = self._select_section(section_map, progress)
            pool = self._select_pool(clustered, section_label, sorted_tracks)
            next_track = self._pick_next(
                current, pool, intensity, progress, max_energy, target_bpm, recent_paths
            )
            segment = self._segment_for_track(
                current, intensity, section_label
            )
            seg_duration = segment[1] - segment[0]
            next_progress = min(1.0, (elapsed + seg_duration) / max(target_seconds, 1.0))
            next_section_label = self._select_section(section_map, next_progress)
            base_section_label = self._segment_label_at(current, 0.5 * (segment[0] + segment[1]))

            overlay = self._overlay_for_pair(current, next_track, intensity)
            style = self._choose_style(intensity, section_label, next_section_label, recent_styles)

            transition = self._choose_transition(
                style, intensity, clean_transitions, section_label, next_section_label
            )

            plan.append(
                PlanSegment(
                    base_path=current.path,
                    start=segment[0],
                    end=segment[1],
                    bpm=current.bpm,
                    key=current.key,
                    beat_interval=current.beat_interval,
                    base_stems=current.stems,
                    base_beats=current.beats,
                    overlay_path=overlay[0],
                    overlay_start=overlay[1],
                    overlay_end=overlay[2],
                    overlay_stems=next_track.stems if overlay[0] else None,
                    overlay_beats=next_track.beats if overlay[0] else None,
                    overlay_key=next_track.key if overlay[0] else None,
                    transition=transition,
                    style=style,
                    energy=current.energy,
                    intensity=intensity,
                    target_bpm=target_bpm,
                    section_label=section_label,
                    next_section_label=next_section_label,
                    base_section_label=base_section_label,
                )
            )

            recent_paths = [current.path] + recent_paths[: max_recent - 1]
            recent_styles = [style] + recent_styles[: max_recent - 1]
            elapsed += seg_duration
            current = next_track
        return plan

    def build_best_of(
        self,
        analyses: List[AnalysisResult],
        variants: int,
        target_minutes: int = 10,
        intensity: float = 0.7,
        target_bpm: Optional[float] = None,
        clean_transitions: bool = False,
    ) -> Tuple[List[PlanSegment], float]:
        best_plan: List[PlanSegment] = []
        best_score = -1.0
        for _ in range(max(1, variants)):
            plan = self.build_plan(
                analyses,
                target_minutes=target_minutes,
                intensity=intensity,
                target_bpm=target_bpm,
                clean_transitions=clean_transitions,
            )
            score = self.score_plan(plan)
            if score > best_score:
                best_score = score
                best_plan = plan
        return best_plan, best_score

    def score_plan(self, plan: List[PlanSegment]) -> float:
        if len(plan) < 2:
            return 0.0
        bpm_scores = []
        key_scores = []
        energy_scores = []
        transition_scores = []
        variety_bonus = 1.0
        for i, (prev, nxt) in enumerate(zip(plan, plan[1:])):
            bpm_score = 1.0 - abs(prev.bpm - nxt.bpm) / max(prev.bpm, nxt.bpm, 1.0)
            bpm_scores.append(bpm_score)
            key_scores.append(self._camelot_compatibility(prev.key, nxt.key))
            energy_scores.append(1.0 if nxt.energy >= prev.energy * 0.95 else 0.6)
            next_sec = getattr(nxt, "next_section_label", "") or ""
            if next_sec == "peak" and prev.transition == "riser":
                transition_scores.append(1.0)
            elif next_sec in ("release", "outro") and prev.transition in ("fade", "filter_sweep"):
                transition_scores.append(1.0)
            else:
                transition_scores.append(0.85)
            if i >= 2 and plan[i - 2].style == plan[i - 1].style == prev.style:
                variety_bonus *= 0.85
        bpm_avg = sum(bpm_scores) / len(bpm_scores)
        key_avg = sum(key_scores) / len(key_scores)
        energy_avg = sum(energy_scores) / len(energy_scores)
        trans_avg = sum(transition_scores) / len(transition_scores)
        return variety_bonus * (
            (0.4 * bpm_avg) + (0.28 * key_avg) + (0.15 * energy_avg) + (0.17 * trans_avg)
        )

    def _pick_next(
        self,
        current: AnalysisResult,
        analyses: List[AnalysisResult],
        intensity: float,
        progress: float,
        max_energy: float,
        target_bpm: Optional[float],
        recent_paths: List[str],
    ) -> AnalysisResult:
        scored = []
        for candidate in analyses:
            if candidate.path == current.path:
                continue
            score = self._score_pair(
                current, candidate, intensity, progress, max_energy, target_bpm, recent_paths
            )
            scored.append((score, candidate))
        if not scored:
            return current
        scores = np.array([max(score, 0.01) for score, _ in scored])
        weights = scores / scores.sum()
        choice = self.random.choices([c for _, c in scored], weights=weights, k=1)[0]
        return choice

    def _score_pair(
        self,
        a: AnalysisResult,
        b: AnalysisResult,
        intensity: float,
        progress: float,
        max_energy: float,
        target_bpm: Optional[float],
        recent_paths: List[str],
    ) -> float:
        bpm_score = 1.0 - abs(a.bpm - b.bpm) / max(a.bpm, b.bpm, 1.0)
        key_score = self._camelot_compatibility(a.key, b.key)
        energy_score = self._energy_similarity(a.energy_profile, b.energy_profile)
        timbre_score = self._timbre_similarity(a, b)
        flow_bonus = 1.0 if b.energy >= (a.energy * 0.9) else 0.7
        energy_target = self._energy_target(progress)
        energy_norm = (b.energy / max_energy) if max_energy else 0.5
        energy_shape = 1.0 - min(1.0, abs(energy_norm - energy_target))
        bpm_target_score = self._target_bpm_score(b.bpm, target_bpm)
        repetition_penalty = 0.4 if b.path in recent_paths else 1.0
        groove_bonus = 0.5 + 0.5 * b.groove_strength
        return repetition_penalty * (
            (0.24 * bpm_score)
            + (0.22 * key_score)
            + (0.11 * energy_score)
            + (0.11 * timbre_score)
            + (0.09 * flow_bonus)
            + (0.09 * energy_shape)
            + (0.07 * bpm_target_score)
            + (0.07 * groove_bonus)
        )

    def _key_compatibility(self, key_a: str, key_b: str) -> float:
        dist_a = KEY_DISTANCE.get(key_a, 0)
        dist_b = KEY_DISTANCE.get(key_b, 0)
        circle_dist = abs(dist_a - dist_b)
        return max(0.0, 1.0 - (circle_dist / 7.0))

    def _camelot_compatibility(self, key_a: str, key_b: str) -> float:
        c_a = CAMELOT.get(key_a)
        c_b = CAMELOT.get(key_b)
        if not c_a or not c_b:
            return self._key_compatibility(key_a, key_b)
        num_a, mode_a = c_a
        num_b, mode_b = c_b
        if num_a == num_b and mode_a == mode_b:
            return 1.0
        if num_a == num_b and mode_a != mode_b:
            return 0.95
        num_diff = min(abs(num_a - num_b), 12 - abs(num_a - num_b))
        if num_diff == 1:
            return 0.92
        if num_diff == 2:
            return 0.75
        return max(0.0, 0.6 - num_diff * 0.08)

    def _energy_similarity(self, a: List[float], b: List[float]) -> float:
        if not a or not b:
            return 0.5
        min_len = min(len(a), len(b))
        a_arr = np.array(a[:min_len])
        b_arr = np.array(b[:min_len])
        if np.std(a_arr) == 0 or np.std(b_arr) == 0:
            return 0.5
        corr = np.corrcoef(a_arr, b_arr)[0, 1]
        if not np.isfinite(corr):
            return 0.5
        return float((corr + 1) / 2)

    def _segment_label_at(self, analysis: AnalysisResult, time: float) -> str:
        for label, start, end in getattr(analysis, "segment_labels", []) or []:
            if start <= time < end:
                return label
        if time < analysis.duration * 0.15:
            return "intro"
        if time > analysis.duration * 0.85:
            return "outro"
        return "verse"

    def _segment_for_track(
        self, analysis: AnalysisResult, intensity: float, section_label: str
    ) -> Tuple[float, float]:
        duration = analysis.duration
        phrase_sec = 8 * 4 * analysis.beat_interval
        segment_length = min(25 + (intensity * 35), duration)
        segment_length = max(phrase_sec * 0.5, min(segment_length, phrase_sec * 2))
        n_phrases = max(1, int(segment_length / phrase_sec))
        segment_length = n_phrases * phrase_sec
        segment_length = min(segment_length, duration)

        segment_labels = getattr(analysis, "segment_labels", []) or []
        matching = [(lbl, s, e) for lbl, s, e in segment_labels if lbl == section_label or (section_label == "build" and lbl in ("build", "verse")) or (section_label == "peak" and lbl in ("drop", "chorus", "build")) or (section_label == "outro" and lbl in ("outro", "break", "verse"))]
        if matching:
            lbl, start, end = self.random.choice(matching)
            if end - start >= segment_length * 0.7:
                start = max(0.0, start)
                end = min(duration, start + segment_length)
            else:
                start = max(0.0, (start + end) * 0.5 - segment_length * 0.5)
                end = min(duration, start + segment_length)
        else:
            structure = analysis.structure
            if section_label == "peak" and "chorus" in structure:
                start, end = structure["chorus"]
            elif "verse" in structure:
                start, end = structure["verse"]
            else:
                start, end = 0.0, min(duration, segment_length)
            if end - start > segment_length:
                start = max(0.0, end - segment_length)
            end = min(duration, start + segment_length)

        aligned_start = self._align_to_phrase(
            analysis.beats, analysis.beat_interval, start
        )
        return (aligned_start, min(duration, aligned_start + segment_length))

    def _overlay_for_pair(
        self, base: AnalysisResult, overlay: AnalysisResult, intensity: float
    ) -> Tuple[Optional[str], Optional[float], Optional[float]]:
        if intensity < 0.35:
            return (None, None, None)
        overlay_length = min(20 + intensity * 20, overlay.duration)
        start = max(0.0, overlay.duration * self.random.uniform(0.2, 0.7))
        aligned_start = self._align_to_beat(overlay.beats, start)
        end = min(overlay.duration, aligned_start + overlay_length)
        return (overlay.path, aligned_start, end)

    def _choose_style(
        self,
        intensity: float,
        section_label: str,
        next_section_label: str,
        recent_styles: List[str],
    ) -> str:
        avoid = []
        if len(recent_styles) >= 2 and recent_styles[0] == recent_styles[1]:
            avoid = [recent_styles[0]]
        pool = ["full_transition", "vocal_overlay", "drop_mash", "beat_swap"]
        if next_section_label == "peak" and intensity >= 0.6:
            pool = ["drop_mash", "vocal_overlay", "beat_swap", "full_transition"]
        elif section_label == "build" and intensity >= 0.5:
            pool = ["vocal_overlay", "full_transition", "drop_mash"]
        elif section_label in ("release", "outro"):
            pool = ["full_transition", "vocal_overlay"]
        pool = [p for p in pool if p not in avoid]
        if not pool:
            pool = ["full_transition"]
        if intensity >= 0.75:
            return self.random.choice(pool)
        if intensity >= 0.45:
            return self.random.choice([p for p in pool if p != "beat_swap"] or pool)
        return "full_transition"

    def _align_to_beat(self, beats: List[float], time_point: float) -> float:
        if not beats:
            return time_point
        return min(beats, key=lambda b: abs(b - time_point))

    def _align_to_phrase(
        self, beats: List[float], beat_interval: float, time_point: float
    ) -> float:
        if not beats or beat_interval <= 0:
            return time_point
        phrase = beat_interval * 8.0
        aligned = round(time_point / phrase) * phrase
        return self._align_to_beat(beats, aligned)

    def _choose_transition(
        self,
        style: str,
        intensity: float,
        clean_transitions: bool,
        section_label: str,
        next_section_label: str,
    ) -> str:
        if clean_transitions:
            if next_section_label in ("release", "outro"):
                return self.random.choice(["fade", "filter_sweep"])
            return self.random.choice(["fade", "echo", "filter_sweep"])
        if next_section_label == "peak" and style in ("drop_mash", "vocal_overlay"):
            return "riser"
        if style == "drop_mash":
            return "riser"
        if section_label == "peak" and next_section_label in ("release", "outro"):
            return self.random.choice(["filter_sweep", "fade", "reverse_swell"])
        if intensity >= 0.75:
            return self.random.choice(["stutter", "filter_sweep", "echo", "tape_stop"])
        if intensity >= 0.5:
            return self.random.choice(["fade", "echo", "filter_sweep", "reverse_swell"])
        return "fade"

    def _timbre_similarity(self, a: AnalysisResult, b: AnalysisResult) -> float:
        if not a.spectral_centroid or not b.spectral_centroid:
            return 0.5
        a_centroid = float(np.mean(a.spectral_centroid))
        b_centroid = float(np.mean(b.spectral_centroid))
        centroid_score = 1.0 - (abs(a_centroid - b_centroid) / max(a_centroid, b_centroid, 1.0))

        if not a.spectral_contrast or not b.spectral_contrast:
            contrast_score = 0.5
        else:
            a_contrast = float(np.mean(a.spectral_contrast))
            b_contrast = float(np.mean(b.spectral_contrast))
            contrast_score = 1.0 - (abs(a_contrast - b_contrast) / max(a_contrast, b_contrast, 1.0))

        return max(0.0, min(1.0, (centroid_score * 0.6) + (contrast_score * 0.4)))

    def _energy_target(self, progress: float) -> float:
        if progress < 0.2:
            return 0.45
        if progress < 0.7:
            return 0.45 + (progress - 0.2) / 0.5 * 0.55
        return 1.0 - (progress - 0.7) / 0.3 * 0.4

    def _cluster_by_energy(
        self, analyses: List[AnalysisResult]
    ) -> Dict[str, List[AnalysisResult]]:
        if not analyses:
            return {"low": [], "mid": [], "high": []}
        energies = np.array([track.energy for track in analyses])
        low_th = float(np.percentile(energies, 33))
        high_th = float(np.percentile(energies, 66))
        low = [t for t in analyses if t.energy <= low_th]
        mid = [t for t in analyses if low_th < t.energy < high_th]
        high = [t for t in analyses if t.energy >= high_th]
        return {"low": low, "mid": mid, "high": high}

    def _section_map(self, minutes: int) -> List[Tuple[float, float, str]]:
        if minutes <= 10:
            return [
                (0.0, 0.2, "intro"),
                (0.2, 0.6, "build"),
                (0.6, 0.9, "peak"),
                (0.9, 1.0, "outro"),
            ]
        return [
            (0.0, 0.15, "intro"),
            (0.15, 0.45, "build"),
            (0.45, 0.75, "peak"),
            (0.75, 0.9, "release"),
            (0.9, 1.0, "outro"),
        ]

    def _select_section(self, sections: List[Tuple[float, float, str]], progress: float) -> str:
        for start, end, label in sections:
            if start <= progress < end:
                return label
        return sections[-1][2]

    def _select_pool(
        self,
        clustered: Dict[str, List[AnalysisResult]],
        section: str,
        fallback: List[AnalysisResult],
    ) -> List[AnalysisResult]:
        if section in ("intro", "release"):
            return clustered.get("low") or fallback
        if section == "build":
            return clustered.get("mid") or fallback
        if section == "peak":
            return clustered.get("high") or fallback
        if section == "outro":
            return clustered.get("low") or fallback
        return fallback

    def _target_bpm_score(self, bpm: float, target_bpm: Optional[float]) -> float:
        if not target_bpm:
            return 0.5
        return max(0.0, 1.0 - (abs(bpm - target_bpm) / max(target_bpm, 1.0)))
