"""Kokoro-82M text-to-speech engine (local, offline after first download).

First run downloads kokoro-v1.0.onnx (~311 MB) + voices-v1.0.bin
(~27 MB) from the official kokoro-onnx GitHub release and caches
them. After that everything works offline. The engine also reuses a
model already downloaded by the sibling ClingoVoice project, so
users of both apps do not download 338 MB twice.
"""

import os
import urllib.request
from pathlib import Path

import numpy as np

from .chunking import split_text
from .voices import voice_lang

MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/"
    "download/model-files-v1.0/kokoro-v1.0.onnx"
)
VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/"
    "download/model-files-v1.0/voices-v1.0.bin"
)
MODEL_FILE = "kokoro-v1.0.onnx"
VOICES_FILE = "voices-v1.0.bin"
SAMPLE_RATE = 24000

# espeak-ng (used by kokoro-onnx's tokenizer) does not know the
# ISO code "zh" for Mandarin — it wants "cmn". Map here, at the
# kokoro call only, so the rest of the app keeps using "zh".
ESPEAK_LANG_MAP = {"zh": "cmn"}


def default_model_dir() -> Path:
    env = os.environ.get("VOICE_STUDIO_MODEL_DIR")
    if env:
        return Path(env).expanduser()
    here = Path(__file__).resolve().parent.parent / "models"
    if (here / MODEL_FILE).exists():
        return here
    sibling = (
        Path.home() / "workspace" / "job-projects"
        / "clingovoice-desktop" / "models"
    )
    if (sibling / MODEL_FILE).exists():
        return sibling
    return Path.home() / ".cache" / "voice-studio" / "models"


def _download(url: str, dest: Path, progress_cb=None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".download")

    def hook(block_num, block_size, total_size):
        if progress_cb and total_size:
            progress_cb(min(block_num * block_size, total_size), total_size)

    urllib.request.urlretrieve(url, tmp, reporthook=hook if progress_cb else None)
    tmp.replace(dest)


def _granular_stretch(samples: np.ndarray, target_len: int) -> np.ndarray:
    """Time-stretch by granular overlap-add (Hann grains, hop W/4).

    Stretches without changing pitch: grains keep their waveform,
    only their spacing changes. Crude (no waveform-similarity
    search), so it sounds slightly phasey on large stretches — good
    enough for a small pitch knob, not a studio corrector.
    """
    x = np.asarray(samples, dtype=np.float64)
    if len(x) < 2 or target_len <= 0:
        return np.asarray(samples, dtype=np.float32)
    window = 1024
    hop_in = window // 4
    ratio = target_len / len(x)
    hop_out = max(1, int(round(hop_in * ratio)))
    out = np.zeros(target_len + window, dtype=np.float64)
    env = np.zeros(target_len + window, dtype=np.float64)
    win = np.hanning(window)
    pos_out = 0
    pos_in = 0
    while pos_in + window <= len(x) and pos_out + window <= len(out):
        out[pos_out:pos_out + window] += x[pos_in:pos_in + window] * win
        env[pos_out:pos_out + window] += win
        pos_out += hop_out
        pos_in += hop_in
    nz = env > 1e-6
    out[nz] /= env[nz]
    return out[:target_len].astype(np.float32)


def pitch_shift(samples: np.ndarray, semitones: float) -> np.ndarray:
    """Pitch shift that keeps the original length.

    Resample to change the pitch (which also changes the duration),
    then granular-stretch back to the original length. Good for
    small shifts (±6 semitones); larger shifts sound more artificial.
    This is an offline effect, not a studio corrector.
    """
    if not semitones:
        return samples
    factor = 2.0 ** (semitones / 12.0)
    n = len(samples)
    if n < 2:
        return samples
    resampled_len = max(2, int(n / factor))
    resampled = np.interp(np.linspace(0, 1, resampled_len),
                          np.linspace(0, 1, n), samples)
    return _granular_stretch(resampled, n)


def apply_volume(samples: np.ndarray, volume: float) -> np.ndarray:
    return np.clip(np.asarray(samples, dtype=np.float32) * float(volume), -1.0, 1.0).astype(np.float32)


def fit_to_duration(samples: np.ndarray, target_seconds: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Stretch/pad audio to a target duration (used for dubbing).

    Short audio is padded with silence; long audio is time-stretched
    with linear interpolation. Never cuts words off mid-sentence.
    """
    target = max(1, int(target_seconds * sample_rate))
    if len(samples) == target:
        return samples.astype(np.float32)
    if len(samples) < target:
        return np.concatenate([samples, np.zeros(target - len(samples), dtype=np.float32)])
    return np.interp(np.linspace(0, 1, target), np.linspace(0, 1, len(samples)), samples).astype(np.float32)


class TTSEngine:
    def __init__(self, model_dir=None, progress_cb=None):
        self.model_dir = Path(model_dir) if model_dir else default_model_dir()
        self.progress_cb = progress_cb
        self._kokoro = None

    @property
    def model_path(self) -> Path:
        return self.model_dir / MODEL_FILE

    @property
    def voices_path(self) -> Path:
        return self.model_dir / VOICES_FILE

    def model_ready(self) -> bool:
        return self.model_path.exists() and self.voices_path.exists()

    def ensure_model(self, progress_cb=None) -> None:
        cb = progress_cb or self.progress_cb
        if not self.voices_path.exists():
            _download(VOICES_URL, self.voices_path, cb)
        if not self.model_path.exists():
            _download(MODEL_URL, self.model_path, cb)

    def _load(self):
        if self._kokoro is None:
            self.ensure_model()
            from kokoro_onnx import Kokoro

            self._kokoro = Kokoro(str(self.model_path), str(self.voices_path))
        return self._kokoro

    def all_voices(self) -> list[str]:
        return sorted(self._load().get_voices())

    def synthesize(self, text, voice="af_heart", speed=1.0, pitch_semitones=0.0,
                   volume=0.8, lang=None, progress_cb=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("No text to synthesize.")
        if not 0.5 <= speed <= 2.0:
            raise ValueError("speed must be between 0.5 and 2.0")
        kokoro = self._load()
        lang = lang or voice_lang(voice)
        lang = ESPEAK_LANG_MAP.get(lang, lang)
        chunks = split_text(text)
        parts: list[np.ndarray] = []
        gap = np.zeros(int(SAMPLE_RATE * 0.15), dtype=np.float32)
        for i, chunk in enumerate(chunks):
            samples, _sr = kokoro.create(chunk, voice=voice, speed=float(speed), lang=lang)
            parts.append(np.asarray(samples, dtype=np.float32))
            if i < len(chunks) - 1:
                parts.append(gap)
            if progress_cb:
                progress_cb(i + 1, len(chunks))
        audio = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        if pitch_semitones:
            audio = pitch_shift(audio, pitch_semitones)
        return apply_volume(audio, volume), SAMPLE_RATE
