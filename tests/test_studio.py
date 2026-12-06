"""Tests for Local Voice Studio (fast unit tests + one real end-to-end)."""

import json
from pathlib import Path

import numpy as np
import pytest

from voice_studio import audio, chunking
from voice_studio.book import clean_text, load_book, split_chapters
from voice_studio.presets import PresetStore, VoicePreset
from voice_studio.transcribe import Segment, Transcript, to_srt, to_vtt
from voice_studio.tts import fit_to_duration, pitch_shift
from voice_studio.voices import get_voice, preview_text_for, voices_for_lang
from voice_studio.cli import build_parser


def test_chunking_splits_long_text():
    text = "Hello world. " * 100
    chunks = chunking.split_text(text)
    assert len(chunks) > 1
    assert all(len(c) <= 400 for c in chunks)
    assert " ".join(chunks).replace("  ", " ").strip() != ""


def test_chunking_empty():
    assert chunking.split_text("") == []
    assert chunking.split_text("   ") == []


def test_estimated_seconds():
    assert chunking.estimated_seconds("word " * 150) == pytest.approx(60.0, abs=1.0)


def test_voices():
    v = get_voice("af_heart")
    assert v.name == "Heart" and v.lang == "en-us"
    assert len(voices_for_lang("hi")) == 2
    with pytest.raises(ValueError):
        get_voice("xx_nope")


def test_preview_text_per_language():
    assert "Hello" in preview_text_for("af_heart")
    assert preview_text_for("hf_alpha") != preview_text_for("af_heart")


def test_pitch_shift_keeps_length():
    x = np.sin(np.linspace(0, 20, 24000)).astype(np.float32)
    assert len(pitch_shift(x, 3.0)) == len(x)
    assert len(pitch_shift(x, 0.0)) == len(x)


def test_fit_to_duration():
    x = np.ones(24000, dtype=np.float32)
    assert len(fit_to_duration(x, 2.0)) == 48000
    assert len(fit_to_duration(x, 0.5)) == 12000


def test_audio_rms_and_save(tmp_path):
    x = np.sin(np.linspace(0, 20, 24000)).astype(np.float32) * 0.5
    assert audio.rms(x) > 0.1
    p = audio.save_wav(x, 24000, tmp_path / "a.wav")
    sr, frames, dur = audio.wav_info(p)
    assert sr == 24000 and dur == pytest.approx(1.0, abs=0.05)


def test_presets_round_trip(tmp_path):
    store = PresetStore(tmp_path / "presets.json")
    store.add(VoicePreset(name="Warm Narrator", base_voice="af_heart",
                          speed=0.95, pitch_semitones=-2, tone="warm"))
    assert "Warm Narrator" in store.names()
    p = store.get("Warm Narrator")
    assert p.effective_pitch() == pytest.approx(-3.0)
    assert "Warm Narrator" in p.describe()
    store2 = PresetStore(tmp_path / "presets.json")
    assert "Warm Narrator" in store2.names()
    assert store.remove("Warm Narrator") is True


def test_preset_validation():
    with pytest.raises(ValueError):
        VoicePreset(name="Bad", base_voice="af_heart", speed=5.0).validate()
    with pytest.raises(ValueError):
        VoicePreset(name="Bad", base_voice="xx_nope").validate()


def test_book_splitting(tmp_path):
    book_md = tmp_path / "book.md"
    book_md.write_text("# Chapter One\n" + "Once upon a time. " * 50 +
                       "\n\n# Chapter Two\n" + "And then it rained. " * 50, encoding="utf-8")
    book = load_book(book_md)
    assert len(book.chapters) == 2
    assert book.total_words > 100
    assert book.chapter(1).title == "Chapter One"


def test_clean_text():
    assert clean_text("exam-\nple\n\n\n\n123\nhello") == "example\n\nhello"


def test_srt_vtt_format():
    tr = Transcript(segments=[Segment(0.0, 1.5, "Hello world"),
                              Segment(2.0, 3.0, "Goodbye")], language="en")
    srt = to_srt(tr)
    assert "00:00:00,000 --> 00:00:01,500" in srt
    assert "Hello world" in srt
    vtt = to_vtt(tr)
    assert vtt.startswith("WEBVTT")
    assert "00:00:02.000 --> 00:00:03.000" in vtt


def test_cli_parsing():
    p = build_parser()
    a = p.parse_args(["tts", "--text", "hi", "--voice", "af_bella", "--output", "o.wav"])
    assert a.command == "tts" and a.voice == "af_bella"
    b = p.parse_args(["transcribe", "a.wav", "--model", "base"])
    assert b.command == "transcribe" and b.model == "base"
    c = p.parse_args(["preset", "add", "--name", "X"])
    assert c.command == "preset" and c.action == "add"


def test_real_tts_then_transcribe(tmp_path):
    """End-to-end: Kokoro speaks, Whisper (tiny) hears it back."""
    from voice_studio.transcribe import transcribe_file
    from voice_studio.tts import TTSEngine

    engine = TTSEngine()
    samples, sr = engine.synthesize("Hello, this is Local Voice Studio speaking clearly.",
                                    voice="af_heart", speed=1.0)
    assert len(samples) > sr  # over 1 second of audio
    assert audio.rms(samples) > 0.01
    wav = tmp_path / "spoken.wav"
    audio.save_wav(samples, sr, wav)
    tr = transcribe_file(wav, model_name="tiny")
    assert "hello" in tr.text.lower() or "voice" in tr.text.lower() or "studio" in tr.text.lower()
