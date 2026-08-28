"""
Multi-provider AI director backend.

Talks to OpenRouter, OpenAI, Anthropic, Google Gemini, Groq, DeepSeek,
Mistral, Together and NVIDIA (build.nvidia.com) via their REST chat APIs
and returns ONE JSON object.

openrouter_ai.py decides WHICH providers/keys to try (preference + failover);
each chat_json() call below only raises RotateError when THIS key is
unusable (auth / credit / rate-limit / server error) so the caller moves on
to the next key or provider automatically.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "openrouter": {"label": "OpenRouter", "base": "https://openrouter.ai/api/v1",
                   "mode": "openai", "model": "openai/gpt-4o-mini", "json": True},
    "openai": {"label": "OpenAI", "base": "https://api.openai.com/v1",
               "mode": "openai", "model": "gpt-4o-mini", "json": True},
    "anthropic": {"label": "Anthropic (Claude)", "base": "https://api.anthropic.com",
                  "mode": "anthropic", "model": "claude-3-5-sonnet-latest", "json": False},
    "gemini": {"label": "Google Gemini", "base": "https://generativelanguage.googleapis.com",
               "mode": "gemini", "model": "gemini-2.0-flash", "json": False},
    "groq": {"label": "Groq (Llama)", "base": "https://api.groq.com/openai/v1",
             "mode": "openai", "model": "llama-3.3-70b-versatile", "json": True},
    "deepseek": {"label": "DeepSeek", "base": "https://api.deepseek.com/v1",
                 "mode": "openai", "model": "deepseek-chat", "json": False},
    "mistral": {"label": "Mistral", "base": "https://api.mistral.ai/v1",
                "mode": "openai", "model": "mistral-large-latest", "json": False},
    "together": {"label": "Together AI", "base": "https://api.together.xyz/v1",
                 "mode": "openai",
                 "model": "meta-llama/Llama-3.3-70B-Instruct-Turbo", "json": False},
    "nvidia": {"label": "NVIDIA (build.nvidia.com)",
               "base": "https://integrate.api.nvidia.com/v1",
               "mode": "openai",
               "model": "deepseek-ai/deepseek-v4-pro-0813", "json": True},
}

AI_PROVIDER_IDS: tuple[str, ...] = tuple(AI_PROVIDERS)

SWITCHABLE = (401, 402, 403, 429)


class RotateError(Exception):
    """This key/provider is exhausted, limited or wrong — try the next one."""


def parse_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if "```" in text:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if m:
            text = m.group(1).strip()
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            raise
        out = json.loads(m.group(0))
    if not isinstance(out, dict):
        raise ValueError("AI response was not a JSON object")
    return out


def chat_json(
    provider: str,
    key: str,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.35,
    timeout: int = 120,
) -> dict[str, Any]:
    meta = AI_PROVIDERS.get(provider)
    if not meta:
        raise ValueError(f"Unknown AI provider: {provider}")
    mode = meta["mode"]
    base = meta["base"].rstrip("/")

    if mode == "openai":
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "max_tokens": 4096,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if meta.get("json"):
            payload["response_format"] = {"type": "json_object"}
        resp = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if resp.status_code in SWITCHABLE or resp.status_code >= 500:
            raise RotateError(f"{provider} {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"{provider} {resp.status_code}: {resp.text[:300]}")
        return parse_json(resp.json()["choices"][0]["message"]["content"])

    if mode == "anthropic":
        resp = requests.post(
            f"{base}/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4096,
                "temperature": temperature,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=timeout,
        )
        if resp.status_code in SWITCHABLE or resp.status_code >= 500:
            raise RotateError(f"anthropic {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"anthropic {resp.status_code}: {resp.text[:300]}")
        text = "".join(
            b.get("text", "")
            for b in (resp.json().get("content") or [])
            if b.get("type") == "text"
        )
        if not text:
            raise RuntimeError("anthropic returned empty content")
        return parse_json(text)

    if mode == "gemini":
        url = f"{base}/v1beta/models/{model}:generateContent?key={key}"
        resp = requests.post(
            url,
            headers={"Content-Type": "application/json"},
            json={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"parts": [{"text": user}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "responseMimeType": "application/json",
                },
            },
            timeout=timeout,
        )
        if resp.status_code in SWITCHABLE or resp.status_code >= 500:
            raise RotateError(f"gemini {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"gemini {resp.status_code}: {resp.text[:300]}")
        text = "".join(
            part.get("text", "")
            for cand in (resp.json().get("candidates") or [])
            for part in ((cand.get("content") or {}).get("parts") or [])
        )
        if not text:
            raise RuntimeError("gemini returned empty content")
        return parse_json(text)

    raise ValueError(f"Unsupported provider mode: {mode}")


def active_providers() -> list[tuple[str, str]]:
    """Ordered (provider_id, model) list honoring the user's preference.

    strategy 'all'  -> every configured provider (auto-failover order).
    strategy 'list' -> only the checked, configured providers, in the order
                       they were checked. If none of the checked providers has
                       a key, fall back to all configured so runs never stall.
    Order is the failover order: first entry is tried first."""
    from . import keychain

    pref = keychain.load_ai_pref()
    configured_now = [p for p in AI_PROVIDER_IDS if keychain.configured(p)]
    if pref["strategy"] == "list" and pref["providers"]:
        ids = [p for p in pref["providers"] if keychain.configured(p)]
        if not ids:
            ids = configured_now
    else:
        ids = configured_now
    models = pref["models"]

    def _model(pid: str) -> str:
        m = models.get(pid)
        if m:
            return m
        if pid == "openrouter":
            env_m = os.getenv("OPENROUTER_MODEL", "").strip()
            if env_m:
                return env_m
        if pid == "nvidia":
            env_m = os.getenv("NVIDIA_MODEL", "").strip()
            if env_m:
                return env_m
        return AI_PROVIDERS[pid]["model"]

    return [(pid, _model(pid)) for pid in ids]


def describe() -> str:
    acts = active_providers()
    if not acts:
        return "none"
    pid, model = acts[0]
    return f"{pid}/{model}"