"""Audio file helpers: save WAV/MP3, measure, play (best effort)."""

import subprocess
from pathlib import Path

import numpy as np


def save_wav(samples: np.ndarray, sample_rate: int, path) -> Path:
    import soundfile as sf

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.asarray(samples, dtype=np.float32), sample_rate)
    return path


def save_mp3(samples: np.ndarray, sample_rate: int, path, wav_tmp=None) -> Path:
    """Encode MP3 via ffmpeg (WAV first, then convert)."""
    path = Path(path)
    tmp = Path(wav_tmp) if wav_tmp else path.with_suffix(".tmp.wav")
    save_wav(samples, sample_rate, tmp)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-codec:a", "libmp3lame",
         "-q:a", "3", str(path)],
        check=True,
    )
    if tmp != path.with_suffix(".tmp.wav") or True:
        try:
            tmp.unlink()
        except OSError:
            pass
    return path


def save_audio(samples, sample_rate, path) -> Path:
    path = Path(path)
    if path.suffix.lower() == ".mp3":
        return save_mp3(samples, sample_rate, path)
    return save_wav(samples, sample_rate, path)


def rms(samples: np.ndarray) -> float:
    a = np.asarray(samples, dtype=np.float64)
    return float(np.sqrt(np.mean(a ** 2))) if a.size else 0.0


def duration_seconds(samples: np.ndarray, sample_rate: int) -> float:
    return len(samples) / sample_rate if sample_rate else 0.0


def play_file(path) -> bool:
    """Play an audio file with ffplay if available; False if not."""
    try:
        subprocess.run(
            ["ffplay", "-nodisp", "-autoexit", "-v", "error", str(path)],
            check=True, timeout=600,
        )
        return True
    except Exception:
        return False


def wav_info(path):
    """(sample_rate, frames, seconds) for a WAV file."""
    import soundfile as sf

    info = sf.info(str(path))
    return info.samplerate, int(info.frames), float(info.duration)
