"""Dictation: microphone recording + file-based dictation.

Two paths, documented honestly:
- Microphone: records with sounddevice if it is installed and a
  microphone is present. In a headless sandbox there is usually no
  microphone, so this path reports that clearly instead of failing
  silently.
- File dictation: drop any audio/video file and it is transcribed
  immediately — this always works, and is what the tests use.
"""

from pathlib import Path

from .transcribe import SUPPORTED_AUDIO, Transcript, transcribe_file


def microphone_available() -> bool:
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        return any(d.get("max_input_channels", 0) > 0 for d in devices)
    except Exception:
        return False


def record_microphone(seconds: float, output_path, sample_rate: int = 16000) -> Path:
    """Record `seconds` from the default microphone to a WAV file."""
    if seconds <= 0:
        raise ValueError("seconds must be > 0")
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "Microphone recording needs sounddevice: pip install sounddevice"
        ) from exc
    if not microphone_available():
        raise RuntimeError("No microphone found on this computer.")
    audio = sd.rec(int(seconds * sample_rate), samplerate=sample_rate,
                   channels=1, dtype="float32")
    sd.wait()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), audio, sample_rate)
    return out


def dictate_file(path, model_name: str = "tiny", language: str | None = None) -> Transcript:
    """Dictation from an audio/video file (always works)."""
    p = Path(path)
    if not p.exists():
        raise ValueError(f"Audio file not found: {path}")
    if p.suffix.lower() not in SUPPORTED_AUDIO:
        raise ValueError(f"Unsupported audio type {p.suffix!r}")
    return transcribe_file(p, model_name=model_name, language=language)
