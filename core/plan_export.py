"""Export mashup plan to text and JSON for sharing and reference."""
import json
import os
from dataclasses import asdict
from typing import Any, Dict, List

from core.matcher import PlanSegment


def _to_native(obj: Any) -> Any:
    """Convert numpy/types to native Python for JSON."""
    try:
        import numpy as np
        if isinstance(obj, (np.floating, np.integer)):
            return float(obj) if isinstance(obj, np.floating) else int(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
    except ImportError:
        pass
    if isinstance(obj, dict):
        return {k: _to_native(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_native(x) for x in obj]
    return obj


def segment_to_serializable(seg: PlanSegment) -> Dict[str, Any]:
    """Convert PlanSegment to JSON-serializable dict (trim long arrays for readability)."""
    d = asdict(seg)
    # Keep beat counts but not full arrays in JSON to keep file size reasonable
    d["base_beat_count"] = len(seg.base_beats)
    d["overlay_beat_count"] = len(seg.overlay_beats) if seg.overlay_beats else 0
    d.pop("base_beats", None)
    d.pop("overlay_beats", None)
    return _to_native(d)


def export_plan_text(plan: List[PlanSegment], score: float, output_path: str) -> str:
    """Write human-readable plan to <output_base>_plan.txt. Returns path written."""
    base, _ = os.path.splitext(output_path)
    path = f"{base}_plan.txt"
    lines = [
        "Play Nexus Mashup Lab — Mix Plan",
        "=" * 50,
        f"Plan score: {score:.2f}",
        f"Segments: {len(plan)}",
        "",
    ]
    for i, seg in enumerate(plan, 1):
        dur = seg.end - seg.start
        lines.append(
            f"{i}. {os.path.basename(seg.base_path)} | {seg.start:.1f}s–{seg.end:.1f}s ({dur:.1f}s) | "
            f"BPM {seg.bpm:.1f} | {seg.key} | {seg.transition} | {seg.style} | {seg.section_label}"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def export_plan_json(plan: List[PlanSegment], score: float, output_path: str) -> str:
    """Write full plan (serializable) to <output_base>_plan.json. Returns path written."""
    base, _ = os.path.splitext(output_path)
    path = f"{base}_plan.json"
    data = {
        "score": _to_native(score),
        "segment_count": len(plan),
        "segments": [segment_to_serializable(seg) for seg in plan],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return path
