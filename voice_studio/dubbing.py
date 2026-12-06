"""Video dubbing (basic, honest, real).

Pipeline: video -> extract audio (ffmpeg) -> transcribe with
faster-whisper (segments with timings) -> synthesise each segment
in the chosen voice, stretched/padded to the original segment's
duration -> mux the dubbed audio back onto the original video
(ffmpeg, original video stream copied untouched).

Limitations, stated plainly in the README too:
- Dubbed speech is fitted to the original segment timing, so very
  different languages / speaking speeds can sound rushed or slow.
- Lip-sync is not frame-accurate; this is sentence-level dubbing,
  not a Hollywood dub.
- The original audio track is replaced, not mixed.
"""

import subprocess
from pathlib import Path

import numpy as np

from .audio import save_wav
from .transcribe import transcribe_file
from .tts import SAMPLE_RATE, TTSEngine, fit_to_duration


def extract_audio(video_path, audio_path) -> Path:
    audio_path = Path(audio_path)
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video_path),
         "-vn", "-ac", "1", "-ar", "16000", str(audio_path)],
        check=True,
    )
    return audio_path


def video_duration(video_path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(video_path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def dub_video(video_path, output_path, engine: TTSEngine, voice: str = "af_heart",
              language: str | None = None, model_name: str = "tiny",
              speed: float = 1.0, progress_cb=None) -> dict:
    """Dub a video. Returns {output, segments, duration_seconds}."""
    video = Path(video_path)
    if not video.exists():
        raise ValueError(f"Video file not found: {video_path}")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / f".dub-{video.stem}"
    work.mkdir(parents=True, exist_ok=True)
    audio_path = extract_audio(video, work / "original.wav")
    transcript = transcribe_file(audio_path, model_name=model_name, language=language)
    if not transcript.segments:
        raise ValueError("Could not transcribe any speech from this video.")
    total_duration = video_duration(video)
    dubbed = np.zeros(int(total_duration * SAMPLE_RATE), dtype=np.float32)
    total = len(transcript.segments)
    for i, seg in enumerate(transcript.segments, 1):
        samples, _sr = engine.synthesize(seg.text, voice=voice, speed=speed)
        fitted = fit_to_duration(samples, seg.duration)
        start = int(seg.start * SAMPLE_RATE)
        end = min(len(dubbed), start + len(fitted))
        dubbed[start:end] = fitted[: end - start]
        if progress_cb:
            progress_cb(i, total)
    dubbed_wav = work / "dubbed.wav"
    save_wav(dubbed, SAMPLE_RATE, dubbed_wav)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(dubbed_wav),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
         "-c:a", "aac", "-shortest", str(out)],
        check=True,
    )
    return {
        "output": str(out),
        "segments": len(transcript.segments),
        "duration_seconds": round(total_duration, 2),
        "transcript": transcript.text,
    }
