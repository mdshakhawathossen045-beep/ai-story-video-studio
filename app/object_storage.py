"""Private local or S3-compatible object storage for rendered MP4 files.

Cloudflare R2 is S3-compatible. Objects are kept private and served only through
the authenticated application download route.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any


def backend() -> str:
    value = os.getenv("DREAMVIDEO_STORAGE_BACKEND", "local").strip().lower()
    if value not in {"local", "s3"}:
        raise RuntimeError("DREAMVIDEO_STORAGE_BACKEND must be 'local' or 's3'.")
    return value


@lru_cache(maxsize=1)
def _s3_client():
    required = {
        "S3_BUCKET": os.getenv("S3_BUCKET", "").strip(),
        "S3_ENDPOINT_URL": os.getenv("S3_ENDPOINT_URL", "").strip(),
        "S3_ACCESS_KEY_ID": os.getenv("S3_ACCESS_KEY_ID", "").strip(),
        "S3_SECRET_ACCESS_KEY": os.getenv("S3_SECRET_ACCESS_KEY", "").strip(),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError("S3-compatible storage is missing: " + ", ".join(missing))
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError("S3-compatible storage is enabled but boto3 is not installed.") from exc
    return boto3.client(
        "s3",
        endpoint_url=required["S3_ENDPOINT_URL"],
        aws_access_key_id=required["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=required["S3_SECRET_ACCESS_KEY"],
        region_name=os.getenv("S3_REGION", "auto"),
        config=Config(signature_version="s3v4"),
    )


def validate_storage_config() -> None:
    if backend() == "s3":
        _s3_client()


def persist_video(local_path: str | Path, user_id: str, project_id: str) -> str:
    path = Path(local_path)
    if backend() == "local":
        return str(path)
    bucket = os.environ["S3_BUCKET"].strip()
    key = f"users/{user_id}/projects/{project_id}/final.mp4"
    _s3_client().upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
    return f"s3://{bucket}/{key}"


def is_remote_video(path: str | None) -> bool:
    return bool(path and path.startswith("s3://"))


def open_remote_video(uri: str) -> Any:
    if not is_remote_video(uri):
        raise ValueError("Not an S3-compatible video URI.")
    bucket_and_key = uri[5:]
    bucket, separator, key = bucket_and_key.partition("/")
    if not separator or not bucket or not key:
        raise ValueError("Invalid stored video URI.")
    configured_bucket = os.getenv("S3_BUCKET", "").strip()
    if bucket != configured_bucket:
        raise RuntimeError("Stored video bucket does not match configured storage.")
    return _s3_client().get_object(Bucket=bucket, Key=key)["Body"]
