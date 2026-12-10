"""Story-aware image prompts for consistent cinematic AI scene artwork."""
from __future__ import annotations

import re
from typing import Any


def _scene_text(scene: dict[str, Any]) -> str:
    return " ".join(
        str(scene.get(key) or "").strip()
        for key in ("narration", "text")
        if scene.get(key)
    )


def build_scene_image_prompt(
    scene: dict[str, Any],
    all_scenes: list[dict[str, Any]] | None = None,
) -> str:
    """Build a concrete prompt while locking the visual world across scenes."""
    narration = _scene_text(scene)
    story = " ".join(_scene_text(item) for item in (all_scenes or [scene])).lower()
    current = narration.lower()

    underwater_story = bool(
        re.search(r"\b(atlantis|underwater|undersea|submerged)\b|beneath the ocean|deep beneath the ocean", story)
        and re.search(r"\b(city|palace|civilization|kingdom|ruins)\b", story)
    )
    atlantis_story = "atlantis" in story

    visual_parts = [
        str(scene.get(key) or "").strip()
        for key in ("visual", "location", "objects", "actions")
        if scene.get(key)
    ]
    visual = ", ".join(visual_parts)

    if underwater_story:
        if any(word in current for word in ("watching", "watched", "watcher", "watch")):
            moment = (
                "A mysterious ancient presence is barely visible as a vast shadow "
                "between the submerged palace columns; suspenseful, distant silhouette, "
                "the golden city remains clearly visible behind it"
            )
        elif any(word in current for word in ("went out", "went dark", "darkness", "extinguished", "blackout")):
            moment = (
                "The ancient underwater city after its golden lights have gone out, "
                "dark palace windows, faint blue bioluminescent particles, eerie deep-ocean atmosphere"
            )
        elif any(word in current for word in ("alive", "light", "glow", "illuminat", "awaken", "shimmer")):
            moment = (
                "The ancient underwater city awakening as warm golden lights ignite "
                "inside its palace windows and along ornate towers"
            )
        elif any(word in current for word in ("fish", "creature", "swim", "marine")):
            moment = (
                "Schools of luminous fish swimming past ancient submerged golden columns "
                "and coral-covered stone archways"
            )
        else:
            moment = (
                "A breathtaking wide view of the ancient submerged lost city, "
                "ornate palace domes and monumental stone architecture"
            )

        era = "the legendary ancient lost civilization of Atlantis" if atlantis_story else "an ancient lost underwater civilization"
        return (
            "Create ONE ultra-detailed, photorealistic cinematic fantasy-history film frame. "
            f"SETTING: {era}, far below the ocean surface. "
            "ARCHITECTURE: ancient handcrafted golden stone palaces, classical columns, "
            "carved arches, domes, terraces, weathered masonry and coral growth; "
            "absolutely no modern architecture. "
            f"SHOT ACTION: {moment}. "
            "ENVIRONMENT: deep sapphire and teal water, visible floating particles and bubbles, "
            "subtle marine life, volumetric sun rays from far above, rich gold highlights, "
            "layered atmospheric depth, realistic underwater light scattering. "
            "CAMERA: cinematic wide establishing shot, strong foreground/midground/background "
            "separation, elegant composition, high detail, dramatic but believable lighting. "
            "STRICT EXCLUSIONS: no modern city, no skyscrapers, no glass office towers, "
            "no contemporary skyline, no roads, no cars, no streetlights, no neon signs, "
            "no readable text, no logos, no watermark, no collage, no split screen. "
            f"Scene context: {narration[:420]}"
        )[:2048]

    # For non-underwater stories, retain the scene plan but insist on a period-
    # accurate, story-specific frame rather than generic contemporary city art.
    subject = visual or narration
    historic = bool(re.search(
        r"\b(ancient|medieval|roman|greek|egypt|pharaoh|historical|century|kingdom)\b",
        story,
    ))
    era_rule = (
        "Period-accurate historical setting; no modern buildings, vehicles, signs or technology. "
        if historic else
        "Use only objects and architecture that belong naturally in the described story world. "
    )
    return (
        "Create ONE photorealistic, cinematic movie frame with a clear specific subject. "
        f"Exact visual subject: {subject[:500]}. "
        f"Scene narration: {narration[:420]}. "
        f"{era_rule}"
        "Use an intentional camera angle, layered depth, natural dramatic lighting, "
        "rich but believable color grading, realistic textures and a visually distinct moment. "
        "No text, captions, logos, watermark, collage or split screen."
    )[:2048]
