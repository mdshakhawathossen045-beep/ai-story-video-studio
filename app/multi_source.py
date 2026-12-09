"""
Ultimate multi-source stock search with semantic queries + ranking.

Auto chain:
  Mixkit → Coverr → Pexels → Pixabay → Wikimedia → Internet Archive
  (+ Unsplash photos when video weak)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from app.coverr import CoverrClient
from app.mixkit import MixkitClient
from app.pacing import RateLimiter
from app.ranking import label_suggestions, rank_for_scene
from app.sources_extra import ArchiveOrgClient, UnsplashClient, WikimediaClient, manual_search_links


class MultiSourceClient:
    def __init__(
        self,
        pexels_key: str | None = None,
        pixabay_key: str | None = None,
        unsplash_key: str | None = None,
        pexels_keys: list[str] | None = None,
        pixabay_keys: list[str] | None = None,
        unsplash_keys: list[str] | None = None,
        enable_coverr: bool = True,
        enable_pexels: bool = True,
        enable_wikimedia: bool = True,
        enable_archive: bool = True,
        min_interval_sec: float = 0.7,
    ):
        self.limiter = RateLimiter(min_interval_sec=min_interval_sec, jitter_sec=0.25)
        # Keep provider failures visible in the render log instead of silently
        # turning network/auth/HTML changes into an unexplained empty result.
        self.last_errors: list[str] = []
        self.mixkit = MixkitClient(limiter=self.limiter)
        self.coverr = CoverrClient(limiter=self.limiter) if enable_coverr else None
        self.wikimedia = WikimediaClient(limiter=self.limiter) if enable_wikimedia else None
        self.archive = ArchiveOrgClient(limiter=self.limiter) if enable_archive else None

        # Pexels key pool (auto-switch to the next key on auth/limit failures).
        self.pexels_pool: list[Any] = []
        px = [(pexels_key or os.getenv("PEXELS_API_KEY") or "").strip()] + list(pexels_keys or [])
        if enable_pexels:
            for k in [k for k in px if k]:
                try:
                    from app.pexels import PexelsClient

                    self.pexels_pool.append(PexelsClient(api_key=k, limiter=self.limiter))
                except Exception:
                    continue
        self.pexels = self.pexels_pool[0] if self.pexels_pool else None

        # Pixabay key pool.
        self.pixabay_pool: list[Any] = []
        pk = [(pixabay_key or os.getenv("PIXABAY_API_KEY") or "").strip()] + list(pixabay_keys or [])
        for k in [k for k in pk if k]:
            try:
                from app.pixabay import PixabayClient

                self.pixabay_pool.append(PixabayClient(k))
            except Exception:
                continue
        self.pixabay = self.pixabay_pool[0] if self.pixabay_pool else None

        uk = (unsplash_key or os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()
        if not uk and unsplash_keys:
            uk = unsplash_keys[0]
        self.unsplash = UnsplashClient(access_key=uk or None, limiter=self.limiter)

    def _gather_raw(
        self,
        query: str,
        count: int,
        used_ids: set[str],
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        pool: list[dict[str, Any]] = []
        self.last_errors = []
        need = max(count * 3, 8)

        def add(items: list[dict[str, Any]] | None) -> None:
            if not items:
                return
            for it in items:
                if isinstance(it, dict):
                    pool.append(it)

        try:
            add(self.mixkit.find_candidates(query, count=need, used_ids=used_ids, lang=lang))
        except Exception as exc:
            self.last_errors.append(f"Mixkit: {type(exc).__name__}: {exc}")
        if len(pool) < need and self.coverr:
            try:
                add(self.coverr.find_candidates(query, count=need - len(pool), used_ids=used_ids, lang=lang))
            except Exception as exc:
                self.last_errors.append(f"Coverr: {type(exc).__name__}: {exc}")
        if len(pool) < need and self.pexels_pool:
            for px in self.pexels_pool:
                try:
                    add(px.find_candidates(query, count=need - len(pool), used_ids=used_ids, lang=lang))
                    break
                except Exception as exc:
                    self.last_errors.append(f"Pexels: {type(exc).__name__}: {exc}")
                    continue
        if len(pool) < need and self.pixabay_pool:
            for pb in self.pixabay_pool:
                try:
                    one = pb.find_clip(query, used_ids=used_ids, lang=lang)
                except Exception as exc:
                    self.last_errors.append(f"Pixabay: {type(exc).__name__}: {exc}")
                    continue
                if not one:
                    continue
                one.setdefault("source", "pixabay")
                one.setdefault("title", query)
                one.setdefault("media_type", "video")
                pool.append(one)
                used_ids.add(str(one["id"]))
                break
        if len(pool) < need and self.wikimedia:
            try:
                add(self.wikimedia.find_candidates(query, count=min(3, need - len(pool)), used_ids=used_ids, media="video"))
            except Exception as exc:
                self.last_errors.append(f"Wikimedia video: {type(exc).__name__}: {exc}")
        if len(pool) < max(2, count) and self.archive:
            try:
                add(self.archive.find_candidates(query, count=2, used_ids=used_ids))
            except Exception as exc:
                self.last_errors.append(f"Internet Archive: {type(exc).__name__}: {exc}")
        # Photo B-roll if still weak
        if len(pool) < count:
            try:
                add(self.unsplash.find_candidates(query, count=count, used_ids=used_ids))
            except Exception as exc:
                self.last_errors.append(f"Unsplash (photo only): {type(exc).__name__}: {exc}")
            if self.wikimedia:
                try:
                    add(self.wikimedia.find_candidates(query, count=count, used_ids=used_ids, media="image"))
                except Exception as exc:
                    self.last_errors.append(f"Wikimedia image: {type(exc).__name__}: {exc}")
        return pool

    def diagnostics(self) -> str:
        """Human-readable provider diagnostics for the current search."""
        return "; ".join(self.last_errors) if self.last_errors else "No provider exception; providers returned zero usable candidates."

    def find_candidates_for_scene(
        self,
        scene: dict[str, Any],
        count: int = 6,
        used_ids: set[str] | None = None,
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        used_ids = used_ids if used_ids is not None else set()
        queries = list(scene.get("semantic_queries") or [])
        primary = scene.get("search_query") or "cinematic landscape"
        if primary not in queries:
            queries = [primary] + queries
        # style boost
        cam = str(scene.get("camera_notes") or "")
        if cam and cam.lower() not in primary.lower():
            queries.append(f"{primary} {cam.split()[0]}")

        pool: list[dict[str, Any]] = []
        local_used = set(used_ids)
        for q in queries[:5]:
            raw = self._gather_raw(q, count=count, used_ids=local_used, lang=lang)
            pool.extend(raw)
            if len(pool) >= count * 3:
                break

        ranked = rank_for_scene(pool, scene, used_ids=used_ids)
        labeled = label_suggestions(ranked)
        # attach manual links for weak scenes
        for c in labeled:
            c["manual_links"] = manual_search_links(str(scene.get("search_query") or primary))
        return labeled[:count]

    def find_candidates(self, query: str, count: int = 3, used_ids: set[str] | None = None, lang: str = "en"):
        scene = {"search_query": query, "semantic_queries": [query], "visual": query}
        return self.find_candidates_for_scene(scene, count=count, used_ids=used_ids, lang=lang)

    def find_clip(self, query: str, used_ids: set[str] | None = None, lang: str = "en"):
        c = self.find_candidates(query, count=1, used_ids=used_ids, lang=lang)
        return c[0] if c else None

    def fetch_fallback_image(self, query: str, used_ids: set[str] | None = None) -> dict[str, Any] | None:
        """Last-resort still image when a scene's video searches found nothing.

        The scene stays on-screen (Ken Burns in the renderer) instead of being
        left missing, so the voice never runs over an empty/looped tail."""
        used_ids = used_ids if used_ids is not None else set()
        exts = (".jpg", ".jpeg", ".png", ".webp")
        tries: list[Any] = []
        if self.unsplash and self.unsplash.key:
            tries.append(lambda: self.unsplash.find_candidates(query, count=3, used_ids=used_ids))
        if self.wikimedia:
            tries.append(lambda: self.wikimedia.find_candidates(
                query, count=3, used_ids=used_ids, media="image"))
        for fetch in tries:
            try:
                for c in fetch():
                    if c.get("url") and str(c["url"]).lower().split("?")[0].endswith(exts):
                        return c
            except Exception:
                continue
        return None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        self.mixkit.download(url, dest_path, retries=retries)

    def download_thumb(self, candidate: dict[str, Any], dest_path: str) -> bool:
        source = (candidate.get("source") or "").lower()
        if source == "mixkit" and str(candidate.get("id", "")).isdigit():
            return self.mixkit.download_thumb(str(candidate["id"]), dest_path)
        thumb = candidate.get("thumb_url")
        if thumb:
            try:
                self.mixkit.download(str(thumb), dest_path, retries=2)
                return Path(dest_path).exists()
            except Exception:
                return False
        return False
