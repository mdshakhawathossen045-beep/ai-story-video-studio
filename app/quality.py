"""Compatibility ranking helper used by the Mixkit provider.

The scene-level pipeline performs its final ranking in app.ranking. This
module provides the lightweight query-level ranking expected by MixkitClient.
"""

from __future__ import annotations

from typing import Any

from app.ranking import score_clip


def rank_candidates(
    candidates: list[dict[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    """Score Mixkit candidates against a simple search query."""
    scene = {
        "search_query": query,
        "semantic_queries": [query],
        "visual": query,
    }
    ranked: list[dict[str, Any]] = []
    for candidate in candidates:
        row = dict(candidate)
        factors = score_clip(row, scene)
        row["scores"] = factors
        row["quality_score"] = factors["total"]
        ranked.append(row)
    ranked.sort(key=lambda item: item.get("quality_score", 0), reverse=True)
    return ranked
