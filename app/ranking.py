"""AI clip ranking — multi-factor scores for stock candidates."""

from __future__ import annotations

import re
from typing import Any


def _tok(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2}


def _url_res(url: str) -> float:
    u = (url or "").lower()
    if "1080" in u or "hd" in u:
        return 95
    if "720" in u:
        return 80
    if "540" in u or "480" in u:
        return 55
    if "360" in u or "small" in u:
        return 35
    return 65


def score_clip(candidate: dict[str, Any], scene: dict[str, Any]) -> dict[str, float]:
    """
    Return factor scores 0–100 and total.
    Factors: relevance, emotion, lighting, camera, resolution, orientation,
    no_watermark, face, motion, color
    """
    query = " ".join(
        [
            str(scene.get("search_query") or ""),
            " ".join(scene.get("semantic_queries") or []),
            str(scene.get("visual") or ""),
            str(scene.get("emotion") or ""),
            str(scene.get("location") or ""),
            str(scene.get("weather") or ""),
            str(scene.get("time_of_day") or ""),
        ]
    )
    blob = f"{candidate.get('title') or ''} {candidate.get('tags') or ''}"
    qset, bset = _tok(query), _tok(blob)
    overlap = (100.0 * len(qset & bset) / max(1, len(qset))) if qset else 40.0

    # Atlantis must not silently fall back to beaches, ships, surface oceans,
    # or unrelated landscapes. Prefer no clip (then the still-image fallback)
    # over a visually incorrect scene.
    if scene.get("is_atlantis") or scene.get("is_underwater_city"):
        aquatic = {
            "underwater", "submerged", "undersea", "atlantis", "ocean", "sea",
            "fish", "marine", "reef", "coral", "bubbles", "scuba", "diver",
        }
        low_blob = blob.lower()
        if not any(term in low_blob for term in aquatic):
            overlap = 0.0
        if scene.get("is_atlantis"):
            architecture = {"city", "palace", "building", "buildings", "tower", "towers", "architecture"}
            if not any(term in low_blob for term in architecture):
                overlap = 0.0

    emotion = str(scene.get("emotion") or "").lower()
    emo_score = 70.0
    if emotion and any(w in blob.lower() for w in emotion.split()):
        emo_score = 92.0
    for w in ("dark", "sad", "cry", "lonely", "fog", "horror", "happy", "smile"):
        if w in emotion and w in blob.lower():
            emo_score = 95.0

    tod = str(scene.get("time_of_day") or "").lower()
    light = 60.0
    if tod in blob.lower() or any(x in blob.lower() for x in ("night", "sunset", "dawn", "morning")):
        if tod and tod in blob.lower():
            light = 90.0
        elif tod == "night" and "night" in blob.lower():
            light = 92.0
        else:
            light = 75.0

    cam_notes = str(scene.get("camera_notes") or "").lower()
    cam = 65.0
    for k in ("drone", "cinematic", "handheld", "close", "aerial", "tracking"):
        if k in cam_notes and k in blob.lower():
            cam = 88.0
            break

    resolution = _url_res(str(candidate.get("url") or ""))

    # orientation: prefer landscape unless scene says portrait/vertical
    orientation = 75.0
    want_portrait = "portrait" in cam_notes or "vertical" in cam_notes
    h = candidate.get("height") or 0
    w = candidate.get("width") or 0
    if h and w:
        is_portrait = h > w
        orientation = 90.0 if want_portrait == is_portrait else 45.0

    no_watermark = 85.0  # free stock sources assumed clean; penalize if tag says watermark
    if "watermark" in blob.lower():
        no_watermark = 10.0

    face = 70.0
    chars = scene.get("characters") or []
    if chars:
        face = 80.0 if any(x in blob.lower() for x in ("person", "man", "woman", "people", "face")) else 50.0

    motion = 70.0
    if any(x in blob.lower() for x in ("timelapse", "slow", "motion", "running", "walking", "drone")):
        motion = 88.0
    if any(a for a in (scene.get("actions") or []) if str(a).lower() in blob.lower()):
        motion = 90.0

    color = 70.0
    weather = str(scene.get("weather") or "").lower()
    if weather in ("rain", "fog", "storm", "snow") and weather in blob.lower():
        color = 90.0

    total = (
        0.28 * overlap
        + 0.12 * emo_score
        + 0.08 * light
        + 0.08 * cam
        + 0.14 * resolution
        + 0.06 * orientation
        + 0.08 * no_watermark
        + 0.06 * face
        + 0.06 * motion
        + 0.04 * color
    )
    return {
        "relevance": round(overlap, 1),
        "emotion": round(emo_score, 1),
        "lighting": round(light, 1),
        "camera": round(cam, 1),
        "resolution": round(resolution, 1),
        "orientation": round(orientation, 1),
        "no_watermark": round(no_watermark, 1),
        "face": round(face, 1),
        "motion": round(motion, 1),
        "color": round(color, 1),
        "total": round(total, 2),
    }


def rank_for_scene(
    candidates: list[dict[str, Any]],
    scene: dict[str, Any],
    used_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    used_ids = used_ids or set()
    scored = []
    for c in candidates:
        cid = str(c.get("id"))
        if cid in used_ids:
            continue
        row = dict(c)
        factors = score_clip(row, scene)      
    
        if factors["relevance"] < 35:
                continue
        row["scores"] = factors
        
        row["quality_score"] = factors["total"]
        scored.append(row)
    scored.sort(key=lambda x: x.get("quality_score", 0), reverse=True)
    return scored


def label_suggestions(ranked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach human labels: Top Match, Alternative N, Cinematic, Documentary."""
    labels = [
        "Top Match",
        "Alternative 1",
        "Alternative 2",
        "Alternative 3",
        "Cinematic Version",
        "Documentary Version",
    ]
    out = []
    for i, c in enumerate(ranked[:6]):
        row = dict(c)
        row["suggestion_label"] = labels[i] if i < len(labels) else f"Option {i + 1}"
        out.append(row)
    return out
