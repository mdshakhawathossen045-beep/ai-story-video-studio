#!/usr/bin/env python3
"""
AI Story Video Studio — one-click desktop app.

Paste a story script, pick a voice, hit Generate: the app builds narration
(Edge-TTS), aligns scene timing to the voice, searches/downloads stock
footage with fallbacks, burns word-accurate captions, ducks background music
under the narration, and renders final.mp4 in a fresh run folder.

Requires: pip install customtkinter pillow edge-tts imageio-ffmpeg
          (installer falls back to auto-installing customtkinter/pillow)
"""

from __future__ import annotations

import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable

try:
    import customtkinter as ctk
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "customtkinter>=5.2.0"])
    import customtkinter as ctk

from PIL import Image

from dotenv import load_dotenv

load_dotenv()

from app.pipeline import GenerationCancelled, generate_video
from app import captions, keychain, language, tts

APP_DIR = Path(__file__).resolve().parent

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme(str(APP_DIR / "theme_red.json"))
DEFAULT_OUTPUT = APP_DIR / "downloads"
SAMPLE_SCRIPT = APP_DIR / "examples" / "sample_script.txt"

# YouTube-inspired dark + red palette.
BG = "#0F0F0F"
SURFACE = "#181818"
CARD = "#212121"
BORDER = "#383838"
TEXT = "#F1F1F1"
TEXT_SECONDARY = "#AAAAAA"
ACCENT = "#FF0000"
ACCENT_SOFT = "#8A0F0F"
ACCENT_HOVER = "#CC0000"
SUCCESS = "#2BA640"
WARNING = "#FFA400"

STYLES = ["cinematic", "documentary", "facts", "history", "mystery",
          "sleeping-story", "horror", "emotional", "motivational",
          "news", "drone", "vlog", "kids", "noir", "christian"]
FORMATS = ["16:9", "9:16", "1:1"]


class AutoVideoStudioApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("AI Story Video Studio")
        self.geometry("1280x800")
        self.minsize(1080, 680)
        self.configure(fg_color=BG)

        self._worker: threading.Thread | None = None
        self._running = False
        self._paused = False
        self._msg_q: queue.Queue = queue.Queue()
        self._last_run: Path | None = None
        self._last_video: Path | None = None
        self._voiceover_path: str | None = None
        self._stop_evt: threading.Event = threading.Event()
        self._pause_evt: threading.Event = threading.Event()
        self._queue: list[str] = []
        self._queue_total = 0
        # Manual clip-pick bridge (worker waiter + main-thread panel).
        self._pick_evt: threading.Event = threading.Event()
        self._pick_result: dict | None = None
        self._pick_active = False
        self._pick_win = None
        self._pick_candidates: list[dict] = []
        self._pick_imgs: list = []
        self._pick_selected = -1
        self._pick_tmp: Path | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(3, weight=0)

        self._build_header()
        self._build_script_pane()
        self._build_queue_pane()
        self._build_options()
        self._build_progress()
        self._build_log()

        if SAMPLE_SCRIPT.exists():
            self.script_box.insert("1.0", SAMPLE_SCRIPT.read_text(encoding="utf-8"))
        self._update_wordcount()

        self.after(120, self._poll_queue)
        self._log("AI Story Video Studio ready.")
        self._log("Paste a script (or load a .txt) → pick a voice → Generate.")

    # ------------------------------------------------------------------ chrome
    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0, height=70)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkFrame(header, fg_color=ACCENT, height=3, corner_radius=0)\
            .grid(row=0, column=0, columnspan=2, sticky="ew")

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=1, column=0, padx=20, pady=(12, 10), sticky="w")
        ctk.CTkLabel(brand, text="AI Story Video Studio",
                     font=ctk.CTkFont("Segoe UI", 19, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(brand, text="Script in — finished video out",
                     font=ctk.CTkFont("Segoe UI", 10), text_color=TEXT_SECONDARY).pack(anchor="w")

        self.title_badge = ctk.CTkLabel(header, text="Idle", width=132, height=28,
                                        corner_radius=14, fg_color=ACCENT_SOFT, text_color="#FFF",
                                        font=ctk.CTkFont("Segoe UI", 11, "bold"))
        self.title_badge.grid(row=1, column=2, padx=20, pady=18, sticky="e")

    def _build_script_pane(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        frame.grid(row=1, column=0, padx=(16, 8), pady=(16, 8), sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 8))
        top.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(top, text="", width=3, height=18, corner_radius=2, fg_color=ACCENT)\
            .grid(row=0, column=0, padx=(0, 8), pady=2, sticky="w")
        ctk.CTkLabel(top, text="Story script", font=ctk.CTkFont("Segoe UI", 14, "bold"),
                     text_color=TEXT).grid(row=0, column=1, sticky="w")
        self.wc_label = ctk.CTkLabel(top, text="0 words", font=ctk.CTkFont("Segoe UI", 10),
                                     text_color=TEXT_SECONDARY)
        self.wc_label.grid(row=0, column=2, padx=(10, 0), sticky="e")
        ctk.CTkButton(top, text="Load sample", width=96, height=26, corner_radius=8,
                      command=self._load_sample).grid(row=0, column=3, padx=(10, 0))
        ctk.CTkButton(top, text="Load .txt", width=84, height=26, corner_radius=8,
                      command=self._load_script_file).grid(row=0, column=4, padx=(6, 0))

        ctk.CTkFrame(frame, fg_color=BORDER, height=1, corner_radius=0)\
            .grid(row=1, column=0, sticky="ew", padx=14)

        self.script_box = ctk.CTkTextbox(frame, font=ctk.CTkFont("Consolas", 13),
                                         fg_color=SURFACE, border_width=1, border_color=BORDER,
                                         corner_radius=8)
        self.script_box.grid(row=2, column=0, padx=14, pady=(10, 14), sticky="nsew")
        self.script_box.bind("<KeyRelease>", lambda _e: self._update_wordcount())

    def _update_wordcount(self) -> None:
        text = self.script_box.get("1.0", "end")
        self.wc_label.configure(text=f"{len(text.split())} words")

    def _build_queue_pane(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        frame.grid(row=1, column=1, padx=(0, 16), pady=(16, 8), sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(top, text="", width=3, height=18, corner_radius=2, fg_color=ACCENT)\
            .grid(row=0, column=0, padx=(0, 8), pady=2, sticky="w")
        ctk.CTkLabel(top, text="Batch queue", font=ctk.CTkFont("Segoe UI", 14, "bold"),
                     text_color=TEXT).grid(row=0, column=1, sticky="w")
        self.queue_count_lbl = ctk.CTkLabel(top, text="0", width=30, height=22, corner_radius=11,
                                            fg_color=ACCENT_SOFT, text_color="#FFF",
                                            font=ctk.CTkFont("Segoe UI", 10, "bold"))
        self.queue_count_lbl.grid(row=0, column=2, padx=(8, 0), sticky="e")

        wrap = tk.Frame(frame, bg=SURFACE)
        wrap.grid(row=1, column=0, sticky="nsew", padx=12, pady=4)
        self.queue_list = tk.Listbox(
            wrap, bg=SURFACE, fg=TEXT, selectbackground=ACCENT_SOFT,
            selectforeground="#FFF", highlightthickness=1, highlightbackground=BORDER,
            relief="flat", font=("Segoe UI", 10), activestyle="none",
            exportselection=False, borderwidth=0,
        )
        sb = tk.Scrollbar(wrap, orient="vertical", command=self.queue_list.yview,
                          bg=BORDER, troughcolor=SURFACE, activebackground=ACCENT, relief="flat")
        self.queue_list.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.queue_list.pack(side="left", fill="both", expand=True)

        btns = ctk.CTkFrame(frame, fg_color="transparent")
        btns.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 2))
        for c in range(4):
            btns.grid_columnconfigure(c, weight=1)
        ctk.CTkButton(btns, text="Add", height=28, corner_radius=8,
                      command=lambda: self._queue_add(whole=True))\
            .grid(row=0, column=0, padx=(0, 3), sticky="ew")
        ctk.CTkButton(btns, text="Split + Add", height=28, corner_radius=8,
                      command=lambda: self._queue_add(whole=False))\
            .grid(row=0, column=1, padx=3, sticky="ew")
        ctk.CTkButton(btns, text="Remove", height=28, corner_radius=8, fg_color="#3A3A3A",
                      hover_color="#4A4A4A", command=self._queue_remove)\
            .grid(row=0, column=2, padx=3, sticky="ew")
        ctk.CTkButton(btns, text="Clear", height=28, corner_radius=8, fg_color="#7A1F1F",
                      hover_color="#8A2626", command=self._queue_clear)\
            .grid(row=0, column=3, padx=(3, 0), sticky="ew")

        ctk.CTkLabel(
            frame,
            text="Videos render in order — the next starts automatically when one "
                 "finishes. Split + Add separates scripts at a line of just ---.",
            wraplength=258, justify="left", text_color=TEXT_SECONDARY,
            font=ctk.CTkFont("Segoe UI", 10), corner_radius=8, fg_color=SURFACE,
        ).grid(row=3, column=0, padx=12, pady=(4, 12), sticky="ew")

    def _build_options(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=10)
        frame.grid(row=2, column=0, columnspan=2, padx=16, pady=8, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)

        tabs = ctk.CTkTabview(
            frame, fg_color=SURFACE, corner_radius=8, height=160,
            segmented_button_fg_color="#2B2B2B",
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_color="#2B2B2B",
            segmented_button_unselected_hover_color="#3A3A3A",
            text_color="#AAAAAA",
            anchor="w",
        )
        tabs.grid(row=0, column=0, padx=12, pady=(10, 2), sticky="ew")
        tab_video = tabs.add("Video")
        tab_cap = tabs.add("Captions")
        tab_audio = tabs.add("Audio")
        tab_ai = tabs.add("AI")

        # ---------------- Video tab ----------------
        tab_video.grid_columnconfigure(5, weight=1)
        lab = ctk.CTkFont("Segoe UI", 10, "bold")
        ctk.CTkLabel(tab_video, text="Voice", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=0, column=0, sticky="w", padx=(2, 8), pady=(4, 0))
        ctk.CTkLabel(tab_video, text="Style", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=0, column=1, sticky="w", padx=6, pady=(4, 0))
        ctk.CTkLabel(tab_video, text="Format", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=0, column=2, sticky="w", padx=6, pady=(4, 0))
        ctk.CTkLabel(tab_video, text="Language", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=0, column=3, sticky="w", padx=6, pady=(4, 0))

        self.voice_menu = ctk.CTkOptionMenu(tab_video, values=tts.voice_labels(), width=190,
                                            dynamic_resizing=False)
        self.voice_menu.grid(row=1, column=0, padx=(2, 8), pady=(0, 5), sticky="w")
        self.voice_menu.set(tts.DEFAULT_LABEL)
        ctk.CTkButton(tab_video, text="Search voices...", width=104, height=24,
                      command=self._open_voice_picker).grid(row=2, column=0, padx=(2, 8),
                                                            pady=(0, 5), sticky="w")

        self.style_menu = ctk.CTkOptionMenu(tab_video, values=STYLES, width=140,
                                            dynamic_resizing=False)
        self.style_menu.grid(row=1, column=1, padx=6, pady=(0, 6), sticky="w")
        self.style_menu.set("cinematic")

        self.fmt_menu = ctk.CTkOptionMenu(tab_video, values=FORMATS, width=90,
                                          dynamic_resizing=False)
        self.fmt_menu.grid(row=1, column=2, padx=6, pady=(0, 5), sticky="w")
        self.fmt_menu.set("16:9")

        self.lang_menu = ctk.CTkOptionMenu(tab_video, values=list(language.LANG_LABELS),
                                           width=140, dynamic_resizing=False)
        self.lang_menu.grid(row=1, column=3, padx=6, pady=(0, 5), sticky="w")
        self.lang_menu.set("auto")

        self.pick_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(tab_video, text="Choose clip manually (3 options per scene)",
                      variable=self.pick_var)\
            .grid(row=2, column=1, columnspan=3, sticky="w", padx=10, pady=(4, 5))

        # ---------------- Captions tab ----------------
        tab_cap.grid_columnconfigure(3, weight=1)
        self.cap_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(tab_cap, text="Enable captions", variable=self.cap_var)\
            .grid(row=0, column=0, columnspan=2, sticky="w", padx=2, pady=(6, 6))
        ctk.CTkLabel(tab_cap, text="Style", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=1, column=0, sticky="w", padx=2, pady=(1, 0))
        self.caption_style_menu = ctk.CTkOptionMenu(
            tab_cap, values=list(captions.CAPTION_STYLES.keys()), width=180,
            dynamic_resizing=False)
        self.caption_style_menu.grid(row=2, column=0, sticky="w", padx=2, pady=(0, 5))
        self.caption_style_menu.set("Parrot Pop")
        ctk.CTkLabel(tab_cap, text="Size", font=lab, text_color=TEXT_SECONDARY)\
            .grid(row=1, column=1, sticky="w", padx=(16, 2), pady=(1, 0))
        self.caption_size_var = ctk.DoubleVar(value=100.0)
        self.caption_size_lbl = ctk.CTkLabel(tab_cap, text="100%", width=46,
                                             font=ctk.CTkFont("Segoe UI", 10, "bold"),
                                             text_color=TEXT)
        self.caption_size_lbl.grid(row=2, column=2, padx=(6, 2), pady=(0, 5), sticky="w")

        def _upd_size(_=None) -> None:
            self.caption_size_lbl.configure(text=f"{int(self.caption_size_var.get())}%")

        ctk.CTkSlider(tab_cap, from_=50, to=200, number_of_steps=30,
                      variable=self.caption_size_var, command=_upd_size, width=220,
                      fg_color=BORDER, progress_color=ACCENT)\
            .grid(row=2, column=1, padx=(16, 2), pady=(0, 5), sticky="ew")
        ctk.CTkLabel(tab_cap, text="50% – 200%", font=ctk.CTkFont("Segoe UI", 9),
                     text_color=TEXT_SECONDARY).grid(row=1, column=2, sticky="w",
                                                     padx=(6, 2), pady=(1, 0))

        # ---------------- Audio tab ----------------
        tab_audio.grid_columnconfigure(2, weight=1)
        self.music_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(tab_audio, text="Background music", variable=self.music_var)\
            .grid(row=0, column=0, columnspan=2, sticky="w", padx=2, pady=(6, 6))
        self.vo_btn = ctk.CTkButton(tab_audio, text="Voiceover file...", width=130, height=28,
                                    command=self._pick_voiceover)
        self.vo_btn.grid(row=1, column=0, sticky="w", padx=2, pady=(0, 6))
        self.vo_label = ctk.CTkLabel(tab_audio, text="", font=ctk.CTkFont("Segoe UI", 10),
                                     text_color=WARNING)
        self.vo_label.grid(row=1, column=1, padx=(8, 0), pady=(0, 6), sticky="w")

        # ---------------- AI tab ----------------
        tab_ai.grid_columnconfigure(1, weight=1)
        self.ai_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(tab_ai, text="AI director", variable=self.ai_var)\
            .grid(row=0, column=0, sticky="w", padx=2, pady=(6, 2))
        ctk.CTkLabel(
            tab_ai,
            text="AI reads the story, splits it into natural scenes, picks a voice,\n"
                 "and writes production-style search queries for the footage.",
            justify="left", wraplength=380, text_color=TEXT_SECONDARY,
            font=ctk.CTkFont("Segoe UI", 10),
        ).grid(row=1, column=0, columnspan=2, sticky="w", padx=2, pady=(0, 6))

        # ---------------- action bar ----------------
        ctk.CTkFrame(frame, fg_color=BORDER, height=1, corner_radius=0)\
            .grid(row=1, column=0, sticky="ew", padx=12, pady=(4, 8))
        actions = ctk.CTkFrame(frame, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 12))
        for c in range(8):
            actions.grid_columnconfigure(c, weight=0)
        actions.grid_columnconfigure(3, weight=1)  # spacer pushes Generate right

        self.pause_btn = ctk.CTkButton(actions, text="Pause", width=84, height=30, corner_radius=8,
                                       state="disabled", command=self._toggle_pause)
        self.pause_btn.grid(row=0, column=0, padx=(0, 6))
        self.stop_btn = ctk.CTkButton(actions, text="Stop", width=84, height=30, corner_radius=8,
                                      state="disabled", fg_color="#B91C1C",
                                      hover_color="#991B1B", command=self._stop_generate)
        self.stop_btn.grid(row=0, column=1, padx=6)
        self.api_btn = ctk.CTkButton(actions, text="API Keys...", width=96, height=30, corner_radius=8,
                                     command=self._open_settings)
        self.api_btn.grid(row=0, column=2, padx=6)
        self.clear_cache_btn = ctk.CTkButton(actions, text="Clear cache", width=96, height=30,
                                             corner_radius=8, command=self._clear_cache)
        self.clear_cache_btn.grid(row=0, column=4, padx=(6, 6))
        self.open_btn = ctk.CTkButton(actions, text="Open folder", width=100, height=30,
                                      corner_radius=8, state="disabled", command=self._open_folder)
        self.open_btn.grid(row=0, column=5, padx=6)
        self.open_video_btn = ctk.CTkButton(actions, text="Open video", width=96, height=30,
                                            corner_radius=8, state="disabled",
                                            command=self._open_video)
        self.open_video_btn.grid(row=0, column=6, padx=6)
        self.generate_btn = ctk.CTkButton(actions, text="Generate", width=160, height=40,
                                          corner_radius=10,
                                          font=ctk.CTkFont("Segoe UI", 14, "bold"),
                                          fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                          command=self._start_generate)
        self.generate_btn.grid(row=0, column=7, padx=(14, 0))

    def _build_progress(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        frame.grid(row=3, column=0, columnspan=2, padx=16, pady=8, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.grid(row=0, column=0, sticky="ew", padx=14, pady=(6, 2))
        row.grid_columnconfigure(1, weight=1)
        self.stage_label = ctk.CTkLabel(row, text="Ready", font=ctk.CTkFont("Segoe UI", 11, "bold"),
                                        text_color=TEXT_SECONDARY)
        self.stage_label.grid(row=0, column=0, sticky="w")
        self.progress_pct = ctk.CTkLabel(row, text="0%", width=46,
                                         font=ctk.CTkFont("Segoe UI", 11, "bold"),
                                         text_color=TEXT)
        self.progress_pct.grid(row=0, column=2, sticky="e")
        self.progress = ctk.CTkProgressBar(frame, fg_color="#262626", progress_color=ACCENT,
                                           corner_radius=5, height=8)
        self.progress.set(0)
        self.progress.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="ew")

    def _build_log(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        frame.grid(row=4, column=0, columnspan=2, padx=16, pady=(8, 16), sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(top, text="Output log", font=ctk.CTkFont("Segoe UI", 12, "bold"),
                     text_color=TEXT_SECONDARY).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(top, text="Clear", width=56, height=24, corner_radius=8,
                      command=self._clear_log).grid(row=0, column=2, sticky="e")
        self.log_box = ctk.CTkTextbox(frame, font=ctk.CTkFont("Consolas", 11),
                                      fg_color=SURFACE, border_width=1, border_color=BORDER,
                                      corner_radius=8, height=92)
        self.log_box.grid(row=1, column=0, padx=14, pady=(4, 10), sticky="nsew")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------------ actions
    def _load_script_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Choose a script",
            filetypes=[("Text files", "*.txt *.md"), ("All files", "*.*")])
        if path:
            try:
                self.script_box.delete("1.0", "end")
                self.script_box.insert("1.0", Path(path).read_text(encoding="utf-8"))
                self._update_wordcount()
                self._log(f"Loaded {Path(path).name}")
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Load failed", str(e))

    def _load_sample(self) -> None:
        self.script_box.delete("1.0", "end")
        self.script_box.insert("1.0", SAMPLE_SCRIPT.read_text(encoding="utf-8"))
        self._update_wordcount()
        self._log("Loaded sample script.")

    # ------------------------------------------------------------------ batch
    def _queue_add(self, whole: bool) -> None:
        if self._running:
            messagebox.showwarning("Busy", "Wait for the current run to finish first.")
            return
        text = self.script_box.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("No script", "Paste a script into the editor first.")
            return
        if whole:
            chunks = [text]
        else:
            import re as _re
            chunks = [c.strip() for c in _re.split(r"(?im)^\s*-{3,}\s*$", text) if c.strip()]
        for c in chunks:
            self._queue.append(c)
        self._refresh_queue()
        self._log(f"Queued {len(chunks)} script(s) — total {len(self._queue)}.")

    def _queue_remove(self) -> None:
        if self._running:
            return
        sel = self.queue_list.curselection()
        if sel:
            del self._queue[sel[0]]
            self._refresh_queue()

    def _queue_clear(self) -> None:
        if self._running:
            return
        if self._queue:
            self._queue.clear()
            self._refresh_queue()
            self._log("Batch queue cleared.")

    def _refresh_queue(self) -> None:
        self.queue_list.delete(0, "end")
        for i, s in enumerate(self._queue, start=1):
            first = " ".join(s.split())[:60]
            self.queue_list.insert("end", f"{i}. {first}")
        n = len(self._queue)
        self.queue_count_lbl.configure(text=str(n), fg_color=ACCENT if n else ACCENT_SOFT)

    def _open_voice_picker(self) -> None:
        import tkinter as tk

        top = ctk.CTkToplevel(self)
        top.title("Choose a voice")
        top.geometry("480x600")
        top.configure(fg_color=BG)
        top.transient(self)
        top.attributes("-topmost", True)
        top.focus_force()

        def on_select(label: str) -> None:
            self.voice_menu.set(label)
            self._log(f"Voice: {label}")
            top.destroy()

        entry = ctk.CTkEntry(top, placeholder_text="Search voice (e.g. British, Chinese, female…)")
        entry.pack(fill="x", padx=14, pady=(14, 4))

        note = ctk.CTkLabel(top, font=ctk.CTkFont("Segoe UI", 10), text_color=TEXT_SECONDARY)
        note.pack(fill="x", padx=14, pady=(0, 4))

        wrap = tk.Frame(top, bg=BG)
        wrap.pack(fill="both", expand=True, padx=14, pady=6)

        # Native Tk listbox: mouse-wheel + scrollbar scrolling work reliably
        # on Windows (CTkScrollableFrame wheel scroll is broken in this build).
        listbox = tk.Listbox(
            wrap, bg=SURFACE, fg=TEXT, selectbackground=ACCENT_SOFT,
            selectforeground=TEXT, highlightthickness=1, highlightbackground=BORDER,
            relief="flat", font=("Segoe UI", 11), activestyle="none",
            exportselection=False,
        )
        sb = tk.Scrollbar(wrap, orient="vertical", command=listbox.yview,
                          bg=BORDER, troughcolor=BG, activebackground=ACCENT)
        listbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        listbox.pack(side="left", fill="both", expand=True)

        labels = tts.voice_labels()

        def set_visible(matches: list[str]) -> None:
            listbox.delete(0, "end")
            for lb in matches:
                listbox.insert("end", lb)
            note.configure(
                text=f"{len(matches)} of {len(labels)} voices — scroll to browse" if matches
                else "No voices match. Try a shorter search.")

        def on_key(_event=None) -> None:
            q = entry.get().strip().lower()
            if not q:
                set_visible(labels)
            else:
                set_visible([lb for lb in labels if q in lb.lower()][:150])

        def choose(_event=None) -> None:
            sel = listbox.curselection()
            if sel:
                on_select(listbox.get(sel[0]))

        def entry_down(_event=None) -> str:
            if listbox.size():
                listbox.focus_set()
                listbox.select_set(0)
                listbox.see(0)
            return "break"

        listbox.bind("<Double-Button-1>", choose)
        listbox.bind("<Return>", choose)
        listbox.bind("<Left>", choose)
        entry.bind("<KeyRelease>", on_key)
        entry.bind("<Down>", entry_down)
        top.bind("<Escape>", lambda _e: top.destroy())

        ctk.CTkButton(top, text="Use selected voice", width=180, height=30,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, command=choose)\
            .pack(pady=(0, 12))

        entry.focus_set()
        set_visible(labels)

    def _pick_voiceover(self) -> None:
        path = filedialog.askopenfilename(
            title="Choose your voiceover audio",
            filetypes=[("Audio", "*.mp3 *.wav *.m4a *.flac"), ("All files", "*.*")])
        if path:
            self._voiceover_path = path
            self._log(f"Voiceover: {Path(path).name}")
            self.vo_label.configure(text=Path(path).name[:28])

    def _open_folder(self) -> None:
        if self._last_run and self._last_run.exists():
            os_startfile(self._last_run)

    def _open_video(self) -> None:
        if self._last_video and self._last_video.exists():
            os_startfile(self._last_video)
        elif self._last_video:
            messagebox.showwarning("Video not found", str(self._last_video))

    def _clear_cache(self) -> None:
        if self._running:
            messagebox.showwarning("Clear cache", "Wait for the run to finish first.")
            return
        dl = DEFAULT_OUTPUT
        if not dl.exists():
            self._log("Cache is already empty.")
            return
        # The local clip library (downloads/library/ + .clipsdb.json) is a
        # permanent keyword index for reuse — Clear cache never touches it.
        runs = [p for p in dl.iterdir()
                if p.is_dir() and p.name != "library"]
        if not runs:
            self._log("Cache folder is empty.")
            return
        mb = sum(f.stat().st_size for r in runs
                 for f in r.rglob("*") if f.is_file()) / (1024 * 1024)
        if not messagebox.askyesno(
                "Clear cache",
                f"Delete {len(runs)} run folder(s) ({mb:.1f} MB)?\n"
                "This permanently removes downloaded footage and finished videos.\n"
                "Your keyword library (downloads/library/) is kept."):
            return
        removed = 0
        for r in runs:
            try:
                shutil.rmtree(r)
                removed += 1
            except Exception as e:  # noqa: BLE001
                self._log(f"Could not delete {r.name}: {e}")
        self._log(f"Cache cleared: {removed} folder(s), {mb:.1f} MB freed.")
        if self._last_run and not self._last_run.exists():
            self._last_run = None
            self._last_video = None
            self.open_btn.configure(state="disabled")
            self.open_video_btn.configure(state="disabled")

    def _open_settings(self) -> None:
        """Backend Settings: AI runtime selection + API keys per provider.

        Multiple keys per provider are all used at runtime — the app auto-
        switches to the next key (and the next AI provider) on auth / credit /
        rate-limit errors. The AI runtime section picks WHICH AI providers are
        used for scene planning: one, several, or all."""
        top = ctk.CTkToplevel(self)
        top.title("Backend Settings — API Keys")
        top.geometry("640x760")
        top.configure(fg_color=BG)
        top.transient(self)

        data = keychain.load()
        ai_pref = keychain.load_ai_pref()

        ctk.CTkLabel(
            top,
            text="Keys are saved to settings.json (keep it private). All keys are "
                 "used with auto-failover: if a key hits auth / credit / rate-limit "
                 "errors the app switches to the next one. Keys from .env are used "
                 "as default when none are saved.",
            wraplength=590, justify="left", text_color=TEXT_SECONDARY,
            font=ctk.CTkFont("Segoe UI", 11),
        ).pack(padx=18, pady=(16, 8))

        scroll = ctk.CTkScrollableFrame(top, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        scroll.grid_columnconfigure(0, weight=1)

        panels: dict[str, Any] = {}

        def mask(k: str) -> str:
            k = k.strip()
            return k[:8] + "…" + k[-6:] if len(k) > 14 else "****" + k[-4:]

        def rebuild(provider: str) -> None:
            box = panels.get(provider)
            if box is None:
                return
            for w in box.winfo_children():
                w.destroy()
            ks = data.get(provider) or []
            if not ks:
                default = f"  .env default: {mask(keychain.env_key(provider))}" \
                    if keychain.env_key(provider) else "  No keys (falling back to other sources)"
                ctk.CTkLabel(box, text=default, text_color=TEXT_SECONDARY, anchor="w")\
                    .grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=4)
                return
            for i, k in enumerate(ks):
                ctk.CTkLabel(box, text="  " + mask(k), anchor="w",
                             text_color=TEXT).grid(row=i, column=0, sticky="ew",
                                                   padx=(8, 4), pady=2)
                box.grid_columnconfigure(0, weight=1)
                ctk.CTkButton(
                    box, text="Remove", width=70, height=22,
                    fg_color="#7F1D1D", hover_color="#991B1B",
                    command=lambda p=provider, kk=k: remove_key(p, kk),
                ).grid(row=i, column=1, padx=(4, 8), pady=2)

        def remove_key(provider: str, k: str) -> None:
            ks = [x for x in (data.get(provider) or []) if x != k]
            data[provider] = ks
            keychain.save(data)
            rebuild(provider)

        def add_key(provider: str, entry) -> None:
            k = entry.get().strip()
            if not k:
                return
            ks = data.get(provider) or []
            if k not in ks:
                ks.insert(0, k)
            data[provider] = ks
            keychain.save(data)
            entry.delete(0, "end")
            rebuild(provider)

        # --- AI runtime: which AI provider(s) the scene director uses ---------
        ai_frame = ctk.CTkFrame(scroll, fg_color=CARD, corner_radius=8)
        ai_frame.grid(row=0, column=0, sticky="ew", padx=4, pady=(6, 8))
        ai_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(ai_frame, text="AI director — which providers to use",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=TEXT).grid(row=0, column=0, sticky="w",
                                           padx=14, pady=(12, 2))
        ctk.CTkLabel(ai_frame, text="Pick one, several, or ALL. With several/all the "
                                    "app auto-switches to the next provider when one "
                                    "fails. Providers without a saved key are skipped.",
                     wraplength=580, justify="left", text_color=TEXT_SECONDARY,
                     font=ctk.CTkFont("Segoe UI", 10)).grid(row=1, column=0, sticky="w",
                                                            padx=14, pady=(0, 4))

        use_all = ctk.BooleanVar(value=ai_pref["strategy"] == "all")
        provider_vars: dict[str, ctk.BooleanVar] = {}
        provider_widgets: dict[str, ctk.CTkCheckBox] = {}

        def toggle_all() -> None:
            for pid, var in provider_vars.items():
                var.set(bool(use_all.get()))
            for w in provider_widgets.values():
                w.configure(state="disabled" if use_all.get() else "normal")

        ctk.CTkCheckBox(ai_frame, text="Use ALL configured AI providers",
                        variable=use_all, command=toggle_all,
                        font=ctk.CTkFont("Segoe UI", 11)).grid(
                            row=2, column=0, sticky="w", padx=14, pady=(2, 4))

        prov_frame = ctk.CTkFrame(ai_frame, fg_color=SURFACE, corner_radius=6)
        prov_frame.grid(row=3, column=0, sticky="ew", padx=14, pady=6)
        for c in range(2):
            prov_frame.grid_columnconfigure(c, weight=1)
        for i, pid in enumerate(keychain.AI_PROVIDER_IDS):
            var = ctk.BooleanVar(value=(pid in ai_pref["providers"]))
            provider_vars[pid] = var
            cb = ctk.CTkCheckBox(prov_frame, text=keychain.PROVIDER_LABELS[pid],
                                 variable=var, font=ctk.CTkFont("Segoe UI", 11))
            provider_widgets[pid] = cb
            cb.grid(row=i // 2, column=i % 2, sticky="w", padx=12, pady=5)

        def save_ai_pref() -> None:
            strategy = "all" if use_all.get() else "list"
            providers = [pid for pid in keychain.AI_PROVIDER_IDS
                         if provider_vars[pid].get()]
            keychain.save_ai_pref(strategy, providers, {})
            self._log("AI director provider selection saved.")
            top.destroy()

        ctk.CTkButton(ai_frame, text="Save AI selection", width=160, height=28,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=save_ai_pref).grid(row=4, column=0, sticky="w",
                                                 padx=14, pady=(8, 12))
        toggle_all()

        # --- API key panels ------------------------------------------------
        r = 1
        for provider in keychain.PROVIDERS:
            frame = ctk.CTkFrame(scroll, fg_color=CARD, corner_radius=8)
            frame.grid(row=r, column=0, sticky="ew", padx=4, pady=(6, 2))
            frame.grid_columnconfigure(0, weight=1)
            r += 1

            count = len(data.get(provider) or [])
            ctk.CTkLabel(frame, text=f"{keychain.PROVIDER_LABELS[provider]}   ({count} saved)",
                         font=ctk.CTkFont("Segoe UI", 13, "bold"),
                         text_color=TEXT).grid(row=0, column=0, sticky="w",
                                               padx=14, pady=(12, 4))

            box = ctk.CTkFrame(frame, fg_color=SURFACE, corner_radius=6)
            box.grid(row=1, column=0, sticky="ew", padx=14)
            box.grid_columnconfigure(0, weight=1)
            panels[provider] = box

            entry = ctk.CTkEntry(frame, show="*", placeholder_text="Paste a new API key…")
            entry.grid(row=2, column=0, sticky="ew", padx=14, pady=(8, 4))
            ctk.CTkButton(frame, text="Add key", width=110, height=26,
                          command=lambda p=provider, e=entry: add_key(p, e))\
                .grid(row=3, column=0, sticky="w", padx=14, pady=(0, 12))

            rebuild(provider)

        ctk.CTkButton(top, text="Close", width=140, height=30,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=top.destroy).pack(pady=(4, 14))

    def _start_generate(self) -> None:
        if self._running:
            return
        pending = list(self._queue)
        self._queue.clear()
        self._refresh_queue()
        if not pending:
            script = self.script_box.get("1.0", "end").strip()
            if not script:
                messagebox.showwarning("No script", "Paste a story script first.")
                return
            pending = [script]
        self._stop_evt.clear()
        self._pause_evt.set()   # SET = running; the worker blocks while it's
                                # unset, so a cleared pause event would hang at
                                # the very first checkpoint with no progress.
        self._paused = False
        self._running = True
        self._queue_total = len(pending)
        self.generate_btn.configure(
            state="disabled",
            text="Working…" if len(pending) == 1 else "Working… 0/%d" % len(pending))
        self.pause_btn.configure(state="normal", text="Pause")
        self.stop_btn.configure(state="normal")
        self.progress.set(0)
        self.progress_pct.configure(text="0%")
        self.stage_label.configure(text="Starting…")
        self.open_btn.configure(state="disabled")
        self.open_video_btn.configure(state="disabled", text="Open video")
        if len(pending) == 1:
            self.title_badge.configure(text="Working…")
        else:
            self.title_badge.configure(text=f"Batch 1/{len(pending)}")

        # Read UI-backed values on the MAIN thread: Tk variables (and widgets)
        # must never be touched from the worker thread or Tk raises
        # "main thread is not in main loop" and the run dies before any
        # progress appears. With a batch every entry uses this one snapshot.
        opts = {
            "voice": self.voice_menu.get(),
            "lang": None if self.lang_menu.get() == "auto" else self.lang_menu.get(),
            "style": self.style_menu.get(),
            "fmt": self.fmt_menu.get(),
            "captions": bool(self.cap_var.get()),
            "music": bool(self.music_var.get()),
            "use_ai": bool(self.ai_var.get()),
            "voiceover": self._voiceover_path,
            "christian": self.style_menu.get() == "christian",
            "caption_style": self.caption_style_menu.get(),
            "caption_size": int(self.caption_size_var.get()),
            "pick_clips": bool(self.pick_var.get()),
        }

        worker = threading.Thread(target=self._work, args=(pending, opts), daemon=True)
        worker.start()
        self._worker = worker

    def _toggle_pause(self) -> None:
        if not self._running:
            return
        if self._paused:
            self._pause_evt.set()
            self._paused = False
            self.pause_btn.configure(text="Pause")
            self._log("Resumed.")
        else:
            self._pause_evt.clear()
            self._paused = True
            self.pause_btn.configure(text="Resume")
            self._log("Paused — will pause after the current clip finishes.")

    def _stop_generate(self) -> None:
        if not self._running:
            return
        self._log("Stopping…")
        self._stop_evt.set()
        self._pause_evt.set()   # unblock a paused worker so it reaches the
                                # next checkpoint and sees the stop flag
        if self._pick_active:
            self._pick_result = None
            self._pick_evt.set()
        self._close_pick()
        self._paused = False
        self.pause_btn.configure(state="disabled", text="Pause")
        self.stop_btn.configure(state="disabled")

    def _work(self, scripts: list[str], opts: dict) -> None:
        from app.assembler import ffmpeg_available
        try:
            if not ffmpeg_available():
                raise RuntimeError(
                    "FFmpeg not found. Run: pip install imageio-ffmpeg")
            self._push(("log", "FFmpeg ready."))

            def progress(msg: str, cur: int = 0, total: int = 0) -> None:
                self._push(("progress", cur, total, msg))
                self._push(("log", msg))

            def one(script: str) -> str:
                return generate_video(
                    script_input=script,
                    output_dir=str(DEFAULT_OUTPUT),
                    project_name="story",
                    voice=opts["voice"],
                    lang=opts["lang"],
                    style=opts["style"],
                    fmt=opts["fmt"],
                    captions=opts["captions"],
                    music=opts["music"],
                    use_ai=opts["use_ai"],
                    user_voiceover=opts["voiceover"],
                    christian=opts["christian"],
                    caption_style=opts["caption_style"],
                    caption_size=opts["caption_size"],
                    picker=self._make_picker() if opts["pick_clips"] else None,
                    stop_event=self._stop_evt,
                    pause_event=self._pause_evt,
                    progress_callback=progress,
                )

            n = len(scripts)
            if n == 1:
                project = one(scripts[0])
                self._push(("done", str(project), None))
                return

            ok = 0
            last_err: str | None = None
            for i, script in enumerate(scripts, start=1):
                if self._stop_evt.is_set():
                    self._push(("cancelled", None))
                    return
                self._push(("batch_item", i, n))
                try:
                    project = one(script)
                    ok += 1
                    self._push(("item_out", i, n, str(project), None))
                except GenerationCancelled:
                    self._push(("cancelled", None))
                    return
                except Exception as e:  # noqa: BLE001
                    last_err = str(e)
                    self._push(("item_out", i, n, None, last_err))
            self._push(("batch_done", ok, n, last_err))
        except GenerationCancelled:
            self._push(("cancelled", None))
        except Exception as e:  # noqa: BLE001
            self._push(("done", None, str(e)))

    def _poll_queue(self) -> None:
        try:
            while True:
                item = self._msg_q.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, cur, total, msg = item
                    frac = (cur / total) if total else 0.0
                    self.progress.set(max(frac, 0.01))
                    self.progress_pct.configure(text=f"{int(frac * 100)}%")
                    self.stage_label.configure(text=msg[:60])
                elif kind == "log":
                    self._append_log(str(item[1]))
                elif kind == "done":
                    _, project, err = item
                    self._running = False
                    self._close_pick()
                    self.generate_btn.configure(state="normal", text="Generate")
                    self.pause_btn.configure(state="disabled", text="Pause")
                    self.stop_btn.configure(state="disabled")
                    self.title_badge.configure(text="Idle")
                    if err:
                        self.progress.set(0)
                        self.progress_pct.configure(text="0%")
                        self.stage_label.configure(text="Failed")
                        self.open_btn.configure(state="disabled")
                        self.open_video_btn.configure(state="disabled")
                        self._append_log(f"ERROR: {err}")
                        messagebox.showerror("Generation failed", err)
                    else:
                        self._last_run = Path(project)
                        self._last_video = self._last_run / "final.mp4"
                        self.progress.set(1.0)
                        self.progress_pct.configure(text="100%")
                        self.stage_label.configure(text="Complete")
                        self.open_btn.configure(state="normal")
                        self.open_video_btn.configure(state="normal",
                                                      text="Open last video")
                        self._append_log(f"Done → {self._last_run}")
                        self._append_log(f"Video  → {self._last_video}")
                        messagebox.showinfo(
                            "Complete",
                            f"Finished video saved to:\n{self._last_video}")
                elif kind == "pick_request":
                    _, idx, query, total, snip, cards = item
                    self._open_pick_panel(idx, query, total, snip, cards)
                elif kind == "batch_item":
                    _ , idx, total = item
                    self.progress.set(0)
                    self.progress_pct.configure(text="0%")
                    self.stage_label.configure(text=f"Video {idx}/{total} starting…")
                    self.generate_btn.configure(text=f"Working… {idx - 1}/{total}")
                    self.title_badge.configure(text=f"Batch {idx}/{total}")
                elif kind == "item_out":
                    _, idx, total, project, err = item
                    if project:
                        self._last_run = Path(project)
                        self._last_video = self._last_run / "final.mp4"
                        self.progress.set(1.0)
                        self.progress_pct.configure(text="100%")
                        self.stage_label.configure(text=f"Video {idx}/{total} complete")
                        self.open_btn.configure(state="normal")
                        self.open_video_btn.configure(state="normal", text="Open video")
                        self._append_log(f"Video {idx}/{total} done → {self._last_run}")
                    else:
                        self.progress.set(0)
                        self.progress_pct.configure(text="0%")
                        self.stage_label.configure(text=f"Video {idx}/{total} failed")
                        self._append_log(f"Video {idx}/{total} FAILED: {err}")
                    self.generate_btn.configure(text=f"Working… {idx}/{total}")
                elif kind == "batch_done":
                    _, ok, total, last_err = item
                    self._running = False
                    self._close_pick()
                    self.generate_btn.configure(state="normal", text="Generate")
                    self.pause_btn.configure(state="disabled", text="Pause")
                    self.stop_btn.configure(state="disabled")
                    self.title_badge.configure(text="Idle")
                    self.progress.set(1.0 if ok else 0.0)
                    self.progress_pct.configure(text="100%" if ok else "0%")
                    self.stage_label.configure(text="Batch complete")
                    summary = f"Batch complete: {ok}/{total} videos rendered."
                    if last_err:
                        summary += f"\nLast failure: {last_err}"
                    self._append_log(summary)
                    msg = summary
                    if self._last_video:
                        msg += f"\n\nLast video:\n{self._last_video}"
                    messagebox.showinfo("Batch complete", msg)
                elif kind == "cancelled":
                    self._running = False
                    self._close_pick()
                    self.generate_btn.configure(state="normal", text="Generate")
                    self.pause_btn.configure(state="disabled", text="Pause")
                    self.stop_btn.configure(state="disabled")
                    self.title_badge.configure(text="Idle")
                    self.progress.set(0)
                    self.progress_pct.configure(text="0%")
                    self.stage_label.configure(text="Stopped")
                    self.open_btn.configure(state="disabled")
                    self.open_video_btn.configure(state="disabled")
                    self._append_log("Run cancelled by user. Partial run folder kept.")
                    messagebox.showinfo(
                        "Stopped",
                        "Run cancelled. Any partial run folder in downloads/ is kept.")
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    # ------------------------------------------------------------------ helpers
    def _make_picker(self) -> Callable:
        """Build the pipeline picker callback (runs on the WORKER thread).

        Downloads all three thumbnails, asks the main thread to show the
        selection window, then blocks until the user picks a clip (or cancels /
        hits Auto / stops). Returns the chosen candidate dict or None."""
        self._pick_evt.clear()

        def _picker(scene, candidates, client, total):
            if self._stop_evt.is_set():
                return None
            idx = int(scene.get("index") or 0)
            query = str(scene.get("search_query") or "")
            snip = str(scene.get("narration") or scene.get("text") or "")[:160]
            tmp = Path(tempfile.mkdtemp(prefix=f"svs_pick_{idx}_"))
            cards = []
            for ci, c in enumerate(candidates):
                thumb = None
                try:
                    dl = getattr(client, "download_thumb", None)
                    if dl:
                        dst = tmp / f"{ci}.jpg"
                        if dl(c, str(dst)) and dst.exists():
                            thumb = str(dst)
                except Exception:
                    thumb = None
                cards.append((c, thumb))
            self._pick_active = True
            self._pick_selected = -1
            self._pick_result = None
            self._pick_evt.clear()
            self._pick_tmp = tmp
            self._pick_candidates = [c for c, _ in cards]
            self._push(("pick_request", idx, query, total, snip, cards))
            while not self._stop_evt.is_set() and not self._pick_evt.wait(0.2):
                pass
            self._pick_active = False
            try:
                shutil.rmtree(tmp, ignore_errors=True)
            except Exception:
                pass
            res = self._pick_result
            self._pick_result = None
            return res

        return _picker

    def _close_pick(self) -> None:
        if self._pick_win is not None:
            try:
                self._pick_win.destroy()
            except Exception:
                pass
            self._pick_win = None
        self._pick_imgs = []
        self._pick_selected = -1
        if self._pick_tmp is not None:
            try:
                shutil.rmtree(self._pick_tmp, ignore_errors=True)
            except Exception:
                pass
            self._pick_tmp = None

    def _pick_done(self, result: dict | None) -> None:
        self._pick_result = result
        self._close_pick()
        self._pick_evt.set()

    def _open_pick_panel(self, idx: int, query: str, total: int, snip: str,
                         cards: list) -> None:
        self._close_pick()
        win = ctk.CTkToplevel(self)
        win.title(f"Choose clip — Scene {idx}")
        win.geometry("1080x470")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.configure(fg_color=BG)
        self._pick_win = win
        win.protocol("WM_DELETE_WINDOW", lambda: self._pick_done(None))

        ctk.CTkLabel(
            win, text=f"Scene {idx} of {total} — pick 1 of 3 video clips",
            font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color=TEXT,
        ).pack(pady=(16, 2))
        ctk.CTkLabel(win, text=f"Search: {query}", wraplength=1000, justify="center",
                     font=ctk.CTkFont("Segoe UI", 11), text_color=ACCENT).pack(pady=(0, 2))
        ctk.CTkLabel(
            win, text=snip or "", wraplength=1000, justify="center",
            font=ctk.CTkFont("Segoe UI", 10), text_color=TEXT_SECONDARY,
        ).pack(pady=(0, 10))

        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(padx=20, fill="x")
        for c in range(3):
            row.grid_columnconfigure(c, weight=1)

        def _select(i: int) -> None:
            self._pick_selected = i
            for k, card in enumerate(card_frames):
                card.configure(fg_color=SURFACE if k != i else ACCENT_SOFT)
                if k == i:
                    card.lift()

        card_frames = []
        for i, (cand, thumb) in enumerate(cards):
            card = ctk.CTkFrame(row, fg_color=SURFACE, corner_radius=10,
                                border_width=2, border_color=BORDER)
            card.grid(row=0, column=i, padx=8, pady=6, sticky="nsew")
            card.bind("<Button-1>", lambda _e, k=i: _select(k))
            card_frames.append(card)

            if thumb:
                try:
                    img = ctk.CTkImage(light_image=Image.open(thumb),
                                       dark_image=Image.open(thumb),
                                       size=(320, 180))
                    self._pick_imgs.append(img)
                    img_lbl = ctk.CTkLabel(card, text="", image=img, fg_color="#000000")
                    img_lbl.pack(padx=6, pady=(6, 2))
                    img_lbl.bind("<Button-1>", lambda _e, k=i: _select(k))
                except Exception:
                    thumb = None
            if not thumb:
                ph = ctk.CTkLabel(card, text="\U0001F3AC\nno preview",
                                  width=320, height=180, fg_color="#101010",
                                  font=ctk.CTkFont("Segoe UI", 11), text_color=TEXT_SECONDARY)
                ph.pack(padx=6, pady=(6, 2))
                ph.bind("<Button-1>", lambda _e, k=i: _select(k))

            meta = f"{str(cand.get('source') or 'clip').upper()}  ·  "
            dur = cand.get("duration")
            meta += f"{float(dur):.0f}s" if dur else "?"
            ctk.CTkLabel(card, text=meta, font=ctk.CTkFont("Segoe UI", 11, "bold"),
                         text_color=TEXT).pack(pady=(4, 0))
            title = str(cand.get("title") or cand.get("search_query") or "clip")[:60]
            ctk.CTkLabel(card, text=title, wraplength=300, justify="center",
                         font=ctk.CTkFont("Segoe UI", 10), text_color=TEXT_SECONDARY)\
                .pack(padx=8, pady=(2, 8))

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(pady=14)

        def _next() -> None:
            i = self._pick_selected
            if i < 0:
                i = 0  # nothing selected → take the first
            chosen = self._pick_candidates[i]
            self._pick_done(chosen if chosen else None)

        ctk.CTkButton(btns, text="Auto (best)", width=120, height=34,
                      command=lambda: self._pick_done(None)).pack(side="left", padx=10)
        ctk.CTkButton(btns, text="Next  \u276f", width=140, height=34,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, command=_next)\
            .pack(side="left", padx=10)
        ctk.CTkButton(btns, text="Cancel", width=120, height=34,
                      command=lambda: self._pick_done(None)).pack(side="left", padx=10)

    def _push(self, item: tuple) -> None:
        self._msg_q.put(item)

    def _log(self, text: str) -> None:
        self._append_log(text)

    def _append_log(self, text: str) -> None:
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")


def os_startfile(path: Path) -> None:
    import os
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)])


def main() -> None:
    app = AutoVideoStudioApp()
    app.mainloop()


if __name__ == "__main__":
    sys.exit(main())