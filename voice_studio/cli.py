"""Command-line interface for Local Voice Studio."""

import argparse
import json
import sys
from pathlib import Path

from .audio import save_audio
from .cloning import CloneEngine, CloneStore, CloneTTSEngineAdapter
from .presets import PresetStore, VoicePreset
from .tts import TTSEngine
from .voices import VOICES, get_voice, preview_text_for


def _engine():
    return TTSEngine()


def _clone_adapter(name: str) -> CloneTTSEngineAdapter:
    clone = CloneStore().get(name)
    return CloneTTSEngineAdapter(clone)


def cmd_tts(args):
    text = args.text
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    if args.clone:
        adapter = _clone_adapter(args.clone)
        samples, sr = adapter.synthesize(text)
        out = save_audio(samples, sr, args.output)
        print(f"Saved {out} ({len(samples) / sr:.1f}s, cloned voice {args.clone})")
        return 0
    preset = None
    voice, speed, pitch, volume = args.voice, args.speed, args.pitch, args.volume
    if args.preset:
        preset = PresetStore().get(args.preset)
        voice, speed = preset.base_voice, preset.speed
        pitch, volume = preset.effective_pitch(), preset.volume
    samples, sr = _engine().synthesize(text, voice=voice, speed=speed,
                                       pitch_semitones=pitch, volume=volume)
    out = save_audio(samples, sr, args.output)
    print(f"Saved {out} ({len(samples) / sr:.1f}s, voice {voice})")
    return 0


def cmd_preview(args):
    from .previews import get_preview

    voice = get_voice(args.voice)
    path = get_preview(voice.id, engine=_engine())
    import soundfile as sf

    info = sf.info(str(path))
    print(f"Preview for {voice.label}: {path} ({info.duration:.1f}s)")
    if args.output and str(path) != args.output:
        import shutil

        shutil.copy(path, args.output)
        print(f"Copied to {args.output}")
    return 0


def cmd_clone(args):
    store = CloneStore()
    if args.action == "list":
        clones = store.all()
        for c in clones:
            print(c.describe())
        if not clones:
            print("No voice clones yet. Use: clone add --name ... --reference voice.wav")
    elif args.action == "add":
        clone = store.add(name=args.name, reference_source=args.reference,
                          language=args.language, source=args.source or "",
                          notes=args.notes or "")
        print(f"Saved voice clone: {clone.describe()}")
        print("Reference stored at", clone.reference)
    elif args.action == "remove":
        print("Removed" if store.remove(args.name) else f"No clone named {args.name!r}")
    return 0


def cmd_clone_speak(args):
    text = args.text
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    adapter = _clone_adapter(args.clone)
    samples, sr = adapter.synthesize(text, speed=args.speed,
                                     pitch_semitones=args.pitch)
    out = save_audio(samples, sr, args.output)
    print(f"Saved {out} ({len(samples) / sr:.1f}s, cloned voice {args.clone})")
    return 0


def cmd_transcribe(args):
    from .transcribe import to_srt, to_vtt, transcribe_file

    tr = transcribe_file(args.input, model_name=args.model, language=args.language)
    print(f"Language: {tr.language} · {len(tr.segments)} segments · {tr.duration:.1f}s")
    print(tr.text)
    if args.srt:
        Path(args.srt).write_text(to_srt(tr), encoding="utf-8")
        print(f"SRT saved to {args.srt}")
    if args.vtt:
        Path(args.vtt).write_text(to_vtt(tr), encoding="utf-8")
        print(f"VTT saved to {args.vtt}")
    if args.txt:
        Path(args.txt).write_text(tr.text, encoding="utf-8")
        print(f"Transcript saved to {args.txt}")
    return 0


def cmd_dictate(args):
    from .dictate import dictate_file

    tr = dictate_file(args.input, model_name=args.model, language=args.language)
    print(tr.text)
    if args.txt:
        Path(args.txt).write_text(tr.text, encoding="utf-8")
    return 0


def cmd_audiobook(args):
    from .audiobook import build_audiobook_from_file

    voices = {}
    for item in args.chapter_voice or []:
        num, vid = item.split(":", 1)
        voices[int(num)] = vid
    engine = _clone_adapter(args.clone) if args.clone else _engine()
    meta = build_audiobook_from_file(
        args.input, engine, args.output, chapter_voices=voices,
        default_voice=args.voice, speed=args.speed, fmt=args.format,
    )
    print(f"Audiobook: {meta['title']} — {len(meta['chapters'])} chapters, "
          f"{meta['total_duration_seconds']:.0f}s, saved to {args.output}")
    return 0


def cmd_dub(args):
    from .dubbing import dub_video

    engine = _clone_adapter(args.clone) if args.clone else _engine()
    result = dub_video(args.input, args.output, engine, voice=args.voice,
                       model_name=args.model, speed=args.speed)
    print(f"Dubbed video saved to {result['output']} "
          f"({result['segments']} segments, {result['duration_seconds']:.1f}s)")
    print("Original transcript:", result["transcript"][:300])
    return 0


def cmd_list_voices(_args):
    for v in VOICES:
        print(f"{v.id:14s} {v.label} [{v.lang}]")
    clones = CloneStore().all()
    if clones:
        print("Cloned voices:")
        for c in clones:
            print(f"  {c.describe()}")
    return 0


def cmd_presets(args):
    store = PresetStore()
    if args.action == "list":
        for p in store.all():
            print(p.describe())
        if not store.all():
            print("No presets yet. Use: preset add --name ... --base-voice af_heart")
    elif args.action == "add":
        p = VoicePreset(name=args.name, base_voice=args.base_voice,
                        speed=args.speed, pitch_semitones=args.pitch,
                        volume=args.volume, tone=args.tone, notes=args.notes or "")
        store.add(p)
        print(f"Saved preset: {p.describe()}")
    elif args.action == "remove":
        print("Removed" if store.remove(args.name) else f"No preset named {args.name!r}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="voice-studio",
                                description="Local Voice Studio — free, offline voice workstation.")
    sub = p.add_subparsers(dest="command", required=True)

    t = sub.add_parser("tts", help="Text to speech")
    t.add_argument("--text", default=""); t.add_argument("--file")
    t.add_argument("--voice", default="af_heart"); t.add_argument("--preset")
    t.add_argument("--clone", help="Speak in a saved cloned voice instead")
    t.add_argument("--speed", type=float, default=1.0)
    t.add_argument("--pitch", type=float, default=0.0)
    t.add_argument("--volume", type=float, default=0.8)
    t.add_argument("--output", default="output.wav")
    t.set_defaults(func=cmd_tts)

    pv = sub.add_parser("preview-voice", help="Hear a voice before selecting it")
    pv.add_argument("--voice", default="af_heart"); pv.add_argument("--output")
    pv.set_defaults(func=cmd_preview)

    cl = sub.add_parser("clone", help="Create and manage cloned voices (XTTS v2)")
    cl.add_argument("action", choices=["list", "add", "remove"])
    cl.add_argument("--name"); cl.add_argument("--reference")
    cl.add_argument("--language", default="en")
    cl.add_argument("--source"); cl.add_argument("--notes")
    cl.set_defaults(func=cmd_clone)

    cs = sub.add_parser("clone-speak", help="Speak text in a cloned voice")
    cs.add_argument("--clone", required=True)
    cs.add_argument("--text", default=""); cs.add_argument("--file")
    cs.add_argument("--output", default="cloned.wav")
    cs.add_argument("--speed", type=float, default=1.0)
    cs.add_argument("--pitch", type=float, default=0.0)
    cs.set_defaults(func=cmd_clone_speak)

    tr = sub.add_parser("transcribe", help="Transcribe audio/video with Whisper")
    tr.add_argument("input"); tr.add_argument("--model", default="tiny")
    tr.add_argument("--language"); tr.add_argument("--srt"); tr.add_argument("--vtt")
    tr.add_argument("--txt")
    tr.set_defaults(func=cmd_transcribe)

    d = sub.add_parser("dictate", help="Dictate from an audio file")
    d.add_argument("input"); d.add_argument("--model", default="tiny")
    d.add_argument("--language"); d.add_argument("--txt")
    d.set_defaults(func=cmd_dictate)

    a = sub.add_parser("audiobook", help="Turn a book into an audiobook")
    a.add_argument("--input", required=True); a.add_argument("--output", default="audiobook")
    a.add_argument("--voice", default="af_heart"); a.add_argument("--clone")
    a.add_argument("--speed", type=float, default=1.0)
    a.add_argument("--format", default="mp3", choices=["mp3", "wav"])
    a.add_argument("--chapter-voice", action="append", default=[])
    a.set_defaults(func=cmd_audiobook)

    du = sub.add_parser("dub", help="Dub a video with a new voice")
    du.add_argument("input"); du.add_argument("--output", default="dubbed.mp4")
    du.add_argument("--voice", default="af_heart"); du.add_argument("--clone")
    du.add_argument("--model", default="tiny")
    du.add_argument("--speed", type=float, default=1.0)
    du.set_defaults(func=cmd_dub)

    lv = sub.add_parser("list-voices", help="List curated voices")
    lv.set_defaults(func=cmd_list_voices)

    pr = sub.add_parser("preset", help="Voice design presets")
    pr.add_argument("action", choices=["list", "add", "remove"])
    pr.add_argument("--name"); pr.add_argument("--base-voice", default="af_heart")
    pr.add_argument("--speed", type=float, default=1.0)
    pr.add_argument("--pitch", type=float, default=0.0)
    pr.add_argument("--volume", type=float, default=0.8)
    pr.add_argument("--tone", default="neutral")
    pr.add_argument("--notes")
    pr.set_defaults(func=cmd_presets)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
