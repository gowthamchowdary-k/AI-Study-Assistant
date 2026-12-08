from __future__ import annotations

from threading import Lock
from typing import Dict, Tuple

import config
from providers.base_provider import BaseProvider
from providers.gemini_provider import GeminiProvider
from providers.openrouter_provider import OpenRouterProvider

_provider_lock = Lock()
_provider_cache: Dict[Tuple[str, str], BaseProvider] = {}


def get_provider() -> BaseProvider:
    """Return a cached provider instance based on AI_PROVIDER without silently switching providers."""
    provider_name = (config.AI_PROVIDER or "gemini").strip().lower()

    if provider_name == "gemini":
        cache_key = ("gemini", config.GEMINI_MODEL)
        with _provider_lock:
            if cache_key not in _provider_cache:
                _provider_cache[cache_key] = GeminiProvider(
                    api_key=config.GEMINI_API_KEY,
                    model=config.GEMINI_MODEL,
                )
            return _provider_cache[cache_key]

    if provider_name == "openrouter":
        cache_key = ("openrouter", "openrouter/free")
        with _provider_lock:
            if cache_key not in _provider_cache:
                _provider_cache[cache_key] = OpenRouterProvider(
                    api_key=config.OPENROUTER_API_KEY,
                )
            return _provider_cache[cache_key]

    raise ValueError(
        f"Unsupported AI provider '{provider_name}'. Supported providers: gemini, openrouter."
    )


def reset_provider_cache() -> None:
    """Clears cached provider instances (primarily for tests)."""
    with _provider_lock:
        _provider_cache.clear()
