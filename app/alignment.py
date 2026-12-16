"""
Voice → scene alignment.

Given the narration word timeline from TTS and the scene list, finds which
narration words belong to which scene and assigns each scene an exact
(start, end) on the master clock. This replaces the old word-count estimate:
the voice is the master clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.timing import MIN_CLIP_SEC, estimate_seconds_from_words

# Padding around each spoken scene (seconds).
PRE_PAD = 0.35
POST_PAD = 0.55
MIN_GAP = 0.30
TAIL_SEC = 0.60


def _scene_narration(scene: dict) -> str:
    from app.tts import narration_line

    return narration_line(scene)


def tokens_of(text: str) -> list[str]:
    import re

    # Keep apostrophes inside contractions/possessives (e.g. "history's")
    # because Edge-TTS reports those as a single word boundary. Normalize
    # curly apostrophes so narration and TTS tokens compare consistently.
    normalized = (text or "").lower().replace("’", "'").replace("‘", "'")
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", normalized)

def _find_run(norm_words: list[str], needle: list[str], start: int = 0) -> int:
    """Index of first occurrence of needle in norm_words at/after start."""
    if not needle:
        return -1
    n, m = len(norm_words), len(needle)
    i = start
    while i + m <= n:
        if norm_words[i] == needle[0]:
            j = 1
            while j < m and norm_words[i + j] == needle[j]:
                j += 1
            if j == m:
                return i
        i += 1
    return -1


def align_scenes(scenes: list[dict], narration: Any) -> tuple[list[dict], float]:
    """
    Returns (scenes, narration_total_sec).

    narration.words: list of word timings (text/start/end) on the global clock.
    narration.duration: total audio length.

    Sets on each scene: start_sec, end_sec, duration_sec, duration_sec_needed,
    timeline_start_sec, timeline_end_sec, word_timings (absolute seconds),
    aligned (bool), tts_failed (bool).
    """
    narration_words = list(getattr(narration, "words") or [])
    gap_ok = bool(narration_words)
    # Edge-TTS normally emits one word per boundary, but some voices may
    # group multiple words or punctuation-only events into a boundary. Flatten
    # the spoken token stream while retaining the source timing for each token.
    # This keeps scene matching independent of provider boundary grouping.
    timed_tokens = [
        (token, word)
        for word in narration_words
        for token in tokens_of(word.text)
    ]
    norm_all = [token for token, _word in timed_tokens]
    global_pos = 0
    scenes = [dict(s) for s in scenes]

    for scene in scenes:
        needle = tokens_of(_scene_narration(scene))
        scene["word_timings"] = []
        scene["aligned"] = False
        scene["tts_failed"] = not gap_ok
        if gap_ok and needle:
            hit = _find_run(norm_all, needle, global_pos)
            if hit >= 0:
                span = timed_tokens[hit : hit + len(needle)]
                if span:
                    global_pos = hit + len(span)
                    timed_words = [word for _token, word in span]
                    scene["word_timings"] = [
                        {
                            "text": token,
                            "start": round(word.start, 3),
                            "end": round(word.end, 3),
                        }
                        for token, word in span
                    ]
                    scene["aligned"] = True
                    scene["_raw_start"] = max(0.0, timed_words[0].start - PRE_PAD)
                    scene["_raw_end"] = timed_words[-1].end + POST_PAD

    # Word-accurate captions require every scene to map to real TTS word timings.
    # Never invent estimated timings: fail the render if alignment is incomplete.
    unmatched = [
        str(scene.get("index", i + 1))
        for i, scene in enumerate(scenes)
        if not scene.get("aligned") or not scene.get("word_timings")
    ]
    if unmatched:
        raise RuntimeError(
            "Exact subtitle alignment failed for scene(s): "
            + ", ".join(unmatched)
            + ". No approximate word timings will be used."
        )

    # Ordering + minimum gaps + clamping.
    prev_end = 0.0
    total_end = 0.0
    for scene in scenes:
        s_start = max(0.0, float(scene.get("_raw_start") or 0.0))
        s_end = float(scene.get("_raw_end") or (s_start + MIN_CLIP_SEC))
        if s_start < prev_end + MIN_GAP:
            s_start = prev_end + MIN_GAP
        s_end = max(s_end, s_start + MIN_CLIP_SEC)
        scene["start_sec"] = round(s_start, 3)
        scene["end_sec"] = round(s_end, 3)
        prev_end = s_end
        total_end = max(total_end, s_end)

    # Edge-TTS sentence boundaries exclude the pauses between sentences.
    # Absorb each pause into the preceding scene and stretch the last scene
    # to the full narration length so the audio is never truncated.
    narr_dur = float(getattr(narration, "duration", 0) or 0.0)
    for i in range(len(scenes) - 1):
        nxt_start = scenes[i + 1]["start_sec"]
        scenes[i]["end_sec"] = max(scenes[i]["end_sec"], nxt_start - 0.05)
    if scenes and narr_dur > 0:
        scenes[-1]["end_sec"] = max(scenes[-1]["end_sec"], narr_dur)

    for scene in scenes:
        scene["start_sec"] = round(max(0.0, float(scene["start_sec"])), 3)
        scene["end_sec"] = round(max(scene["start_sec"] + MIN_CLIP_SEC, float(scene["end_sec"])), 3)
        scene["duration_sec"] = round(scene["end_sec"] - scene["start_sec"], 3)
        scene["duration_sec_needed"] = scene["duration_sec"]
        scene["timeline_start_sec"] = scene["start_sec"]
        scene["timeline_end_sec"] = scene["end_sec"]
        total_end = max(total_end, scene["end_sec"])

    narration_total = round(total_end + TAIL_SEC, 3) if scenes else round(narr_dur + TAIL_SEC, 3)
    return scenes, narration_total


def estimate_timeline(scenes: list[dict]) -> tuple[list[dict], float]:
    """Fallback when there is no TTS: classic word-count split."""
    from app.timing import allocate_scene_durations

    out = allocate_scene_durations(scenes)
    cumulative = 0.0
    for s in out:
        d = float(s.get("duration_sec") or MIN_CLIP_SEC)
        s["start_sec"] = round(cumulative, 3)
        s["end_sec"] = round(cumulative + d, 3)
        s["timeline_start_sec"] = s["start_sec"]
        s["timeline_end_sec"] = s["end_sec"]
        s["duration_sec_needed"] = d
        s["aligned"] = False
        s["tts_failed"] = True
        s["word_timings"] = []
        cumulative += d
    return out, round(cumulative, 3)


def estimate_timeline_splitting(
    scenes: list[dict], voice_duration: float
) -> tuple[list[dict], float]:
    """
    Split a known voiceover total duration across scenes by word share
    (used when the user supplies a voiceover file without timestamps).
    """
    from app.timing import MIN_CLIP_SEC

    spoken = [i for i, s in enumerate(scenes) if _scene_narration(s).strip()]
    if not spoken:
        return estimate_timeline(scenes)

    total_words = sum(len(tokens_of(_scene_narration(s))) for i, s in enumerate(scenes) if i in spoken)
    cumulative = 0.0
    for i, s in enumerate(scenes):
        if i in spoken:
            share = (len(tokens_of(_scene_narration(s))) or 1) / max(1, total_words)
        else:
            share = 0.0
        d = max(MIN_CLIP_SEC, round(voice_duration * share, 3))
        s["duration_sec"] = d
        s["duration_sec_needed"] = d
        s["start_sec"] = round(cumulative, 3)
        s["end_sec"] = round(cumulative + d, 3)
        s["timeline_start_sec"] = s["start_sec"]
        s["timeline_end_sec"] = s["end_sec"]
        s["aligned"] = False
        s["tts_failed"] = True
        s["word_timings"] = []
        cumulative += d
    return scenes, round(cumulative, 3)


@dataclass
class SceneSpan:
    start: float
    end: float


def voice_active_spans(scenes: list[dict], pad: float = 0.05) -> list[SceneSpan]:
    """Time ranges where narration is actually spoken (for music ducking)."""
    spans: list[SceneSpan] = []
    for s in scenes:
        words = s.get("word_timings") or []
        if words:
            spans.append(SceneSpan(max(0.0, words[0]["start"] - pad), words[-1]["end"] + pad))
        else:
            spans.append(SceneSpan(float(s.get("start_sec", 0)), float(s.get("end_sec", 0))))
    return spans