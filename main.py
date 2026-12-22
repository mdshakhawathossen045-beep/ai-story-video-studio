#!/usr/bin/env python3
"""
AI Story Video Studio — one-click: script text → finished MP4.

Voice is the master clock: Edge-TTS narration (with word timestamps) sets
every scene duration, clips are trimmed to fit, captions are burned in
word-by-word, and optional background music is ducked under the voice.

Examples:
  python main.py -s my_story.txt --format 9:16
  python main.py -s my_story.txt --voice "Female 1 (American)" --style horror --music
  python main.py -s my_story.txt --voiceover my_voice.mp3 --no-music
  python main.py --list-voices
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv


def build_parser() -> argparse.ArgumentParser:
    from app import language

    p = argparse.ArgumentParser(prog="story-video-studio")
    p.add_argument("-s", "--script", help="Script .txt path or raw text")
    p.add_argument("-o", "--output", default="downloads")
    p.add_argument("--name", default=None, help="Run folder prefix")
    p.add_argument("--voice", default=None, help="Voice label, e.g. 'Female 1 (American)'")
    p.add_argument("--style", default="cinematic",
                   choices=["cinematic", "documentary", "facts", "history", "mystery",
                            "sleeping-story", "christian", "horror", "emotional",
                            "motivational", "news", "drone", "vlog", "kids", "noir"])
    p.add_argument("--format", dest="fmt", default="16:9", choices=["16:9", "9:16", "1:1"])
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--height", type=int, default=None)
    p.add_argument("--no-captions", action="store_true")
    p.add_argument("--no-music", action="store_true")
    p.add_argument("--voiceover", default=None, help="Use your own audio instead of TTS")
    p.add_argument("--source", choices=["auto", "mixkit", "pixabay", "coverr", "pexels"],
                   default="auto")
    p.add_argument("--lang", default="auto",
                   choices=list(language.LANG_LABELS),
                   help="Narration language (auto = detect from script)")
    p.add_argument("--api-key", default=None, help="Pixabay key (optional)")
    p.add_argument("--pexels-key", default=None, help="Pexels key (optional)")
    p.add_argument("--max-scenes", type=int, default=None)
    p.add_argument("--no-ai", action="store_true", help="Skip OpenRouter director")
    p.add_argument("--pace", type=float, default=0.75)
    p.add_argument("--no-fallbacks", action="store_true")
    p.add_argument("--list-voices", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)

    from app.pipeline import generate_video
    from app import tts

    if args.list_voices:
        print("Available voices:")
        for label, vid in tts.VOICES.items():
            print(f"  {label:<24} -> {vid}")
        return 0

    if not args.script:
        print("Provide -s script (or --list-voices).")
        return 1

    api_key = args.api_key or os.getenv("PIXABAY_API_KEY", "").strip() or None
    pexels_key = args.pexels_key or os.getenv("PEXELS_API_KEY", "").strip() or None

    def progress(msg: str, cur: int = 0, total: int = 0) -> None:
        if total:
            print(f"[{cur}/{total}] {msg}", flush=True)
        else:
            print(msg, flush=True)

    try:
        project_dir = generate_video(
            script_input=args.script,
            output_dir=args.output,
            project_name=args.name,
            voice=args.voice,
            style=args.style,
            fmt=args.fmt,
            captions=not args.no_captions,
            music=not args.no_music,
            source=args.source,
            api_key=api_key,
            pexels_key=pexels_key,
            max_scenes=args.max_scenes,
            use_ai=not args.no_ai,
            lang=None if args.lang == "auto" else args.lang,
            user_voiceover=args.voiceover,
            enable_fallbacks=not args.no_fallbacks,
            pace_sec=args.pace,
            progress_callback=progress,
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    final = Path(project_dir) / "final.mp4"
    print(f"\nRun folder: {project_dir}")
    if final.exists():
        print(f"Final video: {final}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
