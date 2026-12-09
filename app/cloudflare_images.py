"""Cloudflare Workers AI FLUX.1 Schnell image generation (optional fallback)."""
from __future__ import annotations

import base64
import os
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, UnidentifiedImageError

MODEL = "@cf/black-forest-labs/flux-1-schnell"


def is_configured() -> bool:
    return bool(
        os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        and os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    )


def generate_scene_image(prompt: str, output_path: str | Path) -> Path:
    """Generate one scene image with Cloudflare Workers AI and save it as PNG."""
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
        json={
            "prompt": (prompt or "Cinematic documentary scene").strip()[:2048],
            "steps": 4,
        },
        timeout=(15, 180),
    )
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "").lower()
    image_bytes: bytes | None = None

    # Workers AI may return the generated image as raw image bytes.
    if content_type.startswith("image/"):
        image_bytes = response.content
    else:
        # Some response paths return JSON containing a base64-encoded image.
        try:
            payload = response.json()
        except ValueError as exc:
            preview = response.text[:240].replace("\\n", " ")
            raise RuntimeError(
                "Cloudflare returned neither an image response nor valid JSON "
                f"(content-type={content_type or 'unknown'}, body={preview!r})."
            ) from exc

        if payload.get("success") is False:
            errors = payload.get("errors") or []
            message = "; ".join(
                str(item.get("message") or item) for item in errors
            )
            raise RuntimeError(message or "Cloudflare image generation failed.")

        result = payload.get("result")
        if isinstance(result, dict):
            image_b64 = result.get("image")
        elif isinstance(result, str):
            image_b64 = result
        else:
            image_b64 = None

        if not image_b64:
            raise RuntimeError(
                "Cloudflare JSON response did not contain result.image."
            )

        try:
            image_bytes = base64.b64decode(image_b64, validate=True)
        except Exception as exc:
            raise RuntimeError(
                "Cloudflare returned invalid base64 image data."
            ) from exc

    # Normalize JPEG/PNG (and other Pillow-supported image formats) to PNG.
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(BytesIO(image_bytes)) as generated:
            generated.load()
            generated.convert("RGB").save(destination, format="PNG")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise RuntimeError(
            "Cloudflare response could not be decoded as an image "
            f"(content-type={content_type or 'unknown'}, "
            f"bytes={len(image_bytes)})."
        ) from exc

    return destination
