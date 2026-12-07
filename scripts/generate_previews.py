"""Generate pre-installed voice previews for all curated Kokoro voices.

Writes voice_studio/previews/<voice>.wav (tracked in git).
Run once at build time; the app plays these instantly.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice_studio.audio import rms, save_wav  # noqa: E402
from voice_studio.previews import BUNDLED_DIR  # noqa: E402
from voice_studio.tts import TTSEngine  # noqa: E402
from voice_studio.voices import VOICES, preview_text_for  # noqa: E402


def main() -> int:
    engine = TTSEngine()
    BUNDLED_DIR.mkdir(parents=True, exist_ok=True)
    for voice in VOICES:
        out = BUNDLED_DIR / f"{voice.id}.wav"
        if out.exists():
            print(f"skip {voice.id} (exists)")
            continue
        samples, sr = engine.synthesize(preview_text_for(voice.id), voice=voice.id, speed=1.0)
        save_wav(samples, sr, out)
        print(f"{voice.id}: {len(samples) / sr:.1f}s RMS {rms(samples):.3f}")
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
