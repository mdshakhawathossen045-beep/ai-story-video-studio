"""
Coverr free stock videos — no API key.

Best-effort HTML search of coverr.co (rate-limited).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote_plus

import requests

from app.pacing import RateLimiter

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}


class CoverrClient:
    def __init__(self, timeout: int = 30, limiter: RateLimiter | None = None):
        self.timeout = timeout
        self.limiter = limiter or RateLimiter(min_interval_sec=0.9, jitter_sec=0.35)
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def _search_html(self, query: str) -> str:
        url = f"https://coverr.co/s?q={quote_plus(query)}"

        def do() -> str:
            r = self.session.get(url, timeout=self.timeout)
            r.raise_for_status()
            return r.text

        return self.limiter.call(do, label="coverr search")

    def find_candidates(
        self,
        query: str,
        count: int = 3,
        used_ids: set[str] | None = None,
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        used_ids = used_ids if used_ids is not None else set()
        found: list[dict[str, Any]] = []

        attempts = [query]
        words = re.findall(r"[A-Za-z0-9]+", query)
        if words:
            attempts.append(words[0])
        if len(words) >= 2:
            attempts.append(f"{words[0]} {words[1]}")

        for q in attempts:
            try:
                html = self._search_html(q)
            except Exception:
                continue

            # Common Coverr patterns: mp4 CDN links + video pages
            mp4s = re.findall(
                r"https://[^\"'\s]+coverr[^\"'\s]+\.mp4",
                html,
                flags=re.I,
            )
            # Also generic videos.cdn patterns used by coverr
            mp4s += re.findall(
                r"https://[^\"'\s]*coverr-api[^\"'\s]+\.mp4",
                html,
                flags=re.I,
            )
            mp4s += re.findall(
                r"https://cdn\.coverr\.co/[^\"'\s]+\.mp4",
                html,
                flags=re.I,
            )

            # page slugs
            pages = re.findall(r'href="(https://coverr\.co/videos/[^"]+)"', html)
            pages += re.findall(r'href="(/videos/[^"]+)"', html)

            # Build from unique mp4s first
            seen_url: set[str] = set()
            for url in mp4s:
                if url in seen_url:
                    continue
                seen_url.add(url)
                vid = re.sub(r"\W+", "_", url[-40:])
                if vid in used_ids:
                    continue
                used_ids.add(vid)
                title = q
                # try extract filename
                m = re.search(r"/([^/]+)\.mp4", url)
                if m:
                    title = m.group(1).replace("-", " ").replace("_", " ")
                found.append(
                    {
                        "id": f"coverr_{vid}",
                        "url": url,
                        "pageURL": pages[0] if pages else "https://coverr.co/",
                        "tags": title,
                        "title": title,
                        "thumb_url": None,
                        "duration": None,
                        "query": query,
                        "matched_search": q,
                        "source": "coverr",
                    }
                )
                if len(found) >= count:
                    return found

            # Follow a few video pages if no direct mp4s
            if len(found) < count:
                for page in pages[:6]:
                    if page.startswith("/"):
                        page = "https://coverr.co" + page
                    try:
                        def fetch_page(p=page) -> str:
                            r = self.session.get(p, timeout=self.timeout)
                            r.raise_for_status()
                            return r.text

                        page_html = self.limiter.call(fetch_page, label="coverr page")
                    except Exception:
                        continue
                    page_mp4s = re.findall(
                        r"https://[^\"'\s]+\.mp4",
                        page_html,
                        flags=re.I,
                    )
                    for url in page_mp4s:
                        if "coverr" not in url.lower() and "cdn" not in url.lower():
                            continue
                        if url in seen_url:
                            continue
                        seen_url.add(url)
                        vid = re.sub(r"\W+", "_", url[-40:])
                        if vid in used_ids:
                            continue
                        used_ids.add(vid)
                        slug = page.rstrip("/").split("/")[-1].replace("-", " ")
                        found.append(
                            {
                                "id": f"coverr_{vid}",
                                "url": url,
                                "pageURL": page,
                                "tags": slug,
                                "title": slug,
                                "thumb_url": None,
                                "duration": None,
                                "query": query,
                                "matched_search": q,
                                "source": "coverr",
                            }
                        )
                        if len(found) >= count:
                            return found
            if found:
                break

        return found

    def find_clip(self, query: str, used_ids: set[str] | None = None, lang: str = "en"):
        c = self.find_candidates(query, count=1, used_ids=used_ids, lang=lang)
        return c[0] if c else None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        from pathlib import Path

        last_err: Exception | None = None
        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, retries + 1):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=self.timeout) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=256 * 1024):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="coverr download")
                return
            except Exception as e:
                last_err = e
        raise RuntimeError(f"Coverr download failed: {last_err}")
