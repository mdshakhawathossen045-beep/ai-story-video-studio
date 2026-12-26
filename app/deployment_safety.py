"""Fail-safe checks for public web deployment configuration."""
from __future__ import annotations

import os
from typing import Mapping


def deployment_safety_errors(env: Mapping[str, str] | None = None) -> list[str]:
    """Return configuration errors; local development remains unrestricted."""
    values = os.environ if env is None else env
    if values.get("DREAMVIDEO_PUBLIC_DEPLOYMENT", "").strip() != "1":
        return []

    errors: list[str] = []
    secret = values.get("DREAMVIDEO_SECRET", "")
    if len(secret) < 32:
        errors.append("DREAMVIDEO_SECRET must contain at least 32 characters.")

    if values.get("DREAMVIDEO_HTTPS", "").strip() != "1":
        errors.append("DREAMVIDEO_HTTPS=1 is required for secure public session cookies.")

    if not values.get("DREAMVIDEO_DATA", "").strip():
        errors.append("DREAMVIDEO_DATA must point to the intended durable data directory.")

    if values.get("DREAMVIDEO_STORAGE_PERSISTENT", "").strip() != "1":
        errors.append(
            "DREAMVIDEO_STORAGE_PERSISTENT=1 is required only after verifying "
            "that the host preserves the data directory across restarts and redeploys."
        )
    return errors


def validate_public_deployment_config() -> None:
    errors = deployment_safety_errors()
    if errors:
        raise RuntimeError(
            "DreamVideo refused to start in public-deployment mode because data "
            "persistence is not verified. " + " ".join(errors)
        )
