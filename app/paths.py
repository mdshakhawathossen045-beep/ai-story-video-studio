"""Download library paths — every run gets a unique folder (never overwrites)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path


def default_downloads_root(app_dir: Path | None = None) -> Path:
    """Dedicated root for all downloaded video projects."""
    if app_dir is None:
        app_dir = Path(__file__).resolve().parent.parent
    return app_dir / "downloads"


def _safe_slug(text: str, max_len: int = 40) -> str:
    text = re.sub(r"[^\w\s-]", "", text or "", flags=re.UNICODE)
    text = re.sub(r"[-\s]+", "_", text).strip("_")
    return (text[:max_len] or "run").lower()


def make_unique_run_dir(
    downloads_root: str | Path,
    project_name: str | None = None,
) -> Path:
    """
    Create a brand-new run folder under downloads_root.

    Layout:
      downloads/
        20260723_153012_my_video/
          videos/     <- mp4 clips only
          assets/     <- script + voiceover
          timing.txt, timing.json, ...

    Never reuses an existing folder. If a name collision happens
    (same second), appends _2, _3, ...
    """
    root = Path(downloads_root)
    root.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = _safe_slug(project_name or "run")
    base_name = f"{stamp}_{slug}"

    candidate = root / base_name
    n = 2
    while candidate.exists():
        candidate = root / f"{base_name}_{n}"
        n += 1

    videos = candidate / "videos"
    assets = candidate / "assets"
    videos.mkdir(parents=True, exist_ok=False)
    assets.mkdir(parents=True, exist_ok=True)

    return candidate


def append_run_index(
    downloads_root: str | Path,
    run_dir: Path,
    meta: dict,
) -> Path:
    """
    Keep a simple history file of all runs (for UI / future library browser).
    """
    root = Path(downloads_root)
    root.mkdir(parents=True, exist_ok=True)
    index_path = root / "runs_index.json"

    entry = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "folder": str(run_dir.resolve()),
        "name": run_dir.name,
        **meta,
    }

    history: list = []
    if index_path.exists():
        try:
            history = json.loads(index_path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []

    history.insert(0, entry)  # newest first
    # keep last 200 runs in index
    history = history[:200]
    index_path.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8")
    return index_path


def list_recent_runs(downloads_root: str | Path, limit: int = 20) -> list[dict]:
    root = Path(downloads_root)
    index_path = root / "runs_index.json"
    if not index_path.exists():
        # fallback: scan folders
        if not root.exists():
            return []
        dirs = sorted(
            [p for p in root.iterdir() if p.is_dir() and (p / "videos").exists()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [{"name": d.name, "folder": str(d)} for d in dirs[:limit]]

    try:
        history = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(history, list):
            return history[:limit]
    except Exception:
        pass
    return []
