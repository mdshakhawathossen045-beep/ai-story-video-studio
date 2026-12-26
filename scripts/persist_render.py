"""Upload a completed GitHub Actions render to an explicitly configured private S3 bucket."""
from __future__ import annotations

import os
from pathlib import Path

from app.object_storage import persist_video


def main() -> None:
    video = Path(os.environ["VIDEO_PATH"]).resolve()
    if not video.is_file():
        raise FileNotFoundError(f"Rendered video not found: {video}")
    run_id = os.environ.get("GITHUB_RUN_ID", "manual")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    uri = persist_video(video, "github-actions", f"run-{run_id}-{attempt}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write("\nPrivate video storage: `" + uri + "`\n")
    print("Video copied to configured private object storage.")


if __name__ == "__main__":
    main()
