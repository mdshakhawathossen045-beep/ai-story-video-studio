"""Scene-aware image prompting with strict story-world continuity."""

from __future__ import annotations

import re
from typing import Any


def _scene_text(scene: dict[str, Any]) -> str:
    return str(scene.get("narration") or scene.get("text") or "").strip()


def build_scene_image_prompt(scene: dict[str, Any], scenes: list[dict[str, Any]]) -> str:
    """Build an image prompt that preserves the story setting across all scenes."""
    story = " ".join(_scene_text(item) for item in scenes).lower()
    current = _scene_text(scene)
    current_lower = current.lower()
    all_visual = " ".join(
        str(scene.get(key) or "").strip()
        for key in ("visual", "location", "objects", "actions")
    )
    subject = all_visual or current

    underwater_city = bool(
        re.search(r"\b(underwater|undersea|beneath the ocean|deep beneath the ocean)\b", story)
        and re.search(r"\b(city|palace|towers|civilization|atlantis)\b", story)
    ) or bool(re.search(r"\batlantis\b", story))

    if underwater_city:
        setting = (
            "CONTINUITY LOCK: this entire story takes place in ONE ancient lost city "
            "deep beneath the ocean. Every scene must visibly remain underwater, with "
            "deep blue/teal water, suspended particles, bubbles, distant marine life, "
            "and the SAME ancient golden city architecture: ornate classical stone "
            "palaces, carved arches, domes, bridges and ancient towers. This is NOT a "
            "modern surface city."
        )
        if re.search(r"\b(light|lights|dark|darkness|went out|extinguished|blackout)\b", current_lower):
            visual = (
                "Show the same ancient underwater golden city as the lights suddenly "
                "go out: its palace windows and golden lamps are extinguished, leaving "
                "deep blue darkness, a few fading golden glimmers, underwater particles "
                "and the ancient domes and towers still clearly recognizable."
            )
        elif re.search(r"\b(watch|watching|shadow|darkness|ancient|creature|presence)\b", current_lower):
            visual = (
                "Show a mysterious shadowy presence watching from a deep underwater "
                "cavern beyond the same ancient golden city; keep ancient palace towers "
                "visible in the distance, tense mysterious atmosphere, no modern skyline."
            )
        else:
            visual = (
                "Show the same breathtaking lost underwater golden city coming alive: "
                "glowing golden palace windows, ancient domes and ornate towers, "
                "bridges, shafts of sunlight filtering through blue ocean water, "
                "bubbles and tiny fish. Wide cinematic establishing shot."
            )
        subject = visual + " Scene detail: " + subject
        exclusions = (
            "ABSOLUTELY EXCLUDE: modern city, skyscrapers, contemporary glass towers, "
            "roads, cars, streetlights, street signs, modern buildings, surface skyline, "
            "Japanese/Chinese signs, text, captions, logos, watermarks, idols or worship statues."
        )
    else:
        setting = (
            "Maintain the same time period, location, characters, costume design, "
            "architecture and color palette established by the complete story. "
            "Do not modernize a historical or fantasy setting."
        )
        exclusions = (
            "No unrelated modern skyline, no text, captions, logos, watermarks, "
            "or worship idols/statues."
        )
        visual = f"Depict this exact story moment: {subject}."

    story_context = " ".join(_scene_text(item) for item in scenes)
    if len(story_context) > 520:
        story_context = story_context[:517].rsplit(" ", 1)[0] + "..."
    prompt = (
        "Create one premium cinematic photorealistic film frame, not a collage. "
        f"{setting} "
        f"Exact current moment: {visual} "
        f"Full story context: {story_context}. "
        "Use rich atmospheric depth, carefully composed foreground/midground/background, "
        "realistic material detail, dramatic but natural film lighting, volumetric light, "
        "subtle particles, strong visual storytelling, crisp subject focus, cinematic "
        "color grading. The image must clearly illustrate this exact scene and match "
        f"the same story world. {exclusions}"
    )
    return re.sub(r"\s+", " ", prompt).strip()[:2048]
