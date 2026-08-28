"""
Mixkit free stock videos — NO API key required.

Searches https://mixkit.co/free-stock-video/<query>/
and downloads from assets.mixkit.co.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from app.pacing import RateLimiter, default_limiter


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class MixkitClient:
    def __init__(self, timeout: int = 30, limiter: RateLimiter | None = None):
        self.timeout = timeout
        self.limiter = limiter or default_limiter
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    @staticmethod
    def _slug(query: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")
        return slug or "nature"

    def _search_page(self, query: str) -> list[dict[str, str]]:
        """Return list of {id, slug, page_url, title} from a Mixkit tag/search page."""
        slug = self._slug(query)
        url = f"https://mixkit.co/free-stock-video/{slug}/"
        try:
            def do() -> str:
                resp = self.session.get(url, timeout=self.timeout)
                if resp.status_code != 200:
                    raise requests.HTTPError(f"status {resp.status_code}")
                return resp.text

            html = self.limiter.call(do, label="mixkit search")
        except Exception:
            return []

        found = re.findall(r"/free-stock-video/([a-z0-9-]+)-(\d+)/", html)
        results: list[dict[str, str]] = []
        seen: set[str] = set()
        for title_slug, vid in found:
            if vid in seen or not vid.isdigit():
                continue
            seen.add(vid)
            title = title_slug.replace("-", " ").strip()
            results.append(
                {
                    "id": vid,
                    "slug": f"{title_slug}-{vid}",
                    "title": title,
                    "page_url": f"https://mixkit.co/free-stock-video/{title_slug}-{vid}/",
                    "query": query,
                }
            )
        return results

    def query_attempts(self, query: str) -> list[str]:
        """Build fallback search terms from a descriptive query."""
        attempts: list[str] = []
        seen: set[str] = set()

        def add(term: str) -> None:
            t = term.strip()
            if not t:
                return
            key = t.lower()
            if key in seen:
                return
            seen.add(key)
            attempts.append(t)

        add(query)
        words = [w for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) > 2]

        if len(words) >= 2:
            add(f"{words[0]} {words[1]}")
            add(f"{words[-2]} {words[-1]}")
        for w in reversed(words):
            add(w)
        for w in words:
            add(w)

        for fb in (
            "laptop", "office", "business", "technology", "computer",
            "city", "nature", "people", "money", "sunset",
        ):
            add(fb)
        return attempts

    def thumb_url(self, video_id: str) -> str:
        return f"https://assets.mixkit.co/videos/{video_id}/{video_id}-thumb-720-0.jpg"

    def resolve_mp4_url(self, video_id: str) -> str | None:
        """Pick a working quality URL (720 preferred)."""
        for quality in ("720", "1080", "360"):
            url = f"https://assets.mixkit.co/videos/{video_id}/{video_id}-{quality}.mp4"
            try:
                r = self.session.head(url, timeout=self.timeout, allow_redirects=True)
                if r.status_code == 200:
                    return url
            except requests.RequestException:
                pass
            try:
                r = self.session.get(
                    url,
                    timeout=self.timeout,
                    headers={**HEADERS, "Range": "bytes=0-1"},
                    stream=True,
                )
                if r.status_code in (200, 206):
                    r.close()
                    return url
            except requests.RequestException:
                continue
        return None

    def find_candidates(
        self,
        query: str,
        count: int = 3,
        used_ids: set[str] | None = None,
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        """
        Return up to `count` distinct downloadable candidates for a query.
        Ranked by quality_score.
        """
        from app.quality import rank_candidates

        used_ids = used_ids if used_ids is not None else set()
        found: list[dict[str, Any]] = []
        local_used = set(used_ids)
        target = max(count * 2, count)

        for q in self.query_attempts(query):
            hits = self._search_page(q)
            if not hits:
                continue
            for hit in hits:
                vid = str(hit["id"])
                if vid in local_used:
                    continue
                mp4 = self.resolve_mp4_url(vid)
                if not mp4:
                    continue
                local_used.add(vid)
                found.append(
                    {
                        "id": vid,
                        "url": mp4,
                        "pageURL": hit["page_url"],
                        "tags": hit.get("slug", q),
                        "title": hit.get("title") or hit.get("slug", q),
                        "thumb_url": self.thumb_url(vid),
                        "duration": None,
                        "query": query,
                        "matched_search": q,
                        "source": "mixkit",
                    }
                )
                if len(found) >= target:
                    break
            if len(found) >= target:
                break

        ranked = rank_candidates(found, query)
        return ranked[:count]

    def find_clip(
        self,
        query: str,
        used_ids: set[str] | None = None,
        lang: str = "en",
    ) -> dict[str, Any] | None:
        cands = self.find_candidates(query, count=1, used_ids=used_ids, lang=lang)
        return cands[0] if cands else None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        last_err: Exception | None = None
        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, retries + 1):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=self.timeout) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=1024 * 256):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="mixkit download")
                return
            except Exception as e:
                last_err = e
                time.sleep(1.2 * attempt)
        raise RuntimeError(f"Download failed for {url}: {last_err}")

    def download_thumb(self, video_id: str, dest_path: str) -> bool:
        url = self.thumb_url(video_id)
        try:
            self.download(url, dest_path, retries=2)
            return Path(dest_path).exists() and Path(dest_path).stat().st_size > 0
        except Exception:
            return False


def pixabay_search_url(query: str) -> str:
    """Helper link if user wants to grab from Pixabay manually."""
    return f"https://pixabay.com/videos/search/{quote(query)}/"
