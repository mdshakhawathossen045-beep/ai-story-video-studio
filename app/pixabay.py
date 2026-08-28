"""Pixabay free stock video search + download helpers."""

from __future__ import annotations

import time
from typing import Any

import requests


PIXABAY_VIDEO_API = "https://pixabay.com/api/videos/"


class PixabayClient:
    def __init__(self, api_key: str, timeout: int = 30):
        if not api_key or api_key.startswith("your_"):
            raise ValueError(
                "Missing PIXABAY_API_KEY. Get a free key at "
                "https://pixabay.com/api/docs/ and put it in .env"
            )
        self.api_key = api_key
        self.timeout = timeout
        self.session = requests.Session()

    def search_videos(
        self,
        query: str,
        per_page: int = 5,
        video_type: str = "all",
        safesearch: str = "true",
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        """Search Pixabay videos. Returns list of hit dicts."""
        params = {
            "key": self.api_key,
            "q": query,
            "per_page": max(3, min(per_page, 20)),
            "video_type": video_type,
            "safesearch": safesearch,
            "lang": lang,
        }
        resp = self.session.get(PIXABAY_VIDEO_API, params=params, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return data.get("hits", [])

    def pick_best_video_url(self, hit: dict[str, Any], prefer: str = "medium") -> str | None:
        """
        Choose a downloadable mp4 URL from a Pixabay hit.
        prefer: large | medium | small | tiny
        """
        videos = hit.get("videos") or {}
        order = [prefer, "medium", "small", "large", "tiny"]
        seen = set()
        for key in order:
            if key in seen:
                continue
            seen.add(key)
            item = videos.get(key)
            if item and item.get("url"):
                return item["url"]
        return None

    def find_clip(
        self,
        query: str,
        used_ids: set[int] | None = None,
        lang: str = "en",
    ) -> dict[str, Any] | None:
        """
        Find one unused video for the query.
        Returns {id, url, pageURL, tags, duration, query} or None.
        """
        used_ids = used_ids if used_ids is not None else set()
        hits = self.search_videos(query, per_page=10, lang=lang)

        # Fallback: broaden query if empty
        if not hits and " " in query:
            short = " ".join(query.split()[:2])
            hits = self.search_videos(short, per_page=10, lang=lang)

        if not hits:
            hits = self.search_videos("nature", per_page=10, lang="en")

        for hit in hits:
            vid = hit.get("id")
            if vid in used_ids:
                continue
            url = self.pick_best_video_url(hit)
            if not url:
                continue
            return {
                "id": vid,
                "url": url,
                "pageURL": hit.get("pageURL", ""),
                "tags": hit.get("tags", ""),
                "duration": hit.get("duration"),
                "query": query,
            }
        return None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        """Download a video file to dest_path."""
        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                with self.session.get(url, stream=True, timeout=self.timeout) as r:
                    r.raise_for_status()
                    with open(dest_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                return
            except Exception as e:
                last_err = e
                time.sleep(1.5 * attempt)
        raise RuntimeError(f"Download failed for {url}: {last_err}")
