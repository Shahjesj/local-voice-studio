"""Curated Kokoro voices.

Kokoro-82M ships 54 voices. We curate 18 of the clearest across
6 languages so the picker stays usable. Voice ids are Kokoro's own
naming: first letter = accent family (a American, b British, h Hindi,
j Japanese, z Mandarin), second letter = f female / m male.
"""

from dataclasses import dataclass

LANG_CODES = {
    "en-us": "English (US)",
    "en-gb": "English (UK)",
    "es": "Spanish",
    "fr": "French",
    "hi": "Hindi",
    "ja": "Japanese",
    "zh": "Mandarin",
}


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    gender: str
    accent: str
    lang: str

    @property
    def label(self) -> str:
        return f"{self.name} — {self.gender}, {self.accent}"


VOICES = [
    Voice("af_heart", "Heart", "Female", "American", "en-us"),
    Voice("af_bella", "Bella", "Female", "American", "en-us"),
    Voice("af_sarah", "Sarah", "Female", "American", "en-us"),
    Voice("af_sky", "Sky", "Female", "American", "en-us"),
    Voice("af_nicole", "Nicole", "Female", "American", "en-us"),
    Voice("am_adam", "Adam", "Male", "American", "en-us"),
    Voice("am_michael", "Michael", "Male", "American", "en-us"),
    Voice("am_eric", "Eric", "Male", "American", "en-us"),
    Voice("am_liam", "Liam", "Male", "American", "en-us"),
    Voice("bf_emma", "Emma", "Female", "British", "en-gb"),
    Voice("bf_alice", "Alice", "Female", "British", "en-gb"),
    Voice("bf_isabella", "Isabella", "Female", "British", "en-gb"),
    Voice("bm_george", "George", "Male", "British", "en-gb"),
    Voice("bm_lewis", "Lewis", "Male", "British", "en-gb"),
    Voice("hf_alpha", "Alpha", "Female", "Hindi", "hi"),
    Voice("hm_omega", "Omega", "Male", "Hindi", "hi"),
    Voice("jf_alpha", "Alpha", "Female", "Japanese", "ja"),
    Voice("zf_xiaoxiao", "Xiaoxiao", "Female", "Mandarin", "zh"),
]

DEFAULT_VOICE = "af_heart"
PREVIEW_TEXT = {
    "hi": "नमस्ते, मैं आपकी आवाज़ हूँ। मैं आपकी किताबें और कहानियाँ साफ़ आवाज़ में पढ़ सकती हूँ।",
    "ja": "こんにちは、私はあなたの声です。本や物語をはっきりと読み上げることができます。",
    "zh": "你好，我是你的声音。我可以清晰地为你朗读书籍和故事。",
}
PREVIEW_TEXT_DEFAULT = (
    "Hello, this is a preview of this voice. "
    "I can read your books, scripts and notes out loud, clearly and naturally."
)

_BY_ID = {v.id: v for v in VOICES}


def get_voice(voice_id: str) -> Voice:
    try:
        return _BY_ID[voice_id]
    except KeyError:
        raise ValueError(
            f"Unknown voice {voice_id!r}. Use --list-voices to see all voices."
        ) from None


def voices_for_lang(lang: str) -> list[Voice]:
    if not lang:
        return list(VOICES)
    return [v for v in VOICES if v.lang == lang]


def voice_lang(voice_id: str) -> str:
    if voice_id in _BY_ID:
        return _BY_ID[voice_id].lang
    return {
        "a": "en-us", "b": "en-gb", "e": "es", "f": "fr",
        "h": "hi", "i": "it", "j": "ja", "p": "pt-br", "z": "zh",
    }.get(voice_id[0] if voice_id else "a", "en-us")


def preview_text_for(voice_id: str) -> str:
    return PREVIEW_TEXT.get(voice_lang(voice_id), PREVIEW_TEXT_DEFAULT)
