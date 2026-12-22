#!/usr/bin/env python3
"""
AI Story Video Studio — Hugging Face Space web app.

Paste a story script, pick a voice, press Render: narration is synthesized
(Edge-TTS), scenes are timlined to the voice, stock footage is fetched with
fallbacks, word-accurate captions are burned in and a finished MP4 is returned.

Runs the exact same pipeline as the desktop app (app/pipeline.generate_video),
headless. AI director is optional; without keys a local scene parser is used.
"""

from __future__ import annotations

import queue
import threading
import traceback
from pathlib import Path

import gradio as gr

from app import language, tts
from app.pipeline import generate_video

STYLES = ["cinematic", "documentary", "facts", "history", "mystery",
          "sleeping-story", "horror", "emotional", "motivational",
          "news", "drone", "vlog", "noir", "christian"]
FORMATS = ["16:9", "9:16", "1:1"]
CAPTION_STYLES = ["Parrot Pop", "Classic", "Cinematic", "Minimal", "Bold Pop", "Neon", "Serif"]
LANGS = ["auto"] + [lbl for code, lbl in language.LANG_LABELS.items()]
HOME = Path(__file__).resolve().parent
OUT_DIR = HOME / "downloads"

_q: queue.Queue = queue.Queue()
_lock = threading.Lock()
_active = 0


def _worker(script: str, opts: dict) -> None:
    global _active  # noqa: PLW0603
    try:
        _q.put(("log", "Started — narration is being synthesized."))

        def progress(msg: str, cur: int = 0, total: int = 0) -> None:
            _q.put(("progress", cur, total, msg))
            _q.put(("log", msg))

        project = generate_video(
            script_input=script,
            output_dir=str(OUT_DIR),
            project_name="story",
            voice=opts["voice"],
            user_voiceover=opts.get("voiceover"),
            lang=None if opts["lang"] == "auto" else opts["lang"],
            style=opts["style"],
            fmt=opts["fmt"],
            captions=opts["captions"],
            music=opts["music"],
            use_ai=opts["use_ai"],
            christian=opts["style"] == "christian",
            caption_style=opts["caption_style"],
            caption_size=opts["caption_size"],
            progress_callback=progress,
        )
        video = Path(project) / "final.mp4"
        _q.put(("done", str(video)))
    except Exception as e:  # noqa: BLE001
        _q.put(("err", f"{e}\n\n{traceback.format_exc(limit=8)}"))
    finally:
        with _lock:
            _active -= 1


def run(script: str, voice: str, style: str, fmt: str, lang: str,
        voiceover: str | None, captions: bool, music: bool, ai: bool,
        caption_style: str, caption_size: int,
        progress: gr.Progress = gr.Progress()):
    if not script or not script.strip():
        raise gr.Error("Please paste a story script first.")
    if len(script.strip()) > 6000:
        raise gr.Error("Script too long for the free web demo — keep it under ~6000 characters.")

    with _lock:
        if _active >= 1:
            raise gr.Error("Another render is already running — please wait for it to finish.")
        _active += 1

    opts = {
        "voice": voice, "style": style, "fmt": fmt, "lang": lang,
        "captions": captions, "music": music, "use_ai": ai,
        "caption_style": caption_style, "caption_size": caption_size,
        "voiceover": voiceover,
    }
    threading.Thread(target=_worker, args=(script, opts), daemon=True).start()

    last = ""
    pct = 0
    while True:
        try:
            kind, *rest = _q.get(timeout=2)
        except queue.Empty:
            if not _active:
                raise gr.Error("The render stopped unexpectedly — try again.")
            yield None, last, f"{pct}%"
            continue
        if kind == "progress":
            _, cur, total, msg = rest
            if total:
                pct = max(pct, int(cur / total * 100))
            last = msg
            yield None, msg, f"{pct}%"
        elif kind == "log":
            last = str(rest[0])
            yield None, last, f"{pct}%"
        elif kind == "done":
            path = str(rest[0])
            yield path, "Done — enjoy your video!", "100%"
            return
        elif kind == "err":
            raise gr.Error(str(rest[0]))
        progress(int(pct), desc=last)

    yield None, "Finished.", "100%"


def _info() -> str:
    return (
        "Paste a story below and press **Render**. Upload an MP3/WAV voiceover to use "
        "your own TTSMaker, ElevenLabs, or other narration; leave it empty for built-in voice. "
        "The app analyzes word timings and synchronizes scenes and captions.\n\n"
        "• **Built-in voice & music need no keys.**\n"
        "• Optional AI director + stock keys go in your own copy (desktop app) — "
        "here the AI director is off by default.\n"
        "• One render at a time; long stories can take a few minutes."
    )


with gr.Blocks(title="AI Story Video Studio", theme=gr.themes.Base(
        primary_hue="red", neutral_hue="gray")) as demo:
    voices = tts.voice_labels()
    gr.Markdown("# 🎬 AI Story Video Studio\n\n" + _info())
    with gr.Row():
        with gr.Column(scale=2):
            script = gr.Textbox(
                label="Your story script", lines=10, placeholder=(
                    "Paste any story, article or monologue here..."))
            with gr.Row():
                render = gr.Button("Render video", variant="primary", size="lg")
                clear = gr.Button("Clear")
        with gr.Column(scale=1):
            voice = gr.Dropdown(choices=voices, value=voices[0] or None,
                                label="Voice")
            style = gr.Dropdown(choices=STYLES, value="cinematic", label="Style")
            fmt = gr.Dropdown(choices=FORMATS, value="16:9", label="Format")
            lang = gr.Dropdown(choices=LANGS, value="auto", label="Language")
            voiceover = gr.Audio(
                sources=["upload"], type="filepath", label="Optional external voiceover (MP3/WAV)"
            )
            caption_style = gr.Dropdown(choices=CAPTION_STYLES, value="Parrot Pop",
                                        label="Caption style")
            caption_size = gr.Slider(50, 200, value=100, step=5,
                                     label="Caption size (%)")
            with gr.Row():
                captions = gr.Checkbox(value=True, label="Captions")
                music = gr.Checkbox(value=True, label="Music")
            ai = gr.Checkbox(value=False, label="AI director (needs key)")

    video = gr.Video(label="Your video", format="mp4")
    status = gr.Markdown("*Waiting… tell me a story and press Render.*")
    pct = gr.Label("0%")

    render.click(run, inputs=[script, voice, style, fmt, lang, voiceover,
                              captions, music, ai, caption_style, caption_size],
                 outputs=[video, status, pct])
    clear.click(lambda: ("", None, "*Waiting…*", "0%"),
                outputs=[script, video, status, pct])
    demo.load(lambda: pct.update("0%"))

demo.queue(max_size=16, default_concurrency_limit=1).launch(
    server_name="0.0.0.0", show_error=True)