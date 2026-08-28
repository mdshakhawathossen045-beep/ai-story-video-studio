"""
Keychain — multi-key, multi-provider settings with automatic failover.

Stores editable API keys per provider in settings.json (next to the app) plus
an "AI preference" (which AI provider(s) the AI director should actually use:
one, several, or ALL — auto-failover on auth / credit / rate-limit errors).

Providers + fallback env vars (.env):
  AI:      openrouter, openai, anthropic, gemini, groq, deepseek, mistral,
           together, nvidia
  Stock:   pexels, pixabay, unsplash

Precedence per provider: explicit CLI/UI value > saved settings keys > .env.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
KEY_FILE = APP_DIR / "settings.json"

AI_PROVIDER_IDS: tuple[str, ...] = (
    "openrouter", "openai", "anthropic", "gemini",
    "groq", "deepseek", "mistral", "together", "nvidia",
)
STOCK_PROVIDER_IDS: tuple[str, ...] = ("pexels", "pixabay", "unsplash")
PROVIDERS: tuple[str, ...] = AI_PROVIDER_IDS + STOCK_PROVIDER_IDS

PROVIDER_LABELS: dict[str, str] = {
    "openrouter": "OpenRouter", "openai": "OpenAI", "anthropic": "Anthropic (Claude)",
    "gemini": "Google Gemini", "groq": "Groq (Llama)", "deepseek": "DeepSeek",
    "mistral": "Mistral", "together": "Together AI", "nvidia": "NVIDIA (build.nvidia.com)",
    "pexels": "Pexels", "pixabay": "Pixabay", "unsplash": "Unsplash",
}

_ENV_KEYS: dict[str, str] = {
    "openrouter": "OPENROUTER_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "together": "TOGETHER_API_KEY",
    "nvidia": "NVIDIA_API_KEY",
    "pexels": "PEXELS_API_KEY",
    "pixabay": "PIXABAY_API_KEY",
    "unsplash": "UNSPLASH_ACCESS_KEY",
}


def _load_raw() -> dict:
    if KEY_FILE.exists():
        try:
            data = json.loads(KEY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def load() -> dict[str, list[str]]:
    """Only the keys saved in settings.json (what the Settings UI edits)."""
    store = _load_raw().get("providers") or {}
    store = store if isinstance(store, dict) else {}
    out: dict[str, list[str]] = {}
    for p in PROVIDERS:
        vals = store.get(p) or []
        out[p] = [str(k).strip() for k in vals if str(k).strip()]
    return out


def env_key(provider: str) -> str:
    return os.getenv(_ENV_KEYS.get(provider, ""), "").strip()


def keys(provider: str) -> list[str]:
    """Env default first, then saved keys — the keys the pipeline actually uses."""
    ks = load().get(provider) or []
    ev = env_key(provider)
    if ev and ev not in ks:
        return [ev] + ks
    return ks


def configured(provider: str) -> bool:
    return bool(keys(provider))


def save(data: dict[str, list[str]]) -> None:
    """Persist saved keys, preserving any existing AI preference."""
    raw = _load_raw()
    raw["providers"] = {
        p: [str(k).strip() for k in (data.get(p) or []) if str(k).strip()]
        for p in PROVIDERS
    }
    _write(raw)


# ---------------------------------------------------------------------------
# AI preference: which provider(s) the AI director uses.
# ---------------------------------------------------------------------------

def load_ai_pref() -> dict:
    ai = _load_raw().get("ai") or {}
    ai = ai if isinstance(ai, dict) else {}
    strategy = "all" if str(ai.get("strategy", "all")) == "all" else "list"
    providers = [p for p in (ai.get("providers") or []) if p in AI_PROVIDER_IDS]
    models = {str(k): str(v) for k, v in (ai.get("models") or {}).items()
              if str(v).strip()}
    return {"strategy": strategy, "providers": providers, "models": models}


def save_ai_pref(strategy: str, providers: list[str], models: dict[str, str]) -> None:
    raw = _load_raw()
    raw["ai"] = {
        "strategy": "all" if strategy == "all" else "list",
        "providers": [p for p in (providers or []) if p in AI_PROVIDER_IDS],
        "models": {str(k): str(v) for k, v in (models or {}).items() if str(v).strip()},
    }
    _write(raw)


def save_ai_model(provider: str, model: str) -> None:
    pref = load_ai_pref()
    if model.strip():
        pref["models"][provider] = model.strip()
    else:
        pref["models"].pop(provider, None)
    save_ai_pref(pref["strategy"], pref["providers"], pref["models"])


def _write(data: dict) -> None:
    KEY_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(KEY_FILE, 0o600)
    except Exception:
        pass