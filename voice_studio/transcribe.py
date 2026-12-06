"""Local transcription with faster-whisper (tiny/base, on-device).

Words come with start/end timings, so we can export SRT and VTT
subtitles as well as plain text. The model downloads once on first
use (~75 MB for tiny, ~145 MB for base) and is cached after that.
"""

from dataclasses import dataclass, field

SUPPORTED_AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".webm", ".mp4", ".mov", ".mkv"}


@dataclass
class Segment:
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class Transcript:
    segments: list[Segment] = field(default_factory=list)
    language: str = "en"
    model: str = "tiny"

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()

    @property
    def duration(self) -> float:
        return max((s.end for s in self.segments), default=0.0)


def _fmt_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_vtt_time(seconds: float) -> str:
    return _fmt_srt_time(seconds).replace(",", ".")


def to_srt(transcript: Transcript) -> str:
    lines = []
    for i, seg in enumerate(transcript.segments, 1):
        lines.append(str(i))
        lines.append(f"{_fmt_srt_time(seg.start)} --> {_fmt_srt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    return "\n".join(lines)


def to_vtt(transcript: Transcript) -> str:
    lines = ["WEBVTT", ""]
    for seg in transcript.segments:
        lines.append(f"{_fmt_vtt_time(seg.start)} --> {_fmt_vtt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    return "\n".join(lines)


def _decode_to_array(path) -> "np.ndarray":
    """Decode any audio/video file to a 16 kHz mono float32 array with
    ffmpeg — bypassing PyAV, whose newer versions removed the
    ``metadata_errors`` argument faster-whisper 1.2.1 passes."""
    import subprocess

    import numpy as np

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le",
         "-ac", "1", "-ar", "16000", "-"],
        capture_output=True, check=True,
    )
    pcm = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if pcm.size == 0:
        raise ValueError(f"No audio found in {path}")
    return pcm


def transcribe_file(path, model_name: str = "tiny", language: str | None = None,
                    word_timestamps: bool = False) -> Transcript:
    """Transcribe an audio/video file locally. Raises a clear error
    if faster-whisper is not installed."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is not installed. Run: pip install faster-whisper"
        ) from exc
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    audio = _decode_to_array(path)
    segments, info = model.transcribe(
        audio, language=language, word_timestamps=word_timestamps,
        vad_filter=True,
    )
    out = Transcript(language=info.language or "en", model=model_name)
    for seg in segments:
        out.segments.append(Segment(start=float(seg.start), end=float(seg.end),
                                    text=seg.text.strip()))
    return out
