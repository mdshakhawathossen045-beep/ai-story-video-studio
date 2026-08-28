"""
Pexels Videos API — free key: https://www.pexels.com/api/

Set PEXELS_API_KEY in .env (optional fallback source).
"""

from __future__ import annotations

import os
from typing import Any

import requests

from app.pacing import RateLimiter


class PexelsClient:
    API = "https://api.pexels.com/videos/search"

    def __init__(
        self,
        api_key: str | None = None,
        timeout: int = 30,
        limiter: RateLimiter | None = None,
    ):
        self.api_key = (api_key or os.getenv("PEXELS_API_KEY") or "").strip()
        if not self.api_key:
            raise ValueError(
                "Missing PEXELS_API_KEY. Free key: https://www.pexels.com/api/"
            )
        self.timeout = timeout
        self.limiter = limiter or RateLimiter(min_interval_sec=0.6, jitter_sec=0.2)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": self.api_key,
                "User-Agent": "StoryVideoFinder/1.0",
            }
        )

    def find_candidates(
        self,
        query: str,
        count: int = 3,
        used_ids: set[str] | None = None,
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        used_ids = used_ids if used_ids is not None else set()

        def do() -> dict:
            r = self.session.get(
                self.API,
                params={"query": query, "per_page": max(count * 3, 9), "orientation": "landscape"},
                timeout=self.timeout,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = self.limiter.call(do, label="pexels search")
        except Exception:
            return []

        out: list[dict[str, Any]] = []
        for hit in data.get("videos") or []:
            vid = str(hit.get("id"))
            if vid in used_ids:
                continue
            files = hit.get("video_files") or []
            # Prefer HD mp4
            files_sorted = sorted(
                files,
                key=lambda f: (f.get("height") or 0, f.get("width") or 0),
                reverse=True,
            )
            url = None
            for f in files_sorted:
                if (f.get("file_type") or "").lower() in ("video/mp4", "mp4", "") and f.get("link"):
                    # skip tiny
                    if (f.get("height") or 0) >= 360 or not f.get("height"):
                        url = f["link"]
                        break
            if not url and files_sorted:
                url = files_sorted[0].get("link")
            if not url:
                continue

            used_ids.add(vid)
            pic = hit.get("image")
            out.append(
                {
                    "id": f"pexels_{vid}",
                    "url": url,
                    "pageURL": hit.get("url") or f"https://www.pexels.com/video/{vid}/",
                    "tags": query,
                    "title": (hit.get("url") or "").rstrip("/").split("/")[-1].replace("-", " ")[:60]
                    or f"pexels {vid}",
                    "thumb_url": pic,
                    "duration": hit.get("duration"),
                    "query": query,
                    "matched_search": query,
                    "source": "pexels",
                }
            )
            if len(out) >= count:
                break
        return out

    def find_clip(self, query: str, used_ids: set[str] | None = None, lang: str = "en"):
        c = self.find_candidates(query, count=1, used_ids=used_ids, lang=lang)
        return c[0] if c else None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        from pathlib import Path

        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        last_err: Exception | None = None
        for _ in range(retries):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=self.timeout) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=256 * 1024):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="pexels download")
                return
            except Exception as e:
                last_err = e
        raise RuntimeError(f"Pexels download failed: {last_err}")

    def download_thumb(self, thumb_url: str, dest_path: str) -> bool:
        if not thumb_url:
            return False
        try:
            self.download(thumb_url, dest_path, retries=2)
            return True
        except Exception:
            return False
