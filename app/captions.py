"""
Styled captions powered by real word timestamps.

- captions.ass  → burned into the final video (word-by-word highlight
                  as the narration speaks, just like Shorts/Reels).
- captions.srt  → for editors that prefer external subtitle files.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

CaptionLine = dict[str, Any]


def make_hook_title(script: str, max_words: int = 7) -> str:
    """Create a short, non-spoken top hook from the opening narration."""
    raw = str(script or "").replace("\\n", "\n")
    lines = []
    for line in raw.splitlines():
        clean = re.sub(r"\[(?:subtitles?|captions?)\s*:\s*(?:on|off)\s*\]", "", line, flags=re.I).strip()
        clean = re.sub(r"^\[\s*(?:scene|clip|part)\s*\d+[^\]]*\]\s*", "", clean, flags=re.I).strip()
        if clean:
            lines.append(clean)
    text = " ".join(lines)
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    opening = next((s.strip() for s in sentences if s.strip()), "")
    words = opening.split()
    max_words = min(int(max_words), 5)
    if len(words) > max_words:
        opening = " ".join(words[:max_words]).rstrip(" ,;:") + "…"
    return opening.upper()


def _max_chars(width: int, height: int) -> int:
    # Vertical 9:16 screens are narrow; wide 16:9 can hold more.
    return 30 if width >= height else 22


def _ends_sentence(word: dict[str, Any]) -> bool:
    """Return True when the spoken token closes a sentence."""
    return bool(re.search(r"""[.!?…]["'”’)]*$""", str(word.get("text", "")).strip()))


def _line_words(scene: dict, max_chars: int) -> list[list[dict[str, Any]]]:
    words = scene.get("word_timings") or []
    if not words:
        raise RuntimeError(
            "Caption generation requires exact TTS word timings for every scene; "
            "estimated subtitle timing is disabled."
        )

    # Keep chunks to 1–3 words, but never join different sentences or bridge
    # a noticeable spoken pause.
    lines: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for word in words:
        if current:
            previous = current[-1]
            gap = max(0.0, float(word["start"]) - float(previous["end"]))
            if _ends_sentence(previous) or gap >= 0.35 or len(current) >= 3:
                lines.append(current)
                current = []
        current.append(word)
    if current:
        lines.append(current)
    return lines


def _karaoke_duration_cs(words: list[dict[str, Any]], index: int) -> int:
    """Keep the active word highlighted until the next word actually starts."""
    end = float(words[index + 1]["start"]) if index + 1 < len(words) else float(words[index]["end"])
    return max(1, int(round((end - float(words[index]["start"])) * 100)))

def caption_blocks(scenes: list[dict], width: int = 1920, height: int = 1080) -> list[CaptionLine]:
    """Flatten all scenes into caption lines (with word timings)."""
    max_chars = _max_chars(width, height)
    blocks: list[CaptionLine] = []
    for s in scenes:
        for words in _line_words(s, max_chars):
            if not words:
                continue
            blocks.append({"start": words[0]["start"], "end": words[-1]["end"], "words": words})
    # Keep the final spoken phrase visible briefly so the closing question is
    # readable instead of disappearing on the exact final syllable.
    if blocks:
        blocks[-1]["end"] = float(blocks[-1]["end"]) + 1.2
    return blocks


# ---------------------------------------------------------------------------
# ASS (Advanced SubStation Alpha) — burned by FFmpeg's `subtitles` filter.
# ---------------------------------------------------------------------------

def _ass_color_hex(hexstr: str) -> str:
    hexstr = hexstr.lstrip("#")
    r, g, b = int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16)
    return f"&H00{b:02X}{g:02X}{r:02X}"


# Caption style presets (name -> ASS look). "scale" multiplies the default
# font size; the UI's size slider scales it further. All styles sit centered
# near the bottom so they never cover the subject.
CAPTION_STYLES: dict[str, dict[str, Any]] = {
    "Parrot Pop": {
        "font": "DejaVu Sans", "bold": True,
        "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00000000", "shadow": "&H88000000",
        "outline_w": 5, "shadow_w": 3, "spacing": 1,
        "margin_v": 0.075, "scale": 1.55,
    },
    "Classic": {
        "bold": False, "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 4, "shadow_w": 0, "spacing": 0, "margin_v": 0.07, "scale": 1.0,
    },
    "Cinematic": {
        "font": "DejaVu Sans", "bold": True,
        "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00101828", "shadow": "&HAA000000",
        "outline_w": 4, "shadow_w": 3, "spacing": 1,
        "margin_v": 0.075, "scale": 1.45,
    },
    "Minimal": {
        "bold": False, "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00000000", "shadow": "&H00000000",
        "outline_w": 0, "shadow_w": 0, "spacing": 0, "margin_v": 0.06, "scale": 0.82,
    },
    "Bold Pop": {
        "bold": True, "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00000000", "shadow": "&H78000000",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.08, "scale": 1.3,
    },
    "Neon": {
        "bold": True, "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00000000", "shadow": "&H88000000",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.07, "scale": 1.18,
    },
    "Serif": {
        "font": "Georgia", "bold": False, "plain": "#FFFFFF", "highlight": "#FFE66D",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 3, "shadow_w": 1, "spacing": 1, "margin_v": 0.07, "scale": 1.1,
    },
}


# Keep every caption chunk white by default. Highlight only the currently
# spoken word: yellow is used most often, with occasional vivid red or green.
# One accent is assigned per chunk, so red and green never flash together.
HIGHLIGHT_PALETTE = [
    "#FFD84D", "#FFD84D", "#FFD84D", "#FF4D4D",
    "#FFD84D", "#FFD84D", "#55D96B", "#FFD84D",
]

def _preset_style(name: str) -> dict[str, Any]:
    return dict(CAPTION_STYLES.get(name or "Parrot Pop", CAPTION_STYLES["Parrot Pop"]))


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(int(v), hi))


def build_ass(
    scenes: list[dict],
    width: int = 1920,
    height: int = 1080,
    highlight: str | None = None,
    plain: str | None = None,
    font: str = "DejaVu Sans",
    style: str = "Parrot Pop",
    size_pct: int = 100,
    title: str | None = None,
) -> str:
    blocks = caption_blocks(scenes, width, height)
    st = _preset_style(style)
    # Large kinetic captions, constrained by both frame height and width.
    base = min(height * 0.072, width * 0.085)
    fontsize = _clamp(round(base * float(st.get("scale", 1.0)) * size_pct / 100.0), 28, 128)
    margin_v = max(24, int(height * float(st.get("margin_v", 0.07))))
    plain_hex = _ass_color_hex(plain or st.get("plain", "#FFFFFF"))
    high_hex = _ass_color_hex(highlight or st.get("highlight", "#FFD54A"))
    bold = -1 if st.get("bold") else 0
    italic = -1 if st.get("italic") else 0
    spacing = _clamp(st.get("spacing", 0), 0, 12)
    outline_w = _clamp(st.get("outline_w", 4), 0, 8)
    shadow_w = _clamp(st.get("shadow_w", 0), 0, 8)
    use_font = str(st.get("font") or font)

    hook_fontsize = _clamp(round(height * 0.034), 38, 76)
    hook_style = (
        f"Style: Hook,DejaVu Sans,{hook_fontsize},&H00FFFFFF,&H006DE6FF,"
        f"&H00000000,&H30101018,-1,0,0,0,100,100,0,0,3,2,1,8,40,40,"
        f"{max(18, int(height * 0.045))},1\n" if title else ""
    )
    cta_fontsize = _clamp(round(height * 0.035), 30, 64)
    cta_style = (
        f"Style: CTA,DejaVu Sans,{cta_fontsize},&H00FFFFFF,&H006DE6FF,"
        f"&H00101010,&H001D3FE8,-1,0,0,0,100,100,1,0,3,3,2,5,30,30,0,1\n"
    )

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{use_font},{fontsize},{plain_hex},{high_hex},{st.get('outline', '&H00101828')},{st.get('shadow', '&H64000000')},{bold},{italic},0,0,100,100,{spacing},0,1,{outline_w},{shadow_w},2,{max(40, width // 10)},{max(40, width // 10)},{margin_v},1
{hook_style}{cta_style}
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []
    for block_index, b in enumerate(blocks):
        words = b["words"]
        text_parts: list[str] = []
        line_hex = _ass_color_hex("#FFFFFF")
        # The accent belongs to the caption chunk, not each word. This keeps
        # a 1–3 word phrase visually consistent and prevents mixed red/green.
        active_hex = _ass_color_hex(HIGHLIGHT_PALETTE[block_index % len(HIGHLIGHT_PALETTE)])
        for word_index, w in enumerate(words):
            cs = _karaoke_duration_cs(words, word_index)
            # Each word starts hidden, then pops up at its own spoken timestamp.
            offset_cs = max(0, int(round((float(w["start"]) - float(b["start"])) * 100)))
            pop = (
                r"{\fad(35,110)\alpha&HFF&\fscx72\fscy72"
                + rf"\t({offset_cs},{offset_cs + 70},\alpha&H00&\fscx112\fscy112)"
                + rf"\t({offset_cs + 70},{offset_cs + 145},\fscx100\fscy100)"
                + "}"
            )
            text_parts.append(
                pop + rf"{{\b1\1c{line_hex}&\2c{active_hex}&\kf{cs}}}"
                + _ass_escape(str(w.get('text', '')))
            )
            if word_index < len(words) - 1:
                text_parts.append(" ")
        line = "".join(text_parts)
        events.append(
            "Dialogue: 0,"
            f"{_ass_ts(b['start'])},{_ass_ts(b['end'])},Cap,,0,0,0,,{line}"
        )

    if title and blocks:
        safe_title = _ass_escape(str(title).strip().upper())
        if safe_title:
            # Keep the hook as a brief opening label, not a banner across the whole video.
            hook_end = min(4.0, max(float(b["end"]) for b in blocks))
            hook_y = max(20, int(height * 0.045))
            events.append(
                "Dialogue: 1,"
                f"{_ass_ts(0)},{_ass_ts(hook_end)},Hook,,0,0,0,,"
                + r"{\an8\pos(" + str(width // 2) + "," + str(hook_y) + r")\fad(180,180)}"
                + safe_title
            )

    # Add a graphic CTA only when the script itself speaks the relevant words.
    # Word timings come from Edge-TTS, so the graphic appears with the spoken CTA.
    timed_words = [
        {"text": str(w.get("text", "")), "start": float(w["start"]), "end": float(w["end"])}
        for block in blocks for w in block["words"]
    ]
    tokens = [re.sub(r"[^a-z0-9]+", "", w["text"].lower()) for w in timed_words]
    last_time = max((w["end"] for w in timed_words), default=0.0)

    def _phrase_index(phrase: tuple[str, ...]) -> int | None:
        size = len(phrase)
        for pos in range(max(0, len(tokens) - size + 1)):
            if tuple(tokens[pos:pos + size]) == phrase:
                return pos
        return None

    cta_index = next(
        (i for i, token in enumerate(tokens) if token in {"subscribe", "subscribes", "subscribed"}),
        None,
    )
    if cta_index is None:
        cta_index = _phrase_index(("click", "the", "bell", "icon"))
    if cta_index is None:
        cta_index = _phrase_index(("click", "bell", "icon"))
    if cta_index is None:
        cta_index = _phrase_index(("follow", "this", "channel"))
    if cta_index is not None and last_time > 0:
        start = timed_words[cta_index]["start"]
        end = min(last_time, start + 3.0)
        if end - start >= 0.45:
            cta_label = "FOLLOW" if tokens[cta_index] == "follow" else "SUBSCRIBE"
            anim = r"{\an5\fad(120,220)\fscx78\fscy78\t(0,180,\fscx108\fscy108)\t(180,300,\fscx100\fscy100)}"
            x = width // 2
            y = int(height * 0.72)
            events.append(
                "Dialogue: 2,"
                f"{_ass_ts(start)},{_ass_ts(end)},CTA,,0,0,0,,"
                + anim + cta_label
            )
            # A simple vector bell is used instead of emoji, avoiding font/rendering issues.
            bell_x = x + int(cta_fontsize * 2.8)
            bell_y = y - int(cta_fontsize * 0.45)
            bell = (
                r"{\an7\pos(" + str(bell_x) + "," + str(bell_y) + r")"
                r"\p1\bord1\shad1\1c&H00FFFFFF&}"
                r"m 22 4 l 16 7 l 12 14 l 11 29 l 6 35 l 6 39 l 38 39 l 38 35 "
                r"l 33 29 l 32 14 l 28 7 l 22 4 "
                r"m 18 43 b 18 49 26 49 26 43 l 18 43"
                r"{\p0}"
            )
            events.append(
                "Dialogue: 3,"
                f"{_ass_ts(start)},{_ass_ts(end)},CTA,,0,0,0,," + bell
            )

    part_two_index = _phrase_index(("part", "two"))
    if part_two_index is None:
        part_two_index = _phrase_index(("part", "2"))
    if part_two_index is not None and last_time > 0:
        start = timed_words[part_two_index]["start"]
        end = min(last_time, start + 2.8)
        if end - start >= 0.45:
            events.append(
                "Dialogue: 2,"
                f"{_ass_ts(start)},{_ass_ts(end)},CTA,,0,0,0,,"
                + r"{\an5\fad(160,260)\fscx75\fscy75\t(0,220,\fscx105\fscy105)}"
                + "PART 2?"
            )

    if not events:
        return header + "; (no captions)\n"
    return header + "\n".join(events) + "\n"


def _ass_escape(text: str) -> str:
    return text.replace("{", "｛").replace("}", "｝").replace("\n", " ").replace("\r", " ")


def _ass_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_srt(scenes: list[dict], width: int = 1920, height: int = 1080) -> str:
    blocks = caption_blocks(scenes, width, height)
    out = []
    for i, b in enumerate(blocks, start=1):
        text = " ".join(str(w.get("text", "")) for w in b["words"])
        out.append(_srt_block(i, b["start"], b["end"], text))
    return "\n".join(out)


def _srt_block(n: int, start: float, end: float, text: str) -> str:
    return f"{n}\n{_srt_ts(start)} --> {_srt_ts(end)}\n{text}\n"


def _srt_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_captions(
    project_dir: Path,
    scenes: list[dict],
    width: int = 1920,
    height: int = 1080,
    font: str = "Segoe UI",
    style: str = "Cinematic",
    size_pct: int = 100,
    title: str | None = None,
) -> None:
    project_dir = Path(project_dir)
    (project_dir / "captions.ass").write_text(
        build_ass(scenes, width, height, font=font, style=style, size_pct=size_pct, title=title),
        encoding="utf-8",
    )
    (project_dir / "captions.srt").write_text(
        build_srt(scenes, width, height), encoding="utf-8"
    )