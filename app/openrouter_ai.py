"""
AI Director — Story Understanding + Scene Director.

Uses the configured AI provider(s) from app/ai_providers (OpenRouter, OpenAI,
Anthropic, Gemini, Groq, DeepSeek, Mistral, Together — whichever have keys).
The user can pick ONE provider, or several, or ALL: on auth / credit /
rate-limit errors the app automatically switches to the next key / provider.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-4o-mini"


def openrouter_configured() -> bool:
    from app.ai_providers import active_providers

    return bool(active_providers())


def get_model() -> str:
    return (os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL).strip()


def _key_failover_keys() -> list[str]:
    from app.keychain import keys

    return keys("openrouter")


def chat_json(system: str, user: str, temperature: float = 0.35, timeout: int = 120) -> dict[str, Any]:
    """Dispatch to the chosen AI provider(s), rotating keys/providers on failure."""
    from app import ai_providers as ap
    from app.keychain import keys

    acts = ap.active_providers()
    if not acts:
        raise ValueError(
            "No AI provider configured. Add an API key in Settings → API Keys "
            "(OpenAI, Anthropic, Gemini, Groq, DeepSeek, Mistral, Together, "
            "OpenRouter) or set one in .env."
        )
    errors: list[str] = []
    for pid, model in acts:
        for key in keys(pid):
            try:
                return ap.chat_json(pid, key, model, system, user, temperature, timeout)
            except ap.RotateError as e:
                errors.append(str(e))
                time.sleep(1.2)
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
                time.sleep(0.5)
    if errors:
        raise RuntimeError("All AI providers failed:\n  " + "\n  ".join(errors[-6:]))
    raise RuntimeError("No AI provider returned a response.")


def _extract_json(text: str) -> dict[str, Any]:
    from app.ai_providers import parse_json

    return parse_json(text)


def ai_story_to_video_plan(
    script_text: str,
    max_scenes: int | None = None,
    camera_style: str = "cinematic",
    language_hint: str = "auto",
) -> dict[str, Any]:
    """
    Full AI director: story understanding + natural scenes + semantic queries +
    consistency memory + audio/SFX + youtube package + AI video prompts.
    """
    script_text = (script_text or "").strip()
    if not script_text:
        raise ValueError("Empty script")

    limit = (
        f"Create at most {max_scenes} scenes."
        if max_scenes
        else "Create natural scenes (typically 5–12) based on narrative beats, not fixed time."
    )

    system = (
        "You are the AI director of an ultimate Story-to-Video Studio. "
        "You deeply understand narrative, emotion, continuity, and stock footage production. "
        "Respond with ONE valid JSON object only — no markdown."
    )

    user = f"""Analyze this story and produce a full production plan.

Camera style preference: {camera_style}
Language hint: {language_hint}
{limit}

Requirements:
1) Story understanding: topic, genre, emotions, locations, characters, actions, objects, time_of_day, weather, era, historical_period, factual_status (documented|legend|fiction|mixed|unknown), and narrative_summary.
2) Treat the selected style as the video's storytelling genre/presentation mode, not as a fixed subject. Support documentary, facts, history, mystery, sleeping-story, and general cinematic stories.
3) Infer the visual era from the script. Preserve historical settings when historical; preserve present-day settings when modern; use futuristic settings only when the script calls for them. Never force Atlantis, ancient cities, cooking, or any other fixed subject into unrelated scripts.
4) Natural scene detection by story beats (NOT fixed seconds). Give each scene a distinct concrete visual event or piece of evidence; avoid repeating generic scenery.
5) For each scene provide:
   - narration (keep original language)
   - visual (specific English description of the exact event/action/evidence, not a generic background)
   - era
   - historical_period
   - factual_status
   - emotion
   - location
   - characters (list of names)
   - objects (list)
   - time_of_day (morning/afternoon/evening/night/unknown)
   - weather (clear/rain/fog/storm/snow/unknown)
   - actions
   - semantic_queries: 4–6 English visual search phrases (meaning-based, specific to the scene and correct era),
   - search_query: best single English query
   - camera_notes
   - sfx: list of sound effect keywords (footsteps, rain, door, etc.)
   - music_mood: happy|sad|romantic|suspense|horror|epic|calm|neutral
   - on_screen_text
   - ai_video_prompt: prompt if stock fails (for Runway/Kling/Veo style)
   - photo_query: English photo search if video scarce
   - estimated_seconds: 3–12 number
4) Global consistency:
   - characters: name, age_range, hair, clothes, ethnicity_if_stated, body_type
   - key_objects: name + visual attributes (e.g. red sedan car)
   - primary_location
   - weather_arc
   - time_arc
5) youtube package: titles, thumbnail_texts, description, tags, hook
6) style_notes for {camera_style}

Script:
\"\"\"
{script_text[:10000]}
\"\"\"

JSON schema:
{{
  "story": {{
    "topic": "string",
    "genre": "string",
    "era": "historical|modern|futuristic|fantasy|unspecified",
    "factual_status": "documented|legend|fiction|mixed|unknown",
    "emotions": ["string"],
    "locations": ["string"],
    "characters": [{{"name":"","age_range":"","hair":"","clothes":"","ethnicity":"","body_type":""}}],
    "actions": ["string"],
    "objects": [{{"name":"","attributes":"string"}}],
    "time_of_day": "string",
    "weather": "string",
    "historical_period": "string",
    "narrative_summary": "string"
  }},
  "consistency": {{
    "characters": [],
    "key_objects": [],
    "primary_location": "",
    "weather_arc": "",
    "time_arc": ""
  }},
  "scenes": [
    {{
      "index": 1,
      "narration": "",
      "visual": "",
      "era": "historical|modern|futuristic|fantasy|unspecified",
      "historical_period": "",
      "factual_status": "documented|legend|fiction|mixed|unknown",
      "emotion": "",
      "location": "",
      "characters": [],
      "objects": [],
      "time_of_day": "",
      "weather": "",
      "actions": [],
      "semantic_queries": [],
      "search_query": "",
      "camera_notes": "",
      "sfx": [],
      "music_mood": "",
      "on_screen_text": "",
      "ai_video_prompt": "",
      "photo_query": "",
      "estimated_seconds": 5
    }}
  ],
  "youtube": {{
    "titles": [],
    "thumbnail_texts": [],
    "description": "",
    "tags": [],
    "hook": ""
  }},
  "style_notes": "",
  "summary": ""
}}
"""
    raw = chat_json(system, user, temperature=0.3)
    return _normalize_plan(raw, max_scenes=max_scenes, camera_style=camera_style)


def _normalize_plan(raw: dict[str, Any], max_scenes: int | None, camera_style: str) -> dict[str, Any]:
    scenes_in = raw.get("scenes") or []
    scenes: list[dict[str, Any]] = []
    for i, s in enumerate(scenes_in, start=1):
        if not isinstance(s, dict):
            continue
        narr = str(s.get("narration") or s.get("text") or "").strip()
        visual = str(s.get("visual") or "").strip()
        query = str(s.get("search_query") or visual or "cinematic landscape").strip()
        sem = s.get("semantic_queries") or []
        if isinstance(sem, str):
            sem = [sem]
        sem = [str(x).strip() for x in sem if str(x).strip()]
        if query and query not in sem:
            sem = [query] + sem
        est = s.get("estimated_seconds") or 5
        try:
            est = float(est)
        except Exception:
            est = 5.0
        est = max(2.0, min(20.0, est))
        text = f"{visual}\n{narr}".strip() if visual else narr
        if not text:
            continue
        scenes.append(
            {
                "index": i,
                "text": text,
                "narration": narr or text,
                "visual": visual,
                "search_query": query,
                "semantic_queries": sem[:8],
                "emotion": str(s.get("emotion") or "").strip(),
                "location": str(s.get("location") or "").strip(),
                "historical_period": str(
                    s.get("historical_period") or (raw.get("story") or {}).get("historical_period") or ""
                ).strip(),
                "era": str(s.get("era") or (raw.get("story") or {}).get("era") or "").strip(),
                "factual_status": str(
                    s.get("factual_status") or (raw.get("story") or {}).get("factual_status") or "unknown"
                ).strip(),
                "characters": list(s.get("characters") or []),
                "objects": list(s.get("objects") or []),
                "time_of_day": str(s.get("time_of_day") or "unknown").strip(),
                "weather": str(s.get("weather") or "unknown").strip(),
                "actions": list(s.get("actions") or []),
                "camera_notes": str(s.get("camera_notes") or camera_style).strip(),
                "sfx": list(s.get("sfx") or []),
                "music_mood": str(s.get("music_mood") or "neutral").strip(),
                "on_screen_text": str(s.get("on_screen_text") or "").strip(),
                "ai_video_prompt": str(s.get("ai_video_prompt") or "").strip(),
                "photo_query": str(s.get("photo_query") or query).strip(),
                "duration_sec": est,
                "estimated_seconds": est,
                "ai": True,
            }
        )
        if max_scenes and len(scenes) >= max_scenes:
            break

    if not scenes:
        raise RuntimeError("AI returned no usable scenes")

    story = raw.get("story") if isinstance(raw.get("story"), dict) else {}
    consistency = raw.get("consistency") if isinstance(raw.get("consistency"), dict) else {}
    yt = raw.get("youtube") if isinstance(raw.get("youtube"), dict) else {}

    return {
        "story": story,
        "consistency": consistency,
        "scenes": scenes,
        "youtube": {
            "titles": list(yt.get("titles") or [])[:8],
            "thumbnail_texts": list(yt.get("thumbnail_texts") or [])[:5],
            "description": str(yt.get("description") or "").strip(),
            "tags": list(yt.get("tags") or [])[:20],
            "hook": str(yt.get("hook") or "").strip(),
        },
        "style_notes": str(raw.get("style_notes") or camera_style),
        "summary": str(raw.get("summary") or story.get("narrative_summary") or ""),
        "camera_style": camera_style,
        "model": describe_model(),
    }


def describe_model() -> str:
    from app.ai_providers import describe

    return describe()


def format_youtube_package(package: dict[str, Any], summary: str = "") -> str:
    yt = package.get("youtube") or package
    lines = ["YOUTUBE PACKAGE (AI)", "=" * 40]
    if summary:
        lines += ["", "Summary:", summary, ""]
    if yt.get("hook"):
        lines += ["Hook:", yt["hook"], ""]
    if yt.get("titles"):
        lines.append("Titles:")
        for i, t in enumerate(yt["titles"], 1):
            lines.append(f"  {i}. {t}")
        lines.append("")
    if yt.get("thumbnail_texts"):
        lines.append("Thumbnail text:")
        for t in yt["thumbnail_texts"]:
            lines.append(f"  • {t}")
        lines.append("")
    if yt.get("description"):
        lines += ["Description:", yt["description"], ""]
    if yt.get("tags"):
        lines += ["Tags:", ", ".join(str(t) for t in yt["tags"]), ""]
    return "\n".join(lines)


def scenes_to_script_text(scenes: list[dict[str, Any]]) -> str:
    blocks = []
    for s in scenes:
        idx = s.get("index", len(blocks) + 1)
        visual = s.get("visual") or s.get("search_query") or ""
        narr = s.get("narration") or ""
        q = s.get("search_query") or ""
        header = f"Scene {idx}: {visual}".strip()
        body = f"query: {q}\n{narr}".strip() if q else narr
        blocks.append(f"{header}\n{body}".strip())
    return "\n\n".join(blocks)


# Back-compat alias
def ai_plan_video(script_text: str, max_scenes: int | None = None, language_hint: str = "auto") -> dict[str, Any]:
    plan = ai_story_to_video_plan(script_text, max_scenes=max_scenes, language_hint=language_hint)
    # shape expected by older pipeline code
    return {
        "summary": plan.get("summary"),
        "scenes": plan["scenes"],
        "youtube": plan.get("youtube"),
        "model": plan.get("model"),
        "story": plan.get("story"),
        "consistency": plan.get("consistency"),
        "style_notes": plan.get("style_notes"),
        "camera_style": plan.get("camera_style"),
    }
