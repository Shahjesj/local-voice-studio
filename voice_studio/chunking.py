"""Text chunking for TTS.

Kokoro handles short sentences best, so long text is split into
chunks of at most ~400 characters, always on sentence boundaries
when possible, never mid-word.
"""

import re

MAX_CHUNK_CHARS = 400

_SENTENCE_RE = re.compile(r"(?<=[.!?;:])\s+|\n+")


def split_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split text into speakable chunks."""
    text = " ".join((text or "").split())
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    sentences = _SENTENCE_RE.split(text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            # Very long sentence: split on commas, then hard-split.
            parts = re.split(r",\s+", sentence)
            for part in parts:
                for piece in _hard_split(part, max_chars):
                    if current and len(current) + 1 + len(piece) > max_chars:
                        chunks.append(current)
                        current = piece
                    else:
                        current = f"{current} {piece}".strip() if current else piece
            continue
        if current and len(current) + 1 + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip() if current else sentence
    if current:
        chunks.append(current)
    return chunks


def _hard_split(text: str, max_chars: int) -> list[str]:
    out = []
    while len(text) > max_chars:
        cut = text.rfind(" ", 0, max_chars)
        cut = cut if cut > max_chars // 2 else max_chars
        out.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        out.append(text)
    return out


def word_count(text: str) -> int:
    return len((text or "").split())


def estimated_seconds(text: str, speed: float = 1.0) -> float:
    """Rough narration time: ~150 words per minute."""
    if speed <= 0:
        raise ValueError("speed must be > 0")
    return word_count(text) / 150.0 * 60.0 / speed
