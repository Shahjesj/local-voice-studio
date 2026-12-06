"""Audiobook creation: book -> per-chapter narration -> audiobook files."""

import json
from pathlib import Path

from .audio import save_audio
from .book import Book, load_book
from .tts import SAMPLE_RATE, TTSEngine


def build_audiobook(book: Book, engine: TTSEngine, output_dir,
                    chapter_voices: dict[int, str] | None = None,
                    default_voice: str = "af_heart", speed: float = 1.0,
                    pause_seconds: float = 1.0, fmt: str = "mp3",
                    progress_cb=None) -> dict:
    """Generate one audio file per chapter + a combined audiobook.

    Returns metadata dict (also written to audiobook.json).
    """
    chapter_voices = chapter_voices or {}
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("mp3", "wav"):
        raise ValueError("fmt must be 'mp3' or 'wav'")
    import numpy as np

    files, chapters_meta = [], []
    combined: list[np.ndarray] = []
    pause = np.zeros(int(SAMPLE_RATE * pause_seconds), dtype=np.float32)
    total = len(book.chapters)
    for idx, chapter in enumerate(book.chapters, 1):
        voice = chapter_voices.get(chapter.number, default_voice)
        samples, sr = engine.synthesize(chapter.text, voice=voice, speed=speed)
        name = f"{idx:02d} - Chapter_{chapter.number}_{chapter.title[:30].replace(' ', '_')}.{fmt}"
        name = "".join(c if c.isalnum() or c in "._- " else "_" for c in name)
        fpath = save_audio(samples, sr, out / name)
        seconds = len(samples) / sr
        files.append(str(fpath.name))
        chapters_meta.append({
            "number": chapter.number, "title": chapter.title,
            "voice": voice, "words": chapter.words,
            "duration_seconds": round(seconds, 2), "file": fpath.name,
        })
        combined.append(samples)
        if idx < total:
            combined.append(pause)
        if progress_cb:
            progress_cb(idx, total)
    combined_audio = np.concatenate(combined) if combined else np.zeros(0, dtype=np.float32)
    combined_name = f"00 - Full Audiobook.{fmt}"
    save_audio(combined_audio, SAMPLE_RATE, out / combined_name)
    total_seconds = len(combined_audio) / SAMPLE_RATE
    meta = {
        "title": book.title, "author": book.author,
        "chapters": chapters_meta, "files": files,
        "combined_file": combined_name,
        "total_duration_seconds": round(total_seconds, 2),
        "total_words": book.total_words, "format": fmt,
    }
    (out / "audiobook.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (out / "audiobook.m3u").write_text(
        "#EXTM3U\n" + "\n".join(files), encoding="utf-8")
    return meta


def build_audiobook_from_file(path, engine, output_dir, **kwargs) -> dict:
    return build_audiobook(load_book(path), engine, output_dir, **kwargs)
