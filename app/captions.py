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


def _max_chars(width: int, height: int) -> int:
    # Vertical 9:16 screens are narrow; wide 16:9 can hold more.
    return 30 if width >= height else 22


def _ends_sentence(word: dict[str, Any]) -> bool:
    """Return True when the spoken token closes a sentence."""
    return bool(re.search(r'[.!?…]["\'”’)]*
def caption_blocks(scenes: list[dict], width: int = 1920, height: int = 1080) -> list[CaptionLine]:
    """Flatten all scenes into caption lines (with word timings)."""
    max_chars = _max_chars(width, height)
    blocks: list[CaptionLine] = []
    for s in scenes:
        for words in _line_words(s, max_chars):
            if not words:
                continue
            blocks.append({"start": words[0]["start"], "end": words[-1]["end"], "words": words})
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
    "Classic": {
        "bold": False, "plain": "#FFFFFF", "highlight": "#FFD54A",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 4, "shadow_w": 0, "spacing": 0, "margin_v": 0.07, "scale": 1.0,
    },
    "Cinematic": {
        "font": "DejaVu Sans", "bold": True,
        "plain": "#FFFFFF", "highlight": "#FFD700",
        "outline": "&H00101828", "shadow": "&HAA000000",
        "outline_w": 6, "shadow_w": 3, "spacing": 2,
        "margin_v": 0.075, "scale": 1.9,
    },
    "Minimal": {
        "bold": False, "plain": "#F5F5F5", "highlight": "#FFE08A",
        "outline": "&H00000000", "shadow": "&H00000000",
        "outline_w": 0, "shadow_w": 0, "spacing": 0, "margin_v": 0.06, "scale": 0.82,
    },
    "Bold Pop": {
        "bold": True, "plain": "#FFFFFF", "highlight": "#FF3B30",
        "outline": "&H00000000", "shadow": "&H78000000",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.08, "scale": 1.3,
    },
    "Neon": {
        "bold": True, "plain": "#00E5FF", "highlight": "#FF44E2",
        "outline": "&H00000000", "shadow": "&H6600E5FF",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.07, "scale": 1.18,
    },
    "Serif": {
        "font": "Georgia", "bold": False, "plain": "#FFFFFF", "highlight": "#FFD54A",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 3, "shadow_w": 1, "spacing": 1, "margin_v": 0.07, "scale": 1.1,
    },
}


# The spoken word highlight cycles through bright colors.
HIGHLIGHT_PALETTE = ["#FF3B30", "#32D74B", "#FFD700", "#FFFFFF"]

def _preset_style(name: str) -> dict[str, Any]:
    return dict(CAPTION_STYLES.get(name or "Cinematic", CAPTION_STYLES["Cinematic"]))


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(int(v), hi))


def build_ass(
    scenes: list[dict],
    width: int = 1920,
    height: int = 1080,
    highlight: str | None = None,
    plain: str | None = None,
    font: str = "DejaVu Sans",
    style: str = "Cinematic",
    size_pct: int = 100,
) -> str:
    blocks = caption_blocks(scenes, width, height)
    st = _preset_style(style)
    base = max(30, min(int(height * 0.052), 76))
    fontsize = _clamp(round(base * float(st.get("scale", 1.0)) * size_pct / 100.0), 16, 140)
    margin_v = max(24, int(height * float(st.get("margin_v", 0.07))))
    plain_hex = _ass_color_hex(plain or st.get("plain", "#FFFFFF"))
    high_hex = _ass_color_hex(highlight or st.get("highlight", "#FFD54A"))
    bold = -1 if st.get("bold") else 0
    italic = -1 if st.get("italic") else 0
    spacing = _clamp(st.get("spacing", 0), 0, 12)
    outline_w = _clamp(st.get("outline_w", 4), 0, 8)
    shadow_w = _clamp(st.get("shadow_w", 0), 0, 8)
    use_font = str(st.get("font") or font)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{use_font},{fontsize},{plain_hex},{high_hex},{st.get('outline', '&H00101828')},{st.get('shadow', '&H64000000')},{bold},{italic},0,0,100,100,{spacing},0,1,{outline_w},{shadow_w},2,{max(40, width // 10)},{max(40, width // 10)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []
    for b in blocks:
        words = b["words"]
        text_parts: list[str] = []
        for word_index, w in enumerate(words):
            cs = _karaoke_duration_cs(words, word_index)
            active_hex = _ass_color_hex(HIGHLIGHT_PALETTE[(word_index // 2) % len(HIGHLIGHT_PALETTE)])
            pop = (
                r"{\fad(70,90)\fscx92\fscy92\t(0,120,\fscx108\fscy108)"
                r"\t(120,210,\fscx100\fscy100)}"
                if word_index == 0 else ""
            )
            text_parts.append(
                pop + f"{{\\b1\\2c{active_hex}&\\kf{cs}}}"
                + _ass_escape(str(w.get('text', '')))
            )
            if w is not words[-1]:
                text_parts.append(" ")
        line = "".join(text_parts)
        events.append(
            "Dialogue: 0,"
            f"{_ass_ts(b['start'])},{_ass_ts(b['end'])},Cap,,0,0,0,,{line}"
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
) -> None:
    project_dir = Path(project_dir)
    (project_dir / "captions.ass").write_text(
        build_ass(scenes, width, height, font=font, style=style, size_pct=size_pct),
        encoding="utf-8",
    )
    (project_dir / "captions.srt").write_text(
        build_srt(scenes, width, height), encoding="utf-8"
    ), str(word.get("text", "")).strip()))


def _line_words(scene: dict, max_chars: int) -> list[list[dict[str, Any]]]:
    words = scene.get("word_timings") or []
    if not words:
        raise RuntimeError(
            "Caption generation requires exact TTS word timings for every scene; "
            "estimated subtitle timing is disabled."
        )

    # Keep captions to 1–3 words, but never join two sentences or bridge a
    # noticeable spoken pause. This prevents fragments such as "sands They".
    lines: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for index, word in enumerate(words):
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
    """ASS karaoke duration until the next word actually begins."""
    word = words[index]
    start = float(word["start"])
    if index + 1 < len(words):
        end = float(words[index + 1]["start"])
    else:
        end = float(word["end"])
    return max(1, int(round((end - start) * 100)))

def caption_blocks(scenes: list[dict], width: int = 1920, height: int = 1080) -> list[CaptionLine]:
    """Flatten all scenes into caption lines (with word timings)."""
    max_chars = _max_chars(width, height)
    blocks: list[CaptionLine] = []
    for s in scenes:
        for words in _line_words(s, max_chars):
            if not words:
                continue
            blocks.append({"start": words[0]["start"], "end": words[-1]["end"], "words": words})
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
    "Classic": {
        "bold": False, "plain": "#FFFFFF", "highlight": "#FFD54A",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 4, "shadow_w": 0, "spacing": 0, "margin_v": 0.07, "scale": 1.0,
    },
    "Cinematic": {
        "font": "DejaVu Sans", "bold": True,
        "plain": "#FFFFFF", "highlight": "#FFD700",
        "outline": "&H00101828", "shadow": "&HAA000000",
        "outline_w": 6, "shadow_w": 3, "spacing": 2,
        "margin_v": 0.075, "scale": 1.9,
    },
    "Minimal": {
        "bold": False, "plain": "#F5F5F5", "highlight": "#FFE08A",
        "outline": "&H00000000", "shadow": "&H00000000",
        "outline_w": 0, "shadow_w": 0, "spacing": 0, "margin_v": 0.06, "scale": 0.82,
    },
    "Bold Pop": {
        "bold": True, "plain": "#FFFFFF", "highlight": "#FF3B30",
        "outline": "&H00000000", "shadow": "&H78000000",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.08, "scale": 1.3,
    },
    "Neon": {
        "bold": True, "plain": "#00E5FF", "highlight": "#FF44E2",
        "outline": "&H00000000", "shadow": "&H6600E5FF",
        "outline_w": 2, "shadow_w": 2, "spacing": 1, "margin_v": 0.07, "scale": 1.18,
    },
    "Serif": {
        "font": "Georgia", "bold": False, "plain": "#FFFFFF", "highlight": "#FFD54A",
        "outline": "&H00101828", "shadow": "&H64000000",
        "outline_w": 3, "shadow_w": 1, "spacing": 1, "margin_v": 0.07, "scale": 1.1,
    },
}


# The spoken word highlight cycles through bright colors.
HIGHLIGHT_PALETTE = ["#FF3B30", "#32D74B", "#FFD700", "#FFFFFF"]

def _preset_style(name: str) -> dict[str, Any]:
    return dict(CAPTION_STYLES.get(name or "Cinematic", CAPTION_STYLES["Cinematic"]))


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(int(v), hi))


def build_ass(
    scenes: list[dict],
    width: int = 1920,
    height: int = 1080,
    highlight: str | None = None,
    plain: str | None = None,
    font: str = "DejaVu Sans",
    style: str = "Cinematic",
    size_pct: int = 100,
) -> str:
    blocks = caption_blocks(scenes, width, height)
    st = _preset_style(style)
    base = max(30, min(int(height * 0.052), 76))
    fontsize = _clamp(round(base * float(st.get("scale", 1.0)) * size_pct / 100.0), 16, 140)
    margin_v = max(24, int(height * float(st.get("margin_v", 0.07))))
    plain_hex = _ass_color_hex(plain or st.get("plain", "#FFFFFF"))
    high_hex = _ass_color_hex(highlight or st.get("highlight", "#FFD54A"))
    bold = -1 if st.get("bold") else 0
    italic = -1 if st.get("italic") else 0
    spacing = _clamp(st.get("spacing", 0), 0, 12)
    outline_w = _clamp(st.get("outline_w", 4), 0, 8)
    shadow_w = _clamp(st.get("shadow_w", 0), 0, 8)
    use_font = str(st.get("font") or font)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{use_font},{fontsize},{plain_hex},{high_hex},{st.get('outline', '&H00101828')},{st.get('shadow', '&H64000000')},{bold},{italic},0,0,100,100,{spacing},0,1,{outline_w},{shadow_w},2,{max(40, width // 10)},{max(40, width // 10)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []
    for b in blocks:
        words = b["words"]
        text_parts: list[str] = []
        for word_index, w in enumerate(words):
            cs = max(1, int(round((float(w["end"]) - float(w["start"])) * 100)))
            active_hex = _ass_color_hex(HIGHLIGHT_PALETTE[(word_index // 2) % len(HIGHLIGHT_PALETTE)])
            pop = (
                r"{\fad(70,90)\fscx92\fscy92\t(0,120,\fscx108\fscy108)"
                r"\t(120,210,\fscx100\fscy100)}"
                if word_index == 0 else ""
            )
            text_parts.append(
                pop + f"{{\\b1\\2c{active_hex}&\\kf{cs}}}"
                + _ass_escape(str(w.get('text', '')))
            )
            if w is not words[-1]:
                text_parts.append(" ")
        line = "".join(text_parts)
        events.append(
            "Dialogue: 0,"
            f"{_ass_ts(b['start'])},{_ass_ts(b['end'])},Cap,,0,0,0,,{line}"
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
) -> None:
    project_dir = Path(project_dir)
    (project_dir / "captions.ass").write_text(
        build_ass(scenes, width, height, font=font, style=style, size_pct=size_pct),
        encoding="utf-8",
    )
    (project_dir / "captions.srt").write_text(
        build_srt(scenes, width, height), encoding="utf-8"
    )