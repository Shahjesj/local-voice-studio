"""Tests for voice cloning (XTTS v2) and pre-installed previews.

Real XTTS inference is NOT run here (2.1 GB model, slow on CPU);
the engine path is exercised with a fake TTS object, and the
real end-to-end clone is verified by generating the samples in
samples/cloned/ separately.
"""

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from voice_studio.cloning import (
    CloneEngine,
    CloneStore,
    CloneTTSEngineAdapter,
    VoiceClone,
    prepare_reference,
    reference_duration,
    slugify,
)
from voice_studio.cli import build_parser
from voice_studio.previews import bundled_preview_ids, bundled_preview_path, get_preview
from voice_studio.voices import VOICES


def _sine_wav(path, seconds=8.0, sr=44100, stereo=True):
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    x = (0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    if stereo:
        x = np.stack([x, x], axis=1)
    sf.write(str(path), x, sr)
    return path


class FakeTTS:
    """Stands in for coqui TTS: returns 1s of audio per call."""

    def __init__(self):
        self.calls = []

    def tts(self, text, speaker_wav, language, speed=1.0):
        self.calls.append((text, speaker_wav, language, speed))
        return np.ones(24000, dtype=np.float32) * 0.5


def test_slugify():
    assert slugify("My Narrator") == "my-narrator"
    assert slugify("  Voice_2! ") == "voice_2"
    with pytest.raises(ValueError):
        slugify("!!!")


def test_clone_store_round_trip(tmp_path):
    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("My Narrator", ref, language="en", source="test")
    assert clone.name == "My Narrator"
    assert "My Narrator" in store.names()
    assert store.get("My Narrator").reference.endswith("reference.wav")
    assert "My Narrator" in clone.describe()
    store2 = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    assert "My Narrator" in store2.names()
    assert store.remove("My Narrator") is True
    assert store.names() == []
    with pytest.raises(ValueError):
        store.get("My Narrator")


def test_clone_duplicate_and_bad_language(tmp_path):
    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    store.add("Dup", ref)
    with pytest.raises(ValueError):
        store.add("Dup", ref)
    with pytest.raises(ValueError):
        store.add("Other", ref, language="xx")


def test_reference_too_short_rejected(tmp_path):
    ref = _sine_wav(tmp_path / "short.wav", seconds=1.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    with pytest.raises(ValueError, match="at least"):
        store.add("Shorty", ref)
    with pytest.raises(ValueError, match="not found"):
        store.add("Ghost", tmp_path / "nope.wav")


def test_prepare_reference_normalizes(tmp_path):
    ref = _sine_wav(tmp_path / "stereo.wav", seconds=8.0, sr=44100, stereo=True)
    out = prepare_reference(ref, tmp_path / "norm" / "reference.wav")
    info = sf.info(str(out))
    assert info.samplerate == 22050
    assert info.channels == 1
    assert info.duration == pytest.approx(8.0, abs=0.2)


def test_clone_engine_with_fake_tts(tmp_path):
    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("Fake Voice", ref)
    fake = FakeTTS()
    engine = CloneEngine(tts=fake)
    text = ("Hello world, this is the first sentence of the cloned test. "
            "Here comes a second sentence with a few more words in it. "
            "And a third sentence follows, so the text is long enough to split into chunks. "
            "Finally a fourth sentence wraps everything up nicely. "
            "One more sentence at the end makes sure the text is long enough.")
    samples, sr = engine.synthesize(text, clone)
    assert sr == 24000
    assert len(samples) > 24000  # multiple chunks + gaps
    assert np.max(np.abs(samples)) > 0
    assert all(call[1] == clone.reference for call in fake.calls)
    assert all(call[2] == "en" for call in fake.calls)
    assert len(fake.calls) >= 2  # chunked per sentence


def test_clone_adapter_delegates(tmp_path):
    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("Adapter Voice", ref)
    adapter = CloneTTSEngineAdapter(clone, engine=CloneEngine(tts=FakeTTS()))
    samples, sr = adapter.synthesize("Hello adapter.", voice="ignored", speed=2.0)
    assert sr == 24000 and len(samples) == 24000


def test_clone_synthesize_speed_and_pitch(tmp_path):
    """Speed reaches the TTS call; pitch shift changes pitch, not length."""
    from voice_studio.audio import median_f0

    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("Speedy", ref)
    sr = 24000
    tone = (0.5 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr)).astype(np.float32)

    class ToneTTS:
        def __init__(self):
            self.calls = []

        def tts(self, text, speaker_wav, language, speed=1.0):
            self.calls.append(speed)
            return tone

    fake = ToneTTS()
    engine = CloneEngine(tts=fake)
    samples, out_sr = engine.synthesize("Hello speed.", clone, speed=1.5,
                                        pitch_semitones=12)
    assert fake.calls == [1.5]
    assert len(samples) == sr  # pitch shift preserves length
    assert abs(median_f0(samples, out_sr) - 440) < 30  # +12 st doubles 220 Hz


def test_clone_engine_empty_text(tmp_path):
    ref = _sine_wav(tmp_path / "ref.wav", seconds=8.0)
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("Empty", ref)
    with pytest.raises(ValueError):
        CloneEngine(tts=FakeTTS()).synthesize("   ", clone)


def test_cli_clone_parsing():
    p = build_parser()
    a = p.parse_args(["clone", "add", "--name", "X", "--reference", "r.wav"])
    assert a.command == "clone" and a.action == "add" and a.name == "X"
    b = p.parse_args(["clone-speak", "--clone", "X", "--text", "hi", "--output", "o.wav"])
    assert b.command == "clone-speak" and b.clone == "X"
    c = p.parse_args(["tts", "--clone", "X", "--text", "hi"])
    assert c.command == "tts" and c.clone == "X"
    d = p.parse_args(["audiobook", "--input", "b.md", "--clone", "X"])
    assert d.command == "audiobook" and d.clone == "X"
    e = p.parse_args(["dub", "v.mp4", "--clone", "X"])
    assert e.command == "dub" and e.clone == "X"
    f = p.parse_args(["clone", "list"])
    assert f.command == "clone" and f.action == "list"


def test_bundled_previews_exist_for_all_voices():
    ids = bundled_preview_ids()
    assert sorted(ids) == sorted(v.id for v in VOICES), f"missing previews: {set(v.id for v in VOICES) - set(ids)}"
    for voice in VOICES:
        path = bundled_preview_path(voice.id)
        assert path is not None and path.exists()
        info = sf.info(str(path))
        assert 3.0 <= info.duration <= 12.0, f"{voice.id} preview is {info.duration:.1f}s"
        data, _ = sf.read(str(path))
        assert float(np.sqrt(np.mean(np.asarray(data, dtype=np.float64) ** 2))) > 0.01


def test_get_preview_bundled_needs_no_engine():
    class RaisingEngine:
        def synthesize(self, *a, **k):
            raise AssertionError("engine must not be called for a bundled preview")

    path = get_preview("af_heart", engine=RaisingEngine())
    assert path.name == "af_heart.wav"
    assert "previews" in str(path)


def test_get_preview_falls_back_to_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    fake = FakeTTS()

    class FakeEngine:
        def synthesize(self, text, voice, speed=1.0):
            return np.ones(24000, dtype=np.float32) * 0.5, 24000

    path = get_preview("xx_fake", engine=FakeEngine())
    assert path.exists() and path.name == "xx_fake.wav"
    assert ".voice-studio" in str(path)


# -- Real cloned samples shipped in the repo --------------------------------

def _median_f0_of(path) -> float:
    from voice_studio.audio import median_f0

    data, sr = sf.read(str(path))
    return median_f0(np.asarray(data, dtype=np.float64), sr)


def _rms_of(path) -> float:
    data, _ = sf.read(str(path))
    return float(np.sqrt(np.mean(np.asarray(data, dtype=np.float64) ** 2)))


def _samples_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "samples" / "cloned"


@pytest.mark.parametrize("clone,reference", [
    ("male-clone.wav", "references/male-adam-reference.wav"),
    ("female-clone.wav", "references/female-bella-reference.wav"),
])
def test_shipped_cloned_sample_is_real_and_matches_reference(clone, reference):
    """The samples in samples/cloned/ are real XTTS outputs, not stubs.

    Runs without the model (the WAVs are tracked in the repo): each
    clone must be non-silent, and its median pitch must sit closer
    to its own reference voice than to the other demo voice.
    (Pitch, not spectral centroid: centroid mostly tracks fricative
    energy and the vocoder's high-frequency rolloff — a good female
    clone scored 1529 Hz against its breathy 4364 Hz reference,
    while its pitch matched at 208 Hz vs 206 Hz.)
    """
    samples = _samples_dir()
    clone_path = samples / clone
    ref_path = samples / reference
    assert clone_path.exists(), f"missing shipped clone sample: {clone_path}"
    assert ref_path.exists(), f"missing clone reference: {ref_path}"
    info = sf.info(str(clone_path))
    assert 2.0 <= info.duration <= 30.0, f"{clone} is {info.duration:.1f}s"
    assert _rms_of(clone_path) > 0.01, f"{clone} is (near-)silent"
    other = ("references/female-bella-reference.wav"
             if clone.startswith("male-") else "references/male-adam-reference.wav")
    f_clone = _median_f0_of(clone_path)
    f_ref = _median_f0_of(ref_path)
    f_other = _median_f0_of(samples / other)
    assert f_clone > 0 and f_ref > 0 and f_other > 0, "no voiced pitch found"
    assert abs(f_clone - f_ref) < abs(f_clone - f_other), (
        f"{clone} median F0 {f_clone:.0f} Hz is closer to the wrong "
        f"reference ({f_other:.0f} Hz) than its own ({f_ref:.0f} Hz)")


def test_low_memory_detection():
    from voice_studio.cloning import available_ram_gb, low_memory_mode

    assert available_ram_gb() > 0
    assert low_memory_mode() in (True, False)


@pytest.mark.skipif(
    os.environ.get("VOICE_STUDIO_REAL_CLONE") != "1",
    reason="real XTTS run: set VOICE_STUDIO_REAL_CLONE=1 (needs the 2.1 GB model)",
)
def test_real_xtts_clone_end_to_end(tmp_path):
    """Real XTTS v2 clone, end to end (slow, needs the model on disk).

    Clones a voice from a Kokoro reference and speaks new text with
    it — the same path the app uses. Skipped by default.
    """
    from voice_studio.cloning import CloneEngine, CloneStore

    ref = _samples_dir() / "references" / "male-adam-reference.wav"
    assert ref.exists(), "clone reference sample missing"
    store = CloneStore(tmp_path / "clones.json", tmp_path / "clones")
    clone = store.add("Real Test Voice", ref, language="en", source="test")
    engine = CloneEngine()
    samples, sr = engine.synthesize(
        "This is a real voice clone, speaking a sentence it never said before.",
        clone,
    )
    assert sr == 24000
    assert len(samples) / sr >= 2.0
    assert float(np.sqrt(np.mean(np.asarray(samples, dtype=np.float64) ** 2))) > 0.01
    out = tmp_path / "real-clone.wav"
    sf.write(str(out), samples, sr)
    assert out.exists()
