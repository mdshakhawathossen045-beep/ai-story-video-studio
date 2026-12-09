"""Cloudflare Workers AI FLUX.1 Schnell image generation (optional fallback)."""
from __future__ import annotations

import base64
import os
from pathlib import Path

import requests

MODEL = "@cf/black-forest-labs/flux-1-schnell"


def is_configured() -> bool:
    return bool(
        os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        and os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    )


def generate_scene_image(prompt: str, output_path: str | Path) -> Path:
    """Generate one PNG with Cloudflare Workers AI and save it locally."""
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not token or not account_id:
        raise RuntimeError("Cloudflare Workers AI credentials are not configured.")

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{MODEL}"
    )
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={"prompt": (prompt or "Cinematic documentary scene").strip()[:2048],
              "steps": 4},
        timeout=(15, 180),
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("success") is False:
        errors = payload.get("errors") or []
        message = "; ".join(str(item.get("message") or item) for item in errors)
        raise RuntimeError(message or "Cloudflare image generation failed.")

    result = payload.get("result")
    if isinstance(result, dict):
        image_b64 = result.get("image")
    elif isinstance(result, str):
        image_b64 = result
    else:
        image_b64 = None
    if not image_b64:
        raise RuntimeError("Cloudflare returned no image data.")

    try:
        image_bytes = base64.b64decode(image_b64, validate=True)
    except Exception as exc:
        raise RuntimeError("Cloudflare returned invalid image data.") from exc
    if not image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Cloudflare response was not a valid PNG image.")

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(image_bytes)
    return destination
