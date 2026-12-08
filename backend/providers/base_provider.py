from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Iterator, List, Optional


class ProviderError(RuntimeError):
    """Base exception for AI provider failures."""


class ProviderTimeoutError(ProviderError):
    """Raised when the AI provider exceeds its allocated execution timeout."""


class ProviderRateLimitError(ProviderError):
    """Raised when the AI provider rejects a request due to rate limiting or exhausted quota."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: Optional[int] = None,
        is_daily_quota: bool = False,
    ):
        super().__init__(message)
        self.retry_after = retry_after
        self.is_daily_quota = is_daily_quota


class ProviderUnavailableError(ProviderError):
    """Raised when the AI provider is temporarily unreachable or returns 5xx."""


class BaseProvider(ABC):
    """Abstract contract for all AI providers used by the study assistant."""

    @abstractmethod
    def generate(
        self,
        messages: List[Dict[str, Any]],
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> str:
        """Generate a complete response for the provided message list."""

    @abstractmethod
    def generate_stream(
        self,
        messages: List[Dict[str, Any]],
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> Iterator[str]:
        """Stream a response token-by-token for the provided message list."""
