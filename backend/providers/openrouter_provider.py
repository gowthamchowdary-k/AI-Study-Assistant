from __future__ import annotations

import logging
from typing import Any, Dict, Iterator, List, Optional

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from config import DEFAULT_MAX_OUTPUT_TOKENS
from providers.base_provider import (
    BaseProvider,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

LOGGER = logging.getLogger(__name__)


class OpenRouterProvider(BaseProvider):
    """OpenRouter-backed provider using the OpenAI-compatible SDK with bounded timeouts."""

    def __init__(self, api_key: str | None = None, model: str = "openrouter/free"):
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY not found. Check your environment configuration.")

        self.model = model
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=25.0,
            max_retries=1,
        )

    def _map_exception(self, exc: Exception) -> ProviderError:
        if isinstance(exc, RateLimitError):
            return ProviderRateLimitError(
                "AI provider rate limit reached. Please wait a moment and try again."
            )
        if isinstance(exc, APITimeoutError):
            return ProviderTimeoutError("AI provider timed out while generating a response.")
        if isinstance(exc, APIConnectionError):
            return ProviderUnavailableError("Unable to reach AI provider.")
        if isinstance(exc, APIStatusError) and exc.status_code >= 500:
            return ProviderUnavailableError(
                "AI service is temporarily unavailable. Please try again shortly."
            )
        return ProviderError("AI generation failed. Please try again.")

    def generate(
        self,
        messages: List[Dict[str, Any]],
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> str:
        try:
            kwargs: Dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "max_tokens": max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS,
            }
            if timeout_seconds is not None:
                kwargs["timeout"] = max(5.0, float(timeout_seconds))

            response = self.client.chat.completions.create(**kwargs)
            return response.choices[0].message.content or ""
        except Exception as exc:
            LOGGER.warning("OpenRouter generation failed: %s", type(exc).__name__)
            raise self._map_exception(exc) from exc

    def generate_stream(
        self,
        messages: List[Dict[str, Any]],
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> Iterator[str]:
        try:
            kwargs: Dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "stream": True,
                "max_tokens": max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS,
            }
            if timeout_seconds is not None:
                kwargs["timeout"] = max(5.0, float(timeout_seconds))

            stream = self.client.chat.completions.create(**kwargs)
            for chunk in stream:
                if (
                    chunk.choices
                    and chunk.choices[0].delta
                    and chunk.choices[0].delta.content
                ):
                    yield chunk.choices[0].delta.content
        except Exception as exc:
            LOGGER.warning("OpenRouter streaming failed: %s", type(exc).__name__)
            raise self._map_exception(exc) from exc
