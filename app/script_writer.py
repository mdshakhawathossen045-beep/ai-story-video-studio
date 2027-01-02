"""Topic -> narration draft using Cloudflare Workers AI (same free daily allocation as images).

The draft is always shown to the user for review; it is never rendered automatically
because a language model can state wrong facts.
"""
from __future__ import annotations

import os

import requests

MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
WORDS_PER_MINUTE = 135
MIN_MINUTES, MAX_MINUTES = 1, 10
MAX_SCRIPT_CHARS = 10_000

SYSTEM = (
    "You write English narration for documentary-style videos. Return only the words "
    "to be spoken: no title, headings, scene labels, markdown or stage directions. "
    "Use short sentences, each describing something that can be shown. State only "
    "well-established facts, and say clearly when something is legend or unproven. "
    "Do not glorify idolatry, polytheistic worship or other shirk."
)


def build_messages(topic: str, style: str, minutes: int) -> list[dict[str, str]]:
    words = minutes * WORDS_PER_MINUTE
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Topic: {topic}\nStyle: {style}\nLength: about {words} words."},
    ]


def write_script(topic: str, style: str, minutes: int) -> str:
    topic = (topic or "").strip()[:300]
    if not topic:
        raise ValueError("Enter a topic first.")
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise ValueError("Choose a length from 1 to 10 minutes.")
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not token or not account:
        raise RuntimeError("Cloudflare is not configured, so a draft cannot be written.")
    try:
        response = requests.post(
            f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}",
            headers={"Authorization": f"Bearer {token}"},
            json={"messages": build_messages(topic, style, minutes), "max_tokens": 3000},
            timeout=(15, 240),
        )
        response.raise_for_status()
        text = (response.json().get("result") or {}).get("response", "")
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(
            "Script draft failed. The free daily limit may be used up; try again later."
        ) from exc
    text = str(text).strip()
    if not text:
        raise RuntimeError("The model returned an empty draft. Try again.")
    return text[:MAX_SCRIPT_CHARS]
