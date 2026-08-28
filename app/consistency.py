"""Character / object / location / weather / time continuity memory."""

from __future__ import annotations

import re
from typing import Any


def apply_consistency_to_queries(scenes: list[dict[str, Any]], consistency: dict[str, Any] | None) -> list[dict[str, Any]]:
    """
    Enrich each scene's search_query / semantic_queries with continuity constraints
    (location, weather, time, character/object attributes).
    """
    consistency = consistency or {}
    primary_loc = str(consistency.get("primary_location") or "").strip()
    chars = consistency.get("characters") or []
    objects = consistency.get("key_objects") or []

    char_bits = []
    for c in chars:
        if isinstance(c, dict):
            parts = [c.get("name"), c.get("clothes"), c.get("hair"), c.get("age_range")]
            char_bits.append(" ".join(str(p) for p in parts if p))
        else:
            char_bits.append(str(c))

    obj_bits = []
    for o in objects:
        if isinstance(o, dict):
            obj_bits.append(f"{o.get('name', '')} {o.get('attributes', '')}".strip())
        else:
            obj_bits.append(str(o))

    last_weather = None
    last_tod = None
    last_location = primary_loc or None

    out = []
    for s in scenes:
        row = dict(s)
        weather = str(row.get("weather") or "unknown").lower()
        tod = str(row.get("time_of_day") or "unknown").lower()
        loc = str(row.get("location") or "").strip() or last_location

        if weather in ("", "unknown") and last_weather:
            weather = last_weather
            row["weather"] = weather
        if tod in ("", "unknown") and last_tod:
            tod = last_tod
            row["time_of_day"] = tod
        if not row.get("location") and loc:
            row["location"] = loc

        boosts = []
        if weather not in ("", "unknown"):
            boosts.append(weather)
        if tod not in ("", "unknown"):
            boosts.append(tod)
        if loc:
            # use short location tokens only
            boosts.extend(_short_tokens(loc, 3))

        # character continuity if scene mentions characters
        scene_chars = " ".join(str(x) for x in (row.get("characters") or [])).lower()
        for cb in char_bits:
            name = cb.split()[0].lower() if cb else ""
            if name and name in scene_chars:
                boosts.extend(_short_tokens(cb, 4))

        scene_objs = " ".join(str(x) for x in (row.get("objects") or [])).lower()
        for ob in obj_bits:
            oname = ob.split()[0].lower() if ob else ""
            if oname and oname in scene_objs:
                boosts.extend(_short_tokens(ob, 4))

        boosts = [b for b in boosts if b]
        base_q = str(row.get("search_query") or "")
        if boosts:
            # append unique boost words not already in query
            extra = [b for b in boosts if b.lower() not in base_q.lower()]
            if extra:
                row["search_query"] = (base_q + " " + " ".join(extra[:4])).strip()

        sem = list(row.get("semantic_queries") or [])
        for b in boosts[:3]:
            variant = f"{base_q} {b}".strip()
            if variant not in sem:
                sem.append(variant)
        row["semantic_queries"] = sem[:8]

        if weather not in ("", "unknown"):
            last_weather = weather
        if tod not in ("", "unknown"):
            last_tod = tod
        if loc:
            last_location = loc

        out.append(row)
    return out


def _short_tokens(text: str, n: int) -> list[str]:
    words = re.findall(r"[A-Za-z0-9]+", text or "")
    stop = {"the", "a", "an", "in", "on", "at", "of", "and", "or", "to"}
    words = [w for w in words if w.lower() not in stop and len(w) > 2]
    return words[:n]


def filter_duplicate_clips(
    scenes: list[dict[str, Any]],
    global_used: set[str] | None = None,
) -> set[str]:
    """Return used clip ids across scenes for variety."""
    used = set(global_used or set())
    for s in scenes:
        for c in s.get("candidates") or []:
            if c.get("id") is not None:
                used.add(str(c["id"]))
        sel = s.get("selected_index")
        cands = s.get("candidates") or []
        if sel is not None and cands and 0 <= int(sel) < len(cands):
            used.add(str(cands[int(sel)]["id"]))
    return used
