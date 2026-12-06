"""Voice design: named presets built from a base voice + tweaks.

This is NOT biometric voice cloning. A preset is a base Kokoro
voice plus speed / pitch / volume / tone settings, saved by name
and reusable anywhere in the app. The README says this plainly.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .voices import DEFAULT_VOICE, get_voice


@dataclass
class VoicePreset:
    name: str
    base_voice: str = DEFAULT_VOICE
    speed: float = 1.0
    pitch_semitones: float = 0.0
    volume: float = 0.8
    tone: str = "neutral"  # neutral | warm | bright | deep | soft
    notes: str = ""

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("Preset name cannot be empty.")
        get_voice(self.base_voice)
        if not 0.5 <= self.speed <= 2.0:
            raise ValueError("speed must be between 0.5 and 2.0")
        if not -12 <= self.pitch_semitones <= 12:
            raise ValueError("pitch must be between -12 and +12 semitones")
        if not 0.0 < self.volume <= 1.5:
            raise ValueError("volume must be between 0 and 1.5")
        if self.tone not in ("neutral", "warm", "bright", "deep", "soft"):
            raise ValueError(f"Unknown tone {self.tone!r}")

    def effective_pitch(self) -> float:
        """Tone adds a small pitch offset on top of the preset pitch."""
        return self.pitch_semitones + {
            "neutral": 0.0, "warm": -1.0, "bright": 2.0, "deep": -3.0, "soft": 1.0,
        }[self.tone]

    def describe(self) -> str:
        v = get_voice(self.base_voice)
        return (
            f"{self.name}: {v.label} at {self.speed:.2f}x, "
            f"pitch {self.effective_pitch():+.0f} st, tone {self.tone}"
        )


def default_presets_path() -> Path:
    return Path.home() / ".voice-studio" / "presets.json"


class PresetStore:
    """JSON-backed store for voice presets."""

    def __init__(self, path=None):
        self.path = Path(path) if path else default_presets_path()
        self._presets: dict[str, VoicePreset] = {}
        self.load()

    def load(self) -> None:
        self._presets = {}
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for item in data if isinstance(data, list) else []:
            try:
                p = VoicePreset(**item)
                p.validate()
                self._presets[p.name] = p
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps([asdict(p) for p in self._presets.values()], indent=2),
            encoding="utf-8",
        )

    def add(self, preset: VoicePreset) -> VoicePreset:
        preset.validate()
        self._presets[preset.name] = preset
        self.save()
        return preset

    def remove(self, name: str) -> bool:
        if name in self._presets:
            del self._presets[name]
            self.save()
            return True
        return False

    def get(self, name: str) -> VoicePreset:
        try:
            return self._presets[name]
        except KeyError:
            raise ValueError(f"No preset named {name!r}") from None

    def all(self) -> list[VoicePreset]:
        return sorted(self._presets.values(), key=lambda p: p.name.lower())

    def names(self) -> list[str]:
        return [p.name for p in self.all()]
