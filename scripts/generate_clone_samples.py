"""Generate the shipped voice-cloning samples (samples/cloned/).

Clones two demo voices from Kokoro references (clearly labelled —
no real person's voice was cloned) and speaks NEW text with each,
through the app's own CloneEngine, so the samples prove the real
XTTS v2 path works end to end. Needs the cloning install and the
~2.1 GB XTTS v2 model (downloaded once on first use).

Also prints a verification table: duration / RMS / median pitch
(F0) for each clone vs its reference and vs the other voice.
(Pitch, not spectral centroid: centroid mostly tracks fricative
energy and the vocoder's high-frequency rolloff.)
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf

from voice_studio.audio import median_f0, rms, save_wav
from voice_studio.cloning import CloneEngine, CloneStore

SAMPLES = ROOT / "samples" / "cloned"
TEXT = ("The lighthouse keeper had watched the sea for eleven years, and she "
        "knew every sound it made. The stairs creaked on the seventh step, "
        "and the gulls cried at dawn.")
CLONES = [
    ("Adam Narrator", "references/male-adam-reference.wav", "male-clone.wav",
     "Kokoro am_adam"),
    ("Bella Narrator", "references/female-bella-reference.wav", "female-clone.wav",
     "Kokoro af_bella"),
]


def pitch(path) -> float:
    data, sr = sf.read(str(path))
    return median_f0(np.asarray(data, dtype=np.float64), sr)


def main() -> int:
    engine = CloneEngine()
    with tempfile.TemporaryDirectory() as tmp:
        store = CloneStore(Path(tmp) / "clones.json", Path(tmp) / "clones")
        for name, ref, out_name, source in CLONES:
            ref_path = SAMPLES / ref
            clone = store.add(name, ref_path, language="en", source=source)
            print(f"clone: {clone.describe()}", flush=True)
            samples, sr = engine.synthesize(TEXT, clone)
            out = SAMPLES / out_name
            save_wav(samples, sr, out)
            print(f"  -> {out_name}: {len(samples) / sr:.1f}s RMS {rms(samples):.3f} "
                  f"median F0 {pitch(out):.0f} Hz", flush=True)
    print("\nverification (median F0, Hz — closer to own reference = clone worked):")
    for name, ref, out_name, _ in CLONES:
        other = ("references/female-bella-reference.wav" if out_name.startswith("male-")
                 else "references/male-adam-reference.wav")
        print(f"  {out_name}: clone {pitch(SAMPLES / out_name):.0f} | "
              f"own ref {pitch(SAMPLES / ref):.0f} | "
              f"other ref {pitch(SAMPLES / other):.0f}")
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
