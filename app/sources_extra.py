"""
Extra free media sources (no/optional API keys):
  - Wikimedia Commons (video + images)
  - Internet Archive (video search)
  - Unsplash (photos, optional key or source.unsplash demo)

Videvo/Videezy often require accounts — we expose search URLs as manual fallbacks.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote_plus

import requests

from app.pacing import RateLimiter, default_limiter

HEADERS = {"User-Agent": "StoryVideoStudio/2.0 (educational; local tool)"}


class WikimediaClient:
    API = "https://commons.wikimedia.org/w/api.php"

    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or default_limiter
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def find_candidates(self, query: str, count: int = 3, used_ids: set[str] | None = None, media: str = "video") -> list[dict[str, Any]]:
        used_ids = used_ids or set()
        # Prefer video file types
        if media == "video":
            search = f"{query} filetype:video"
        else:
            search = f"{query} filetype:bitmap"

        def do() -> dict:
            r = self.session.get(
                self.API,
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": search,
                    "gsrlimit": max(count * 3, 6),
                    "gsrnamespace": 6,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|size",
                },
                timeout=30,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = self.limiter.call(do, label="wikimedia")
        except Exception:
            return []

        pages = (data.get("query") or {}).get("pages") or {}
        out = []
        for _pid, page in pages.items():
            info = (page.get("imageinfo") or [{}])[0]
            url = info.get("url")
            mime = (info.get("mime") or "").lower()
            title = page.get("title") or query
            if not url:
                continue
            if media == "video" and "video" not in mime and not url.lower().endswith((".webm", ".ogv", ".mp4")):
                continue
            if media == "image" and "image" not in mime:
                continue
            vid = f"wm_{page.get('pageid')}"
            if vid in used_ids:
                continue
            used_ids.add(vid)
            out.append(
                {
                    "id": vid,
                    "url": url,
                    "pageURL": f"https://commons.wikimedia.org/wiki/{quote_plus(title)}",
                    "title": title.replace("File:", ""),
                    "tags": query,
                    "thumb_url": info.get("url") if media == "image" else None,
                    "duration": None,
                    "query": query,
                    "matched_search": query,
                    "source": "wikimedia",
                    "media_type": media,
                }
            )
            if len(out) >= count:
                break
        return out

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        from pathlib import Path

        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        last = None
        for _ in range(retries):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=60) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(256 * 1024):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="wm download")
                return
            except Exception as e:
                last = e
        raise RuntimeError(f"Wikimedia download failed: {last}")


class ArchiveOrgClient:
    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or default_limiter
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def find_candidates(self, query: str, count: int = 2, used_ids: set[str] | None = None, **_k) -> list[dict[str, Any]]:
        used_ids = used_ids or set()
        url = (
            "https://archive.org/advancedsearch.php"
            f"?q=({quote_plus(query)}) AND mediatype:(movies)"
            "&fl[]=identifier&fl[]=title&fl[]=description&rows=12&page=1&output=json"
        )

        def do() -> dict:
            r = self.session.get(url, timeout=30)
            r.raise_for_status()
            return r.json()

        try:
            data = self.limiter.call(do, label="archive.org")
        except Exception:
            return []

        out = []
        for doc in (data.get("response") or {}).get("docs") or []:
            ident = doc.get("identifier")
            if not ident or f"ia_{ident}" in used_ids:
                continue
            # Prefer a downloadable mp4 if present via metadata
            mp4 = self._best_mp4(ident)
            if not mp4:
                continue
            used_ids.add(f"ia_{ident}")
            out.append(
                {
                    "id": f"ia_{ident}",
                    "url": mp4,
                    "pageURL": f"https://archive.org/details/{ident}",
                    "title": doc.get("title") or ident,
                    "tags": query,
                    "thumb_url": f"https://archive.org/services/img/{ident}",
                    "duration": None,
                    "query": query,
                    "matched_search": query,
                    "source": "internet_archive",
                    "media_type": "video",
                }
            )
            if len(out) >= count:
                break
        return out

    def _best_mp4(self, ident: str) -> str | None:
        try:
            def do() -> dict:
                r = self.session.get(f"https://archive.org/metadata/{ident}", timeout=25)
                r.raise_for_status()
                return r.json()

            meta = self.limiter.call(do, label="ia meta")
            files = meta.get("files") or []
            mp4s = [f for f in files if str(f.get("name", "")).lower().endswith(".mp4")]
            if not mp4s:
                return None
            # smallest reasonable file first (faster)
            mp4s.sort(key=lambda f: int(f.get("size") or 10**12))
            name = mp4s[0]["name"]
            return f"https://archive.org/download/{ident}/{name}"
        except Exception:
            return None

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        from pathlib import Path

        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        last = None
        for _ in range(retries):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=90) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(256 * 1024):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="ia download")
                return
            except Exception as e:
                last = e
        raise RuntimeError(f"Archive.org download failed: {last}")


class UnsplashClient:
    """Photo search. Uses official API if UNSPLASH_ACCESS_KEY set."""

    def __init__(self, access_key: str | None = None, limiter: RateLimiter | None = None):
        self.key = (access_key or os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()
        self.limiter = limiter or default_limiter
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        if self.key:
            self.session.headers["Authorization"] = f"Client-ID {self.key}"

    def find_candidates(self, query: str, count: int = 3, used_ids: set[str] | None = None, **_k) -> list[dict[str, Any]]:
        used_ids = used_ids or set()
        if not self.key:
            # Manual fallback link only
            return []
        def do() -> dict:
            r = self.session.get(
                "https://api.unsplash.com/search/photos",
                params={"query": query, "per_page": max(count, 3)},
                timeout=25,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = self.limiter.call(do, label="unsplash")
        except Exception:
            return []
        out = []
        for hit in data.get("results") or []:
            vid = f"unsplash_{hit.get('id')}"
            if vid in used_ids:
                continue
            urls = hit.get("urls") or {}
            url = urls.get("regular") or urls.get("full")
            if not url:
                continue
            used_ids.add(vid)
            out.append(
                {
                    "id": vid,
                    "url": url,
                    "pageURL": (hit.get("links") or {}).get("html") or "",
                    "title": (hit.get("alt_description") or query)[:80],
                    "tags": query,
                    "thumb_url": urls.get("thumb") or url,
                    "duration": None,
                    "query": query,
                    "matched_search": query,
                    "source": "unsplash",
                    "media_type": "image",
                }
            )
            if len(out) >= count:
                break
        return out

    def download(self, url: str, dest_path: str, retries: int = 3) -> None:
        from pathlib import Path

        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        last = None
        for _ in range(retries):
            try:
                def do() -> None:
                    with self.session.get(url, stream=True, timeout=40) as r:
                        r.raise_for_status()
                        with open(dest_path, "wb") as f:
                            for chunk in r.iter_content(256 * 1024):
                                if chunk:
                                    f.write(chunk)

                self.limiter.call(do, label="unsplash dl")
                return
            except Exception as e:
                last = e
        raise RuntimeError(f"Unsplash download failed: {last}")


def manual_search_links(query: str) -> dict[str, str]:
    """Links for sources that need browser/login (Videvo, Videezy, FreeSound, NASA, Openverse)."""
    q = quote_plus(query)
    return {
        "pixabay": f"https://pixabay.com/videos/search/{q}/",
        "pexels": f"https://www.pexels.com/search/videos/{q}/",
        "mixkit": f"https://mixkit.co/free-stock-video/{query.replace(' ', '-')}/",
        "coverr": f"https://coverr.co/s?q={q}",
        "videvo": f"https://www.videvo.net/search/{q}/",
        "videezy": f"https://www.videezy.com/free-video/{q}",
        "wikimedia": f"https://commons.wikimedia.org/w/index.php?search={q}&type=image",
        "internet_archive": f"https://archive.org/search?query={q}&and%5B%5D=mediatype%3A%22movies%22",
        "nasa": f"https://images.nasa.gov/search?q={q}",
        "unsplash": f"https://unsplash.com/s/photos/{q}",
        "freesound": f"https://freesound.org/search/?q={q}",
        "openverse": f"https://openverse.org/search/?q={q}",
    }
