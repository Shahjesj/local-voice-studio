"""Pre-installed voice previews.

Every curated Kokoro voice has a short sample WAV bundled with
the app in voice_studio/previews/<voice>.wav, generated at build
time. Pressing "Preview voice" plays that file instantly — no
generation, no waiting. Only a voice with no bundled preview
falls back to generating one once and caching it.
"""

from pathlib import Path

BUNDLED_DIR = Path(__file__).resolve().parent / "previews"


def bundled_preview_path(voice_id: str):
    path = BUNDLED_DIR / f"{voice_id}.wav"
    return path if path.exists() else None


def bundled_preview_ids() -> list[str]:
    return sorted(p.stem for p in BUNDLED_DIR.glob("*.wav"))


def get_preview(voice_id: str, engine=None):
    """Return the preview WAV path for a voice.

    Bundled file first (instant, no engine call). Otherwise
    generate with the given engine and cache it under
    ~/.voice-studio/previews/<voice>.wav.
    """
    bundled = bundled_preview_path(voice_id)
    if bundled is not None:
        return bundled
    if engine is None:
        raise ValueError(f"No bundled preview for voice {voice_id!r} and no engine given.")
    from .audio import save_wav
    from .voices import preview_text_for

    samples, sr = engine.synthesize(preview_text_for(voice_id), voice=voice_id, speed=1.0)
    cache = Path.home() / ".voice-studio" / "previews" / f"{voice_id}.wav"
    save_wav(samples, sr, cache)
    return cache
