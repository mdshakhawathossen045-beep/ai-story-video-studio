"""Local word-timing extraction for user-supplied narration audio.

Uses Faster-Whisper on CPU; no paid speech API or provider key is required.
The supplied script remains the caption source. Recognized word timestamps are
matched back to the script before the normal strict scene/caption alignment.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", (text or "").lower().replace("’", "'"))


def transcribe_and_align(audio_path: str | Path, script_text: str, progress=None):
    """Return a narration-like object with script words and audio timestamps."""
    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Voiceover file not found: {path}")
    if path.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("Voiceover is too large. Please upload an audio file under 100 MB.")

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "External voice alignment is unavailable because faster-whisper is not installed."
        ) from exc

    if progress:
        progress("Analyzing uploaded voice and finding word timings...", 0, 1)
    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(path), beam_size=5, word_timestamps=True, vad_filter=True
    )
    heard: list[dict[str, Any]] = []
    for segment in segments:
        for word in (segment.words or []):
            token_list = _tokens(word.word)
            if not token_list:
                continue
            # A recognized boundary can occasionally contain multiple tokens.
            duration = max(0.02, float(word.end) - float(word.start))
            for i, token in enumerate(token_list):
                heard.append({
                    "text": token,
                    "start": float(word.start) + duration * i / len(token_list),
                    "end": float(word.start) + duration * (i + 1) / len(token_list),
                })

    expected = _tokens(script_text)
    if not heard or not expected:
        raise RuntimeError("Could not detect spoken words in the uploaded voiceover.")

    actual = [w["text"] for w in heard]
    matcher = SequenceMatcher(a=expected, b=actual, autojunk=False)
    mapped: list[dict[str, Any] | None] = [None] * len(expected)
    matched = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                mapped[i1 + offset] = dict(heard[j1 + offset])
                matched += 1
        elif tag == "replace" and i2 > i1 and j2 > j1:
            start = heard[j1]["start"]
            end = heard[j2 - 1]["end"]
            count = i2 - i1
            for offset in range(count):
                mapped[i1 + offset] = {
                    "text": expected[i1 + offset],
                    "start": start + (end - start) * offset / count,
                    "end": start + (end - start) * (offset + 1) / count,
                }
            matched += min(i2 - i1, j2 - j1)

    match_ratio = matched / max(1, len(expected))
    if match_ratio < 0.72:
        raise RuntimeError(
            "The uploaded voice does not closely match the supplied script "
            f"(word match {match_ratio:.0%}). Please check that the voice reads the same script."
        )

    # Fill isolated omitted words between neighboring recognized timings. This
    # preserves a continuous caption track while keeping matched words anchored.
    for index, item in enumerate(mapped):
        if item is not None:
            continue
        left = next((mapped[k] for k in range(index - 1, -1, -1) if mapped[k]), None)
        right = next((mapped[k] for k in range(index + 1, len(mapped)) if mapped[k]), None)
        start = float(left["end"]) if left else 0.0
        end = float(right["start"]) if right else start + 0.12
        if end <= start:
            end = start + 0.08
        mapped[index] = {
            "text": expected[index],
            "start": start,
            "end": min(end, start + max(0.08, (end - start) / (index + 1))),
        }

    words = [
        SimpleNamespace(
            text=str(item["text"]),
            start=round(float(item["start"]), 3),
            end=round(max(float(item["start"]) + 0.02, float(item["end"])), 3),
        )
        for item in mapped if item is not None
    ]
    duration = max(float(heard[-1]["end"]), max(w.end for w in words))
    if progress:
        progress(f"Voice analyzed ({len(words)} script words; language: {info.language})", 1, 1)
    return SimpleNamespace(words=words, duration=duration)
