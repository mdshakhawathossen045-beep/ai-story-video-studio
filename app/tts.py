"""
Edge-TTS narration engine — free neural voices, no API key.

Synthesizes the full narration into an MP3 and returns word-level
timestamps ({word, start, end} in seconds). Those timestamps are the
master clock: scenes get their real duration, clips are trimmed to fit,
and captions highlight words exactly as they are spoken.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

# Curated favorites + every available Edge-TTS voice (label -> voice id).
# Generated from `edge-tts --list-voices`; see app/tts_voices.py.
from app.tts_voices import DEFAULT_LABEL, VOICES


@dataclass
class WordTiming:
    text: str
    start: float
    end: float


@dataclass
class Narration:
    path: Path
    duration: float
    words: list[WordTiming] | None = None

    @property
    def last_word_end(self) -> float:
        if self.words:
            return self.words[-1].end
        return self.duration


def voice_ids() -> list[str]:
    return list(VOICES.values())


def voice_labels() -> list[str]:
    return list(VOICES.keys())


def voice_for_lang(lang: str | None) -> str | None:
    """Return a voice id whose locale matches `lang` (or None to keep default)."""
    from app.language import LOCALES

    if not lang:
        return None
    locale = (LOCALES.get(lang) or "").lower()
    if not locale:
        return None
    for vid in VOICES.values():
        if vid.lower().startswith(locale + "-"):
            return vid
    prefix = locale.split("-")[0] + "-"
    for vid in VOICES.values():
        if vid.lower().startswith(prefix):
            return vid
    return None


def resolve_voice(voice: str | None, lang: str | None = None) -> str:
    """Accept a label or a raw edge-tts id; return an id.

    When `voice` is empty, pick a voice suited to `lang` (locale prefix
    match) so narration reads naturally in the script's language.
    """
    if not voice:
        if lang:
            vid = voice_for_lang(lang)
            if vid:
                return vid
        return VOICES[DEFAULT_LABEL]
    voice = voice.strip()
    if voice in VOICES:
        return VOICES[voice]
    for label, vid in VOICES.items():
        if voice.lower() == label.lower():
            return vid
    return voice


def clean_text_for_tts(text: str) -> str:
    """Make narration safe + natural for Edge-TTS."""
    text = (text or "").strip()
    text = text.replace("\r", "\n")
    text = re.sub(r"[<>]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def narration_line(scene: dict) -> str:
    """
    Return the narration-only text of a scene: drop visual lines,
    `query:` lines and `Scene N:` headers that are not spoken.
    """
    narr = str(scene.get("narration") or "").strip()
    if narr:
        return narr
    text = str(scene.get("text") or "").strip()
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        if re.match(r"(?i)^query\s*:", line):
            continue
        if re.match(r"(?i)^\s*\[(?:scene|clip|part)\s*\d+[^]]*\]\s*$", line):
            continue
        if re.match(r"(?i)^\s*\[(?:subtitles?|captions?)\s*:\s*(?:on|off)\s*\]\s*$", line):
            continue
        if re.match(r"(?i)^(scene|clip|part)\s*\d+\s*[:.\-–—]\s*", line):
            continue
        lines.append(line)
    return " ".join(lines).strip()


def build_narration_text(scenes: list[dict]) -> str:
    """Concatenate all scene narration into one continuous read."""
    parts = []
    for s in scenes:
        t = narration_line(s)
        if not t:
            continue
        parts.append(t)
    return clean_text_for_tts(" ".join(parts))


def synthesize(
    text: str,
    out_path: str | Path,
    voice: str | None = None,
    lang: str | None = None,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
) -> Narration:
    """
    Generate narration MP3 from `text` and return word timings.

    `lang` (e.g. "es", "hi") chooses a matching voice automatically when
    `voice` is not set. Raises RuntimeError if TTS is unavailable.
    """
    import edge_tts

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = clean_text_for_tts(text)
    if not text:
        raise ValueError("Empty narration text")

    vid = resolve_voice(voice, lang)

    audio_chunks: list[bytes] = []
    boundaries: list[tuple[int, int, str]] = []

    async def _run() -> None:
        communicate = edge_tts.Communicate(
            text, vid, rate=rate, pitch=pitch, volume=volume,
            boundary="WordBoundary",
        )
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_chunks.append(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                boundaries.append(
                    (
                        int(chunk.get("offset", 0)),
                        int(chunk.get("duration", 0)),
                        str(chunk.get("text", "")),
                    )
                )

    try:
        asyncio.run(_run())
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Edge-TTS synthesis failed: {e}") from e

    if not audio_chunks:
        raise RuntimeError("Edge-TTS returned no audio (network / provider issue).")

    out_path.write_bytes(b"".join(audio_chunks))
    duration = _measure_duration(out_path)

    # Keep Edge-TTS boundary offsets as the master clock. Most events are
    # individual words; split only multi-word events proportionally. Do not
    # push timestamps forward to hide overlaps, which can accumulate drift.
    words: list[WordTiming] = []
    for offset, dur, tok in boundaries:
        tok = (tok or "").strip()
        if not tok:
            continue
        toks = [t for t in re.split(r"(\s+)", tok) if t.strip()]
        if not toks:
            continue
        block_start = offset / 10_000_000.0
        block_dur = max(0.02, dur / 10_000_000.0)
        if len(toks) == 1:
            start = max(0.0, block_start)
            end = max(start + 0.02, block_start + block_dur)
            words.append(WordTiming(toks[0], round(start, 3), round(end, 3)))
            continue
        weights = [max(1.0, len(t) + 1.0) for t in toks]
        total_w = sum(weights)
        t0 = block_start
        for tkn, weight in zip(toks, weights):
            chunk_dur = block_dur * (weight / total_w)
            start = max(0.0, t0)
            end = max(start + 0.02, t0 + chunk_dur)
            words.append(WordTiming(tkn, round(start, 3), round(end, 3)))
            t0 += chunk_dur

    if words and (words[-1].end < duration * 0.3 or words[-1].end > duration * 2.5):
        words = []

    if words:
        return Narration(path=out_path, duration=float(duration), words=words)
    return Narration(path=out_path, duration=float(duration), words=None)


def _measure_duration(path: Path) -> float:
    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(str(path))
        if audio is not None and getattr(audio.info, "length", None):
            return float(audio.info.length)
    except Exception:
        pass
    if path.suffix.lower() == ".wav":
        import wave

        with wave.open(str(path), "rb") as wf:
            return wf.getnframes() / float(wf.getframerate())
    return 0.0
