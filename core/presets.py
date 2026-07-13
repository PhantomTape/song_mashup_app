from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class MashupPreset:
    name: str
    target_bpm: int
    intensity: float
    description: str


PRESETS: Dict[str, MashupPreset] = {
    "Tomorrowland Warm-Up": MashupPreset(
        name="Tomorrowland Warm-Up",
        target_bpm=128,
        intensity=0.78,
        description="High-energy build with vocal hooks, drop emphasis, and fast transitions.",
    ),
    "Festival Opener": MashupPreset(
        name="Festival Opener",
        target_bpm=124,
        intensity=0.62,
        description="Smooth energy climb with clean blends and tasteful overlays.",
    ),
    "Pop Crossover": MashupPreset(
        name="Pop Crossover",
        target_bpm=118,
        intensity=0.55,
        description="Pop-forward mashups with vocal clarity and wider key tolerance.",
    ),
}
