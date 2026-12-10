"""Automatic scene emotion and narration pacing profiles.

This module is deterministic and works without paid APIs. It infers a
conservative delivery profile from each scene's narration and metadata.
The pipeline can use the returned Edge-TTS prosody values per scene.
"""

from __future__ import annotations

import re
from typing import Any

_RULES = (
    ("wonder", ("suddenly", "amazing", "wonder", "astonish", "unbelievable",
                "mysterious light", "discovered", "revealed", "incredible",
                "বিস্ময়", "অবিশ্বাস্য", "আবিষ্কার")),
    ("fear", ("fear", "terrified", "danger", "threat", "darkness", "haunted",
              "panic", "আতঙ্ক", "ভয়", "বিপদ")),
    ("sad", ("sad", "grief", "loss", "lonely", "heartbroken", "disappointed",
             "failed", "হতাশ", "দুঃখ", "হারিয়ে")),
    ("happy", ("happy", "joy", "celebrate", "success", "smile", "wonderful",
               "আনন্দ", "খুশি", "সফলতা")),
    ("urgent", ("run", "quickly", "hurry", "chase", "escape", "explosion",
                "battle", "storm", "দ্রুত", "তাড়া")),
    ("calm", ("peaceful", "quiet", "gently", "still", "calm", "sleep",
              "নীরব", "শান্ত")),
    ("mystery", ("mystery", "secret", "ancient", "forgotten", "beneath",
                 "unknown", "lost kingdom", "রহস্য", "প্রাচীন", "গোপন")),
)

_PROFILES = {
    "wonder":  {"emotion": "wonder", "delivery": "warm_surprised", "rate": "+0%", "pitch": "+2Hz"},
    "fear":    {"emotion": "fear", "delivery": "quiet_tense", "rate": "-10%", "pitch": "-2Hz"},
    "sad":     {"emotion": "sad", "delivery": "soft_heavy", "rate": "-12%", "pitch": "-2Hz"},
    "happy":   {"emotion": "happy", "delivery": "bright_warm", "rate": "+2%", "pitch": "+2Hz"},
    "urgent":  {"emotion": "urgent", "delivery": "energetic", "rate": "+8%", "pitch": "+1Hz"},
    "calm":    {"emotion": "calm", "delivery": "calm_gentle", "rate": "-8%", "pitch": "-1Hz"},
    "mystery": {"emotion": "mystery", "delivery": "low_mysterious", "rate": "-10%", "pitch": "-1Hz"},
    "neutral": {"emotion": "neutral", "delivery": "natural_narration", "rate": "-3%", "pitch": "+0Hz"},
}


def infer_voice_profile(scene: dict[str, Any] | str) -> dict[str, str]:
    """Infer a restrained voice profile from scene narration and AI metadata."""
    if isinstance(scene, str):
        text = scene
        declared = ""
    else:
        text = " ".join(str(scene.get(k) or "") for k in
                        ("narration", "text", "emotion", "music_mood", "actions"))
        declared = str(scene.get("emotion") or "").lower()

    haystack = re.sub(r"[^\w\s'-]", " ", text.lower())
    # Trust a clear emotion supplied by the AI scene planner.
    for label in ("wonder", "fear", "sad", "happy", "urgent", "calm", "mystery"):
        if label in declared:
            return dict(_PROFILES[label])

    for label, words in _RULES:
        if any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", haystack)
               for word in words):
            return dict(_PROFILES[label])
    return dict(_PROFILES["neutral"])


def apply_voice_profiles(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copied scenes with automatically inferred voice controls."""
    result = []
    for scene in scenes:
        row = dict(scene)
        row["voice_profile"] = infer_voice_profile(row)
        result.append(row)
    return result
