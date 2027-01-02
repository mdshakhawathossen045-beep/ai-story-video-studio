"""Cloudflare Workers AI FLUX.1 Schnell image generation (optional fallback)."""
from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import time
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, UnidentifiedImageError

MODEL = "@cf/black-forest-labs/flux-1-schnell"
MAX_PROMPT_CHARS = 2048


def is_configured() -> bool:
    return bool(
        os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        and os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    )


def _compact_fallback_prompt(prompt: str) -> str:
    """Keep the scene's main subject but remove long/complex prompt instructions."""
    source = prompt or ""
    match = re.search(r"PRIMARY SUBJECT:\s*(.*?)(?:[.;]|$)", source, re.I | re.S)
    subject = match.group(1) if match else ""
    if not subject:
        # General-purpose prompts may lack a hand-written subject anchor.
        # Extract the narration-specific scene instead of generic prompt rules.
        scene_match = re.search(
            r"Exact scene to depict:\s*(.*?)(?:\.\s*Whole-story context|\s*Whole-story context|$)",
            source,
            re.I | re.S,
        )
        subject = scene_match.group(1) if scene_match else ""
    subject = re.sub(r"\s+", " ", subject).strip(" ,;:.")
    if not subject:
        subject = re.sub(r"\s+", " ", prompt or "").strip()
    subject = subject[:420].rsplit(" ", 1)[0] if len(subject) > 420 else subject
    if not subject:
        subject = "a cinematic documentary scene"
    return f"Photorealistic cinematic documentary image showing {subject}. Detailed, realistic lighting."


def _post_with_transient_retries(url: str, headers: dict, prompt: str):
    """Retry temporary Cloudflare overloads/timeouts without changing the scene."""
    transient_statuses = {408, 425, 429, 500, 502, 503, 504}
    last_error = None
    for attempt in range(3):
        try:
            response = requests.post(
                url, headers=headers,
                json={"prompt": prompt, "steps": 4},
                timeout=(15, 240),
            )
            if response.status_code not in transient_statuses:
                return response
            last_error = requests.HTTPError(
                f"Temporary Cloudflare response HTTP {response.status_code}",
                response=response,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc
        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(
        f"Cloudflare image generation remained unavailable after 3 attempts: {last_error}"
    ) from last_error


def _request_image(url: str, token: str, prompt: str):
    """Generate a scene image, retry transient failures, and simplify rejected prompts."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    clean_prompt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", (prompt or "Cinematic documentary scene"))
    clean_prompt = re.sub(r"\s+", " ", clean_prompt).strip()[:MAX_PROMPT_CHARS]
    response = _post_with_transient_retries(url, headers, clean_prompt)
    try:
        response.raise_for_status()
        return response
    except requests.HTTPError as first_error:
        if response.status_code != 400:
            raise
        fallback_prompt = _compact_fallback_prompt(prompt)
        if fallback_prompt == clean_prompt:
            raise RuntimeError(
                f"Cloudflare rejected the image prompt (HTTP 400): {response.text[:400]}"
            ) from first_error
        retry = _post_with_transient_retries(url, headers, fallback_prompt)
        try:
            retry.raise_for_status()
        except requests.HTTPError as retry_error:
            detail = (retry.text or response.text or "No error details returned")[:400]
            raise RuntimeError(
                f"Cloudflare rejected both the full and simplified scene prompts "
                f"(HTTP {retry.status_code}): {detail}"
            ) from retry_error
        return retry


def _cache_path(prompt: str) -> Path | None:
    """Location of a reusable image, so a retried render does not spend quota twice."""
    root = os.getenv("DREAMVIDEO_IMAGE_CACHE", "").strip()
    if not root:
        return None
    return Path(root) / (hashlib.sha256(f"{MODEL}\n{prompt}".encode()).hexdigest() + ".png")


def generate_scene_image(prompt: str, output_path: str | Path) -> Path:
    """Generate one scene image with Cloudflare Workers AI and save it as PNG."""
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not token or not account_id:
        raise RuntimeError("Cloudflare Workers AI credentials are not configured.")

    cached = _cache_path(prompt)
    if cached and cached.is_file():
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cached, destination)
        return destination

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{MODEL}"
    )
    response = _request_image(url, token, prompt)

    content_type = response.headers.get("Content-Type", "").lower()
    image_bytes: bytes | None = None

    if content_type.startswith("image/"):
        image_bytes = response.content
    else:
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

    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(destination, cached)
    return destination
