"""Local Voice Studio GUI — CustomTkinter, dark premium, violet accent.

Six tools in one window: TTS, Transcribe, Dictate, Audiobook,
Dubbing, Voice Design. Every long job runs in a background thread
so the UI never freezes.
"""

import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .audio import play_file, rms, save_audio
from .audiobook import build_audiobook_from_file
from .book import load_book
from .cloning import CloneEngine, CloneStore, CloneTTSEngineAdapter
from .dictate import dictate_file, microphone_available, record_microphone
from .dubbing import dub_video
from .presets import PresetStore, VoicePreset
from .previews import get_preview
from .transcribe import to_srt, to_vtt, transcribe_file
from .tts import TTSEngine
from .voices import VOICES, get_voice, preview_text_for

ACCENT = "#8B5CF6"
ACCENT_HOVER = "#7C3AED"
BG = "#0F0F1A"
CARD = "#181826"
CARD2 = "#20202F"
BORDER = "#2E2E44"
TEXT = "#F1F1F8"
MUTED = "#9A9AB3"

VOICE_LABELS = [v.label for v in VOICES]
VOICE_IDS = [v.id for v in VOICES]


class StudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("Local Voice Studio — free, offline voice workstation")
        self.geometry("1180x820")
        self.minsize(1020, 680)
        self.configure(fg_color=BG)
        self.engine = TTSEngine()
        self.presets = PresetStore()
        self.clones = CloneStore()
        self.clone_engine = CloneEngine()
        self._player = None
        self._last_audio = None  # (samples, sr, path or None)
        self._last_wav = None
        self._build()

    # -- layout -----------------------------------------------------------
    def _build(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 6))
        ctk.CTkLabel(header, text="●  Local Voice Studio", font=("Segoe UI", 24, "bold"),
                     text_color=TEXT).pack(side="left")
        ctk.CTkLabel(header, text="  TTS · Transcribe · Dictate · Audiobook · Dubbing · Voice Design · Voice Cloning",
                     font=("Segoe UI", 12), text_color=MUTED).pack(side="left", pady=(8, 0))
        ctk.CTkLabel(header, text="100% OFFLINE", font=("Segoe UI", 11, "bold"),
                     text_color=ACCENT).pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=6)

        nav = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14, width=190)
        nav.pack(side="left", fill="y", padx=(0, 12))
        nav.pack_propagate(False)
        self._nav_buttons = {}
        for name in ["TTS", "Transcribe", "Dictate", "Audiobook", "Dubbing", "Voice Design", "Voice Cloning"]:
            b = ctk.CTkButton(nav, text=name, font=("Segoe UI", 14),
                              fg_color="transparent", hover_color=CARD2,
                              text_color=TEXT, anchor="w", height=44,
                              command=lambda n=name: self.show_page(n))
            b.pack(fill="x", padx=10, pady=4)
            self._nav_buttons[name] = b
        ctk.CTkLabel(nav, text="Kokoro-82M · Whisper · XTTS v2\nNo account · No uploads",
                     font=("Segoe UI", 11), text_color=MUTED, justify="left").pack(
                         side="bottom", padx=12, pady=14)

        self.pages = {}
        for name, builder in [
            ("TTS", self._page_tts), ("Transcribe", self._page_transcribe),
            ("Dictate", self._page_dictate), ("Audiobook", self._page_audiobook),
            ("Dubbing", self._page_dubbing), ("Voice Design", self._page_design),
            ("Voice Cloning", self._page_clone),
        ]:
            frame = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14)
            builder(frame)
            self.pages[name] = frame
        self.show_page("TTS")

        self.status = ctk.CTkLabel(self, text="Ready. Model downloads once on first run (~338 MB), then works offline.",
                                   font=("Segoe UI", 11), text_color=MUTED, anchor="w")
        self.status.pack(fill="x", padx=22, pady=(4, 12))

    def show_page(self, name):
        self._refresh_voice_menus()
        for n, f in self.pages.items():
            f.pack_forget()
        self.pages[name].pack(side="left", fill="both", expand=True)
        for n, b in self._nav_buttons.items():
            b.configure(fg_color=ACCENT if n == name else "transparent",
                        text_color="white" if n == name else TEXT)

    def _voice_menu_values(self):
        """Kokoro voices + saved clones, for the TTS / Audiobook / Dubbing pickers."""
        values = list(VOICE_LABELS)
        values += [f"🎙 {c.name} (clone)" for c in self.clones.all()]
        return values

    def _refresh_voice_menus(self):
        self.clones.load()
        values = self._voice_menu_values()
        for menu in (getattr(self, "tts_voice", None), getattr(self, "ab_voice", None),
                     getattr(self, "du_voice", None)):
            if menu is not None:
                current = menu.get()
                menu.configure(values=values)
                if current not in values:
                    menu.set(values[0])
        clone_menu = getattr(self, "cl_speak_voice", None)
        if clone_menu is not None:
            clone_values = [f"🎙 {c.name} (clone)" for c in self.clones.all()] or ["(no clones yet)"]
            current = clone_menu.get()
            clone_menu.configure(values=clone_values)
            if current not in clone_values:
                clone_menu.set(clone_values[0])

    def _menu_voice(self, label):
        """(kind, id): kind is 'kokoro' or 'clone'."""
        if label.startswith("🎙 ") and label.endswith(" (clone)"):
            return "clone", label[2:-len(" (clone)")]
        return "kokoro", self._voice_id(label)

    def set_status(self, text):
        self.after(0, lambda: self.status.configure(text=text))

    def _run(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def _voice_id(self, label):
        return VOICE_IDS[VOICE_LABELS.index(label)] if label in VOICE_LABELS else "af_heart"

    def _play(self, path):
        self._run(lambda: play_file(path))

    # -- TTS page ---------------------------------------------------------
    def _page_tts(self, f):
        ctk.CTkLabel(f, text="Text-to-Speech", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        self.tts_text = ctk.CTkTextbox(f, height=220, fg_color=CARD2, text_color=TEXT,
                                       font=("Segoe UI", 14))
        self.tts_text.pack(fill="x", padx=18, pady=6)
        self.tts_text.insert("1.0", "Hello, this is Local Voice Studio. Type anything, pick a voice, and hear it spoken out loud on your own computer.")
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=6)
        ctk.CTkLabel(row, text="Voice", font=("Segoe UI", 12), text_color=MUTED).pack(side="left")
        self.tts_voice = ctk.CTkOptionMenu(row, values=VOICE_LABELS, width=260,
                                           fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.tts_voice.pack(side="left", padx=8)
        ctk.CTkButton(row, text="▶  Preview voice", font=("Segoe UI", 12, "bold"),
                      fg_color=CARD2, hover_color=BORDER, text_color=TEXT,
                      command=self._preview_voice).pack(side="left", padx=4)
        self.tts_speed = self._slider_row(f, "Speed", 0.5, 2.0, 1.0, "1.00×")
        self.tts_pitch = self._slider_row(f, "Pitch", -12, 12, 0, "+0 st")
        self.tts_vol = self._slider_row(f, "Volume", 0.0, 1.0, 0.8, "0.80")
        btns = ctk.CTkFrame(f, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=10)
        ctk.CTkButton(btns, text="▶  Generate audio", font=("Segoe UI", 15, "bold"),
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, height=48,
                      command=self._generate_tts).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(btns, text="Play", fg_color=CARD2, hover_color=BORDER,
                      command=lambda: self._play(self._last_wav) if self._last_wav else None).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Save WAV", fg_color=CARD2, hover_color=BORDER,
                      command=lambda: self._save_audio("wav")).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Save MP3", fg_color=CARD2, hover_color=BORDER,
                      command=lambda: self._save_audio("mp3")).pack(side="left", padx=4)
        self.tts_progress = ctk.CTkProgressBar(f, progress_color=ACCENT)
        self.tts_progress.pack(fill="x", padx=18, pady=4)
        self.tts_progress.set(0)

    def _slider_row(self, parent, label, lo, hi, val, fmt_text):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=3)
        ctk.CTkLabel(row, text=label, font=("Segoe UI", 12), text_color=MUTED, width=60).pack(side="left")
        var = tk.DoubleVar(value=val)
        s = ctk.CTkSlider(row, from_=lo, to=hi, variable=var, progress_color=ACCENT,
                          button_color=ACCENT, button_hover_color=ACCENT_HOVER)
        s.pack(side="left", fill="x", expand=True, padx=8)
        lab = ctk.CTkLabel(row, text=fmt_text, font=("Segoe UI", 12), text_color=ACCENT, width=60)
        lab.pack(side="left")
        return var

    def _preview_voice(self):
        kind, vid = self._menu_voice(self.tts_voice.get())
        if kind == "clone":
            self.set_status("Cloned voices have no instant preview — generate a short line instead.")
            return
        label = get_voice(vid).label
        self.set_status(f"Previewing {label} …")

        def work():
            try:
                path = get_preview(vid, engine=self.engine)
                self.set_status(f"Preview: {label} (pre-installed)")
                play_file(path)
            except Exception as exc:
                self.set_status(f"Preview failed: {exc}")
        self._run(work)

    def _generate_tts(self):
        text = self.tts_text.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("No text", "Type something first.")
            return
        kind, vid = self._menu_voice(self.tts_voice.get())
        self.set_status("Generating audio …")

        def work():
            try:
                if kind == "clone":
                    clone = self.clones.get(vid)
                    samples, sr = self.clone_engine.synthesize(text, clone)
                    voice_desc = f"cloned voice {vid}"
                else:
                    samples, sr = self.engine.synthesize(
                        text, voice=vid, speed=float(self.tts_speed.get()),
                        pitch_semitones=float(self.tts_pitch.get()),
                        volume=float(self.tts_vol.get()))
                    voice_desc = f"voice {vid}"
                self._last_audio = (samples, sr)
                path = Path.home() / ".voice-studio" / "last.wav"
                from .audio import save_wav
                save_wav(samples, sr, path)
                self._last_wav = path
                self.set_status(f"Done — {len(samples) / sr:.1f}s of audio, {voice_desc}.")
                self.after(0, lambda: self.tts_progress.set(1))
            except Exception as exc:
                self.set_status(f"Generation failed: {exc}")
        self._run(work)

    def _save_audio(self, fmt):
        if not self._last_audio:
            messagebox.showwarning("Nothing to save", "Generate audio first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=f".{fmt}",
                                            filetypes=[(fmt.upper(), f"*.{fmt}")])
        if path:
            save_audio(self._last_audio[0], self._last_audio[1], path)
            self.set_status(f"Saved to {path}")

    # -- Transcribe page --------------------------------------------------
    def _page_transcribe(self, f):
        ctk.CTkLabel(f, text="Transcribe", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(f, text="Upload audio or video — Whisper transcribes it locally, with subtitles.",
                     font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.tr_path = ctk.CTkEntry(row, placeholder_text="Choose an audio / video file…", fg_color=CARD2)
        self.tr_path.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=lambda: self.tr_path.insert(0, filedialog.askopenfilename() or "")).pack(side="left")
        self.tr_model = ctk.CTkOptionMenu(f, values=["tiny", "base"], width=160, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.tr_model.pack(anchor="w", padx=18, pady=4)
        ctk.CTkButton(f, text="Transcribe", font=("Segoe UI", 14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, height=44, command=self._do_transcribe).pack(anchor="w", padx=18, pady=8)
        self.tr_out = ctk.CTkTextbox(f, height=260, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.tr_out.pack(fill="both", expand=True, padx=18, pady=6)
        btns = ctk.CTkFrame(f, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=6)
        for label, kind in [("Save SRT", "srt"), ("Save VTT", "vtt"), ("Save TXT", "txt")]:
            ctk.CTkButton(btns, text=label, fg_color=CARD2, hover_color=BORDER,
                          command=lambda k=kind: self._save_transcript(k)).pack(side="left", padx=4)
        self._transcript = None

    def _do_transcribe(self):
        path = self.tr_path.get().strip()
        if not path:
            messagebox.showwarning("No file", "Choose an audio or video file first.")
            return
        self.set_status("Transcribing (Whisper, local) …")

        def work():
            try:
                tr = transcribe_file(path, model_name=self.tr_model.get())
                self._transcript = tr
                self.after(0, lambda: (self.tr_out.delete("1.0", "end"), self.tr_out.insert("1.0", tr.text)))
                self.set_status(f"Done — {len(tr.segments)} segments, {tr.duration:.0f}s, language {tr.language}.")
            except Exception as exc:
                self.set_status(f"Transcription failed: {exc}")
        self._run(work)

    def _save_transcript(self, kind):
        if not self._transcript:
            return
        path = filedialog.asksaveasfilename(defaultextension=f".{kind}")
        if not path:
            return
        content = {"srt": to_srt, "vtt": to_vtt}.get(kind, lambda t: t.text)(self._transcript)
        Path(path).write_text(content, encoding="utf-8")
        self.set_status(f"Saved to {path}")

    # -- Dictate page -----------------------------------------------------
    def _page_dictate(self, f):
        ctk.CTkLabel(f, text="Dictate", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        mic = "Microphone detected." if microphone_available() else "No microphone detected here — use file dictation below."
        ctk.CTkLabel(f, text=mic, font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.di_path = ctk.CTkEntry(row, placeholder_text="Choose an audio file to dictate from…", fg_color=CARD2)
        self.di_path.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=lambda: self.di_path.insert(0, filedialog.askopenfilename() or "")).pack(side="left")
        ctk.CTkButton(f, text="Dictate from file", font=("Segoe UI", 14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, height=44, command=self._do_dictate).pack(anchor="w", padx=18, pady=6)
        self.di_out = ctk.CTkTextbox(f, height=280, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.di_out.pack(fill="both", expand=True, padx=18, pady=6)

    def _do_dictate(self):
        path = self.di_path.get().strip()
        if not path:
            return
        self.set_status("Dictating …")

        def work():
            try:
                tr = dictate_file(path)
                self.after(0, lambda: (self.di_out.delete("1.0", "end"), self.di_out.insert("1.0", tr.text)))
                self.set_status("Dictation done.")
            except Exception as exc:
                self.set_status(f"Dictation failed: {exc}")
        self._run(work)

    # -- Audiobook page ---------------------------------------------------
    def _page_audiobook(self, f):
        ctk.CTkLabel(f, text="Audiobook", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.ab_path = ctk.CTkEntry(row, placeholder_text="Choose a book (.txt / .md / .pdf / .epub)…", fg_color=CARD2)
        self.ab_path.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self._pick_book).pack(side="left")
        ctk.CTkLabel(f, text="Narrator voice", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        self.ab_voice = ctk.CTkOptionMenu(f, values=VOICE_LABELS, width=260, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.ab_voice.pack(anchor="w", padx=18, pady=4)
        ctk.CTkButton(f, text="▶  Generate audiobook", font=("Segoe UI", 14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, height=44, command=self._do_audiobook).pack(anchor="w", padx=18, pady=8)
        self.ab_out = ctk.CTkTextbox(f, height=240, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.ab_out.pack(fill="both", expand=True, padx=18, pady=6)
        self._book = None

    def _pick_book(self):
        path = filedialog.askopenfilename(filetypes=[("Books", "*.txt *.md *.pdf *.epub")])
        if not path:
            return
        self.ab_path.delete(0, "end")
        self.ab_path.insert(0, path)
        try:
            self._book = load_book(path)
            info = "\n".join(f"Chapter {c.number} — {c.title} ({c.words} words, ~{c.estimated_seconds:.0f}s)"
                             for c in self._book.chapters)
            self.ab_out.delete("1.0", "end")
            self.ab_out.insert("1.0", f"{self._book.title} — {self._book.total_words} words, "
                                      f"~{self._book.total_seconds / 60:.1f} min\n\n{info}")
        except Exception as exc:
            messagebox.showerror("Could not load book", str(exc))

    def _do_audiobook(self):
        if not self._book:
            messagebox.showwarning("No book", "Choose a book first.")
            return
        out = filedialog.askdirectory(title="Choose output folder")
        if not out:
            return
        kind, vid = self._menu_voice(self.ab_voice.get())
        self.set_status("Generating audiobook …")

        def work():
            try:
                engine = (CloneTTSEngineAdapter(self.clones.get(vid))
                          if kind == "clone" else self.engine)
                meta = build_audiobook_from_file(
                    self._book.source_path, engine, out,
                    default_voice=vid if kind == "kokoro" else "af_heart")
                self.set_status(f"Audiobook done — {len(meta['chapters'])} chapters, "
                                f"{meta['total_duration_seconds']:.0f}s, in {out}")
            except Exception as exc:
                self.set_status(f"Audiobook failed: {exc}")
        self._run(work)

    # -- Dubbing page -----------------------------------------------------
    def _page_dubbing(self, f):
        ctk.CTkLabel(f, text="Video Dubbing", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(f, text="Transcribes your video, re-voices it, and muxes the dubbed audio back on.",
                     font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.du_path = ctk.CTkEntry(row, placeholder_text="Choose a video (.mp4 / .mov / .mkv)…", fg_color=CARD2)
        self.du_path.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=lambda: self.du_path.insert(0, filedialog.askopenfilename() or "")).pack(side="left")
        ctk.CTkLabel(f, text="Dub voice", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        self.du_voice = ctk.CTkOptionMenu(f, values=VOICE_LABELS, width=260, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.du_voice.pack(anchor="w", padx=18, pady=4)
        ctk.CTkButton(f, text="▶  Dub this video", font=("Segoe UI", 14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, height=44, command=self._do_dub).pack(anchor="w", padx=18, pady=8)
        self.du_out = ctk.CTkTextbox(f, height=220, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.du_out.pack(fill="both", expand=True, padx=18, pady=6)

    def _do_dub(self):
        path = self.du_path.get().strip()
        if not path:
            return
        out = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4", "*.mp4")])
        if not out:
            return
        kind, vid = self._menu_voice(self.du_voice.get())
        self.set_status("Dubbing — transcribing, re-voicing, muxing …")

        def work():
            try:
                engine = (CloneTTSEngineAdapter(self.clones.get(vid))
                          if kind == "clone" else self.engine)
                r = dub_video(path, out, engine, voice=vid if kind == "kokoro" else "af_heart")
                self.after(0, lambda: self.du_out.insert("1.0", f"Saved to {r['output']}\n{r['segments']} segments\n\n{r['transcript']}"))
                self.set_status(f"Dubbed video saved to {out}")
            except Exception as exc:
                self.set_status(f"Dubbing failed: {exc}")
        self._run(work)

    # -- Voice Design page ------------------------------------------------
    def _page_design(self, f):
        ctk.CTkLabel(f, text="Voice Design", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(f, text="Design a voice from a base voice + speed, pitch, tone. Saved as a preset you can use anywhere.\nThis is voice design, not biometric voice cloning.",
                     font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.de_name = ctk.CTkEntry(row, placeholder_text="Preset name, e.g. Warm Narrator", fg_color=CARD2, width=260)
        self.de_name.pack(side="left", padx=(0, 8))
        self.de_base = ctk.CTkOptionMenu(row, values=VOICE_LABELS, width=260, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.de_base.pack(side="left")
        self.de_speed = self._slider_row(f, "Speed", 0.5, 2.0, 1.0, "1.00×")
        self.de_pitch = self._slider_row(f, "Pitch", -12, 12, 0, "+0 st")
        ctk.CTkLabel(f, text="Tone", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18)
        self.de_tone = ctk.CTkOptionMenu(f, values=["neutral", "warm", "bright", "deep", "soft"],
                                         width=200, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.de_tone.pack(anchor="w", padx=18, pady=4)
        ctk.CTkButton(f, text="Save preset", font=("Segoe UI", 14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, height=44, command=self._save_preset).pack(anchor="w", padx=18, pady=8)
        self.de_list = ctk.CTkTextbox(f, height=200, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.de_list.pack(fill="both", expand=True, padx=18, pady=6)
        self._refresh_presets()

    def _refresh_presets(self):
        presets = self.presets.all()
        text = "\n".join(p.describe() for p in presets) or "No presets yet."
        if hasattr(self, "de_list"):
            self.de_list.delete("1.0", "end")
            self.de_list.insert("1.0", text)

    def _save_preset(self):
        name = self.de_name.get().strip()
        if not name:
            messagebox.showwarning("No name", "Give your preset a name.")
            return
        try:
            self.presets.add(VoicePreset(
                name=name, base_voice=self._voice_id(self.de_base.get()),
                speed=float(self.de_speed.get()), pitch_semitones=float(self.de_pitch.get()),
                tone=self.de_tone.get()))
            self._refresh_presets()
            self.set_status(f"Preset saved: {name}")
        except Exception as exc:
            messagebox.showerror("Could not save preset", str(exc))

    # -- Voice Cloning page ----------------------------------------------
    def _page_clone(self, f):
        ctk.CTkLabel(f, text="Voice Cloning", font=("Segoe UI", 18, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(f, text="Real zero-shot cloning (XTTS v2, local). Record 6–30s of clear speech, name the voice, and it speaks any text.\nOnly clone voices you have the right to clone — your own voice, or a synthetic reference made in this app.",
                     font=("Segoe UI", 12), text_color=MUTED, justify="left").pack(anchor="w", padx=18)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        self.cl_ref = ctk.CTkEntry(row, placeholder_text="Reference audio — 6–30s of clear speech (.wav / .mp3)…", fg_color=CARD2)
        self.cl_ref.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=lambda: self.cl_ref.insert(0, filedialog.askopenfilename() or "")).pack(side="left")
        row2 = ctk.CTkFrame(f, fg_color="transparent")
        row2.pack(fill="x", padx=18, pady=4)
        self.cl_name = ctk.CTkEntry(row2, placeholder_text="Clone name, e.g. My Narrator", fg_color=CARD2, width=260)
        self.cl_name.pack(side="left", padx=(0, 8))
        self.cl_lang = ctk.CTkOptionMenu(row2, values=["en", "es", "fr", "de", "it", "pt", "hi", "ja", "zh"],
                                         width=120, fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.cl_lang.pack(side="left")
        ctk.CTkButton(row2, text="Create clone", font=("Segoe UI", 13, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, command=self._do_create_clone).pack(side="left", padx=8)
        ctk.CTkLabel(f, text="Your clones", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18, pady=(6, 0))
        self.cl_list = ctk.CTkTextbox(f, height=110, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.cl_list.pack(fill="x", padx=18, pady=4)
        self._refresh_clones()
        ctk.CTkLabel(f, text="Speak with a clone", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=18, pady=(6, 0))
        self.cl_text = ctk.CTkTextbox(f, height=110, fg_color=CARD2, text_color=TEXT, font=("Segoe UI", 13))
        self.cl_text.pack(fill="x", padx=18, pady=4)
        self.cl_text.insert("1.0", "Hello, this is my cloned voice speaking. It learned my voice from just a few seconds of audio, and now it can read anything.")
        row3 = ctk.CTkFrame(f, fg_color="transparent")
        row3.pack(fill="x", padx=18, pady=8)
        self.cl_speak_voice = ctk.CTkOptionMenu(row3, values=[f"🎙 {c.name} (clone)" for c in self.clones.all()] or ["(no clones yet)"], width=260,
                                                fg_color=ACCENT, button_color=ACCENT_HOVER)
        self.cl_speak_voice.pack(side="left", padx=(0, 8))
        ctk.CTkButton(row3, text="▶  Generate with clone", font=("Segoe UI", 13, "bold"),
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, height=40,
                      command=self._do_clone_speak).pack(side="left", padx=4)
        ctk.CTkButton(row3, text="Play", fg_color=CARD2, hover_color=BORDER,
                      command=lambda: self._play(self._last_wav) if self._last_wav else None).pack(side="left", padx=4)
        self.cl_speed = self._slider_row(f, "Speed", 0.5, 2.0, 1.0, "1.00×")
        self.cl_pitch = self._slider_row(f, "Pitch", -12, 12, 0, "+0 st")
        self.cl_note = ctk.CTkLabel(f, text="First clone generation downloads the ~2.1 GB XTTS v2 model once, then works offline. CPU: ~40s per sentence (plus ~50s first load).",
                                    font=("Segoe UI", 11), text_color=MUTED)
        self.cl_note.pack(anchor="w", padx=18, pady=4)

    def _refresh_clones(self):
        self.clones.load()
        clones = self.clones.all()
        text = "\n".join(c.describe() for c in clones) or "No clones yet."
        if hasattr(self, "cl_list"):
            self.cl_list.delete("1.0", "end")
            self.cl_list.insert("1.0", text)

    def _do_create_clone(self):
        ref = self.cl_ref.get().strip()
        name = self.cl_name.get().strip()
        if not ref or not name:
            messagebox.showwarning("Missing info", "Choose a reference audio and give the clone a name.")
            return
        self.set_status(f"Creating clone {name!r} …")

        def work():
            try:
                clone = self.clones.add(name=name, reference_source=ref,
                                        language=self.cl_lang.get())
                self.after(0, self._refresh_clones)
                self.after(0, self._refresh_voice_menus)
                self.set_status(f"Clone saved: {clone.describe()}")
            except Exception as exc:
                self.set_status(f"Could not create clone: {exc}")
        self._run(work)

    def _do_clone_speak(self):
        label = self.cl_speak_voice.get()
        if not label.startswith("🎙 "):
            messagebox.showwarning("Pick a clone", "Create a clone first, then choose it from the menu.")
            return
        kind, vid = self._menu_voice(label)
        text = self.cl_text.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("No text", "Type something for the clone to say.")
            return
        self.set_status(f"Generating with cloned voice {vid!r} … (XTTS on CPU is slow, please wait)")

        def work():
            try:
                clone = self.clones.get(vid)
                samples, sr = self.clone_engine.synthesize(
                    text, clone, speed=float(self.cl_speed.get()),
                    pitch_semitones=float(self.cl_pitch.get()))
                self._last_audio = (samples, sr)
                path = Path.home() / ".voice-studio" / "last-clone.wav"
                from .audio import save_wav
                save_wav(samples, sr, path)
                self._last_wav = path
                self.set_status(f"Done — {len(samples) / sr:.1f}s in cloned voice {vid}.")
            except Exception as exc:
                self.set_status(f"Clone generation failed: {exc}")
        self._run(work)


def main():
    app = StudioApp()
    app.mainloop()


if __name__ == "__main__":
    main()
