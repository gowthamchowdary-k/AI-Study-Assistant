from __future__ import annotations

import logging
import math
import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from config import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    GEMINI_GENERATION_RETRY_ATTEMPTS,
    GEMINI_GENERATION_TIMEOUT_MS,
    GEMINI_MODEL,
)
from providers.base_provider import (
    BaseProvider,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

LOGGER = logging.getLogger(__name__)

_RETRY_DELAY_RE = re.compile(
    r"(?:retry\s+(?:in|after)|retrydelay['\":\s]+)\s*([0-9]+(?:\.[0-9]+)?)\s*s?",
    re.IGNORECASE,
)

_DAILY_QUOTA_MARKERS = (
    "perday",
    "per_day",
    "requestsperday",
    "requests_per_day",
    "generaterequestsperday",
    "generate_requests_per_model_per_day",
    "daily quota",
    "daily limit",
    "limit: 0",
)


def parse_retry_delay_seconds(exc: Exception) -> Optional[float]:
    """Extracts a suggested retry delay (in seconds) from provider error text/details."""
    parts = [str(exc)]
    for attr in ("details", "response_json", "message"):
        val = getattr(exc, attr, None)
        if val is not None:
            parts.append(str(val))
    combined = " ".join(parts)

    match = _RETRY_DELAY_RE.search(combined)
    if not match:
        return None
    try:
        delay = float(match.group(1))
        return delay if delay > 0 else None
    except ValueError:
        return None


def is_daily_quota_exhausted(exc: Exception) -> bool:
    """Detects non-retryable daily quota exhaustion vs short-term rate limits."""
    parts = [str(exc)]
    for attr in ("details", "response_json", "message"):
        val = getattr(exc, attr, None)
        if val is not None:
            parts.append(str(val))
    combined = " ".join(parts).lower()
    return any(marker in combined for marker in _DAILY_QUOTA_MARKERS)


def is_rate_limit_exception(exc: Exception) -> bool:
    if isinstance(exc, ProviderRateLimitError):
        return True
    if isinstance(exc, genai_errors.APIError) and getattr(exc, "code", None) == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "quota" in msg or "resource_exhausted" in msg


def is_transient_provider_exception(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, TimeoutError, httpx.ConnectError)):
        return True
    if isinstance(exc, genai_errors.APIError):
        return getattr(exc, "code", None) in (408, 500, 502, 503, 504)
    return False


def compute_retry_wait(
    exc: Exception,
    remaining_budget: float,
    *,
    min_post_retry_budget: float = 8.0,
    max_retry_wait: float = 4.0,
) -> Optional[float]:
    """
    Determines whether a retry is safe and returns the sleep duration,
    or None if the error is non-retryable (e.g., daily quota exhausted) or does not fit the budget.
    """
    if is_rate_limit_exception(exc):
        if is_daily_quota_exhausted(exc):
            return None
        suggested = parse_retry_delay_seconds(exc)
        wait_s = 0.5 if suggested is None else suggested
        if wait_s > max_retry_wait:
            return None
        if remaining_budget - wait_s < min_post_retry_budget:
            return None
        return wait_s

    if is_transient_provider_exception(exc):
        wait_s = 0.5
        if remaining_budget - wait_s < min_post_retry_budget:
            return None
        return wait_s

    return None


def map_gemini_rate_limit_error(exc: Exception, default_prefix: str = "AI provider") -> ProviderRateLimitError:
    daily = is_daily_quota_exhausted(exc)
    suggested = parse_retry_delay_seconds(exc)
    retry_after = max(1, math.ceil(suggested)) if suggested else (3600 if daily else 30)
    if daily:
        return ProviderRateLimitError(
            f"{default_prefix} daily quota exhausted. Please try again later.",
            retry_after=retry_after,
            is_daily_quota=True,
        )
    return ProviderRateLimitError(
        f"{default_prefix} rate limit reached. Please wait a moment and try again.",
        retry_after=retry_after,
        is_daily_quota=False,
    )


class GeminiProvider(BaseProvider):
    """Gemini provider using google-genai SDK with explicit timeouts, single-layer retries, and AFC disabled."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        if not api_key:
            raise ValueError("GEMINI_API_KEY not found. Check your environment configuration.")

        self.model = model or GEMINI_MODEL
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=GEMINI_GENERATION_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _split_messages(
        self, messages: List[Dict[str, Any]]
    ) -> Tuple[Optional[str], List[types.Content]]:
        system_parts: List[str] = []
        contents: List[types.Content] = []

        for message in messages:
            role = str(message.get("role", "user")).lower()
            text = str(message.get("content", "")).strip()
            if not text:
                continue

            if role == "system":
                system_parts.append(text)
            elif role == "assistant":
                contents.append(
                    types.Content(role="model", parts=[types.Part.from_text(text=text)])
                )
            else:
                contents.append(
                    types.Content(role="user", parts=[types.Part.from_text(text=text)])
                )

        if not contents:
            contents.append(
                types.Content(role="user", parts=[types.Part.from_text(text="Hello")])
            )

        system_instruction = "\n\n".join(system_parts) if system_parts else None
        return system_instruction, contents

    def _build_config(
        self,
        system_instruction: Optional[str],
        max_output_tokens: Optional[int],
        timeout_seconds: Optional[float],
    ) -> types.GenerateContentConfig:
        if timeout_seconds is not None:
            per_attempt_ms = max(
                5000,
                min(GEMINI_GENERATION_TIMEOUT_MS, int(max(1.0, timeout_seconds - 0.5) * 1000)),
            )
        else:
            per_attempt_ms = GEMINI_GENERATION_TIMEOUT_MS

        # Keep SDK internal retries at 1 so retries are strictly single-layer & quota-aware
        return types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            http_options=types.HttpOptions(
                timeout=per_attempt_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _map_exception(self, exc: Exception) -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc

        if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
            return ProviderTimeoutError("AI provider timed out while generating a response.")

        if isinstance(exc, httpx.ConnectError):
            return ProviderUnavailableError("Unable to reach AI provider.")

        if is_rate_limit_exception(exc):
            return map_gemini_rate_limit_error(exc, default_prefix="AI provider")

        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            if code in (408, 504):
                return ProviderTimeoutError("AI provider timed out while generating a response.")
            if code in (500, 502, 503):
                return ProviderUnavailableError(
                    "AI service is temporarily unavailable. Please try again shortly."
                )
            return ProviderError("AI provider returned an error while generating a response.")

        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg or "deadline" in msg:
            return ProviderTimeoutError("AI provider timed out while generating a response.")
        if "503" in msg or "unavailable" in msg or "connection" in msg:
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
        system_instruction, contents = self._split_messages(messages)
        max_attempts = max(1, min(GEMINI_GENERATION_RETRY_ATTEMPTS, 2))
        budget = float(timeout_seconds) if timeout_seconds is not None else (GEMINI_GENERATION_TIMEOUT_MS / 1000.0)
        start = time.monotonic()

        for attempt in range(max_attempts):
            remaining = budget - (time.monotonic() - start)
            if remaining <= 1.0:
                raise ProviderTimeoutError("AI provider exceeded execution budget.")

            config = self._build_config(system_instruction, max_output_tokens, remaining)
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                )
                text = getattr(response, "text", None)
                return str(text) if text is not None else ""
            except Exception as exc:
                LOGGER.warning("Gemini generation failed: type=%s code=%s status=%s", type(exc).__name__, getattr(exc, "code", None), getattr(exc, "status", None))
                if attempt + 1 < max_attempts:
                    remaining_after = budget - (time.monotonic() - start)
                    wait_s = compute_retry_wait(exc, remaining_after)
                    if wait_s is not None:
                        time.sleep(wait_s)
                        continue
                raise self._map_exception(exc) from exc

        raise ProviderError("AI generation failed. Please try again.")

    def generate_stream(
        self,
        messages: List[Dict[str, Any]],
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> Iterator[str]:
        system_instruction, contents = self._split_messages(messages)
        config = self._build_config(system_instruction, max_output_tokens, timeout_seconds)

        try:
            stream = self.client.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )
            for chunk in stream:
                text = getattr(chunk, "text", None)
                if text:
                    yield text
        except Exception as exc:
            LOGGER.warning("Gemini streaming failed: %s", type(exc).__name__)
            raise self._map_exception(exc) from exc
