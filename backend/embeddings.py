from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

import httpx
import numpy as np
from google.genai import errors as genai_errors
from google.genai import types

from config import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    GEMINI_API_KEY,
    GEMINI_EMBEDDING_RETRY_ATTEMPTS,
    GEMINI_EMBEDDING_TIMEOUT_MS,
    GEMINI_INDEX_EMBEDDING_TIMEOUT_MS,
)
from pdf_reader import get_genai_client
from providers.base_provider import (
    ProviderError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from providers.gemini_provider import (
    compute_retry_wait,
    is_rate_limit_exception,
    map_gemini_rate_limit_error,
)

LOGGER = logging.getLogger(__name__)


def _validate_embedding_dimension(values: List[float]) -> List[float]:
    if len(values) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Unexpected embedding dimension {len(values)}; expected {EMBEDDING_DIMENSIONS}."
        )
    return [float(v) for v in values]


def _map_embedding_exception(exc: Exception) -> ProviderError:
    if isinstance(exc, ProviderError):
        return exc
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return ProviderTimeoutError("Embedding service timed out.")
    if isinstance(exc, httpx.ConnectError):
        return ProviderUnavailableError("Unable to reach embedding service.")
    if is_rate_limit_exception(exc):
        return map_gemini_rate_limit_error(exc, default_prefix="Embedding")
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        if code in (408, 504):
            return ProviderTimeoutError("Embedding service timed out.")
        if code in (500, 502, 503):
            return ProviderUnavailableError("Embedding service temporarily unavailable.")
    msg = str(exc).lower()
    if "timeout" in msg or "timed out" in msg:
        return ProviderTimeoutError("Embedding service timed out.")
    return ProviderUnavailableError("Failed to generate query embedding.")


def embed_text(text: str, timeout_seconds: Optional[float] = None) -> List[float]:
    """
    Generate a 3072-dimension embedding vector for a single query string
    using gemini-embedding-001 with single-layer bounded timeout and quota-aware retries.
    """
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is not set. Check your environment variables.")

    budget = (
        max(3.0, min(GEMINI_EMBEDDING_TIMEOUT_MS / 1000.0, float(timeout_seconds)))
        if timeout_seconds is not None
        else (GEMINI_EMBEDDING_TIMEOUT_MS / 1000.0)
    )
    max_attempts = max(1, min(GEMINI_EMBEDDING_RETRY_ATTEMPTS, 2))
    start = time.monotonic()
    client = get_genai_client()

    for attempt in range(max_attempts):
        remaining = budget - (time.monotonic() - start)
        if remaining <= 1.0:
            raise ProviderTimeoutError("Embedding service exceeded execution budget.")

        timeout_ms = max(3000, int(remaining * 1000))
        try:
            response = client.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=text,
                config=types.EmbedContentConfig(
                    http_options=types.HttpOptions(
                        timeout=timeout_ms,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                ),
            )
            return _validate_embedding_dimension(response.embeddings[0].values)
        except Exception as exc:
            LOGGER.warning("Query embedding failed: %s", type(exc).__name__)
            if attempt + 1 < max_attempts:
                remaining_after = budget - (time.monotonic() - start)
                wait_s = compute_retry_wait(
                    exc,
                    remaining_after,
                    min_post_retry_budget=3.0,
                    max_retry_wait=2.5,
                )
                if wait_s is not None:
                    time.sleep(wait_s)
                    continue
            raise _map_embedding_exception(exc) from exc

    raise ProviderUnavailableError("Failed to generate query embedding.")


def create_embeddings(
    chunks: List[Dict[str, Any]],
    timeout_seconds: Optional[float] = None,
) -> np.ndarray:
    """
    Creates 3072-dimension embeddings for text chunks using gemini-embedding-001.
    Processes in bounded sub-batches of up to 100 texts per API call with quota-aware retries.
    """
    if not chunks:
        raise ValueError("No text chunks found to embed.")

    texts = [
        chunk["text"].strip()
        for chunk in chunks
        if chunk.get("text", "").strip()
    ]

    if not texts:
        raise ValueError("All extracted chunks are empty.")

    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is not set. Check your environment variables.")

    client = get_genai_client()
    embeddings_list: List[List[float]] = []

    budget = (
        max(5.0, float(timeout_seconds))
        if timeout_seconds is not None
        else (GEMINI_INDEX_EMBEDDING_TIMEOUT_MS / 1000.0)
    )
    start = time.monotonic()
    max_attempts = 2
    api_batch_size = 100

    for sub_start in range(0, len(texts), api_batch_size):
        batch_texts = texts[sub_start : sub_start + api_batch_size]
        response = None

        for attempt in range(max_attempts):
            remaining = budget - (time.monotonic() - start)
            if remaining <= 2.0:
                raise ProviderTimeoutError("Batch embedding exceeded execution budget.")

            timeout_ms = max(5000, min(GEMINI_INDEX_EMBEDDING_TIMEOUT_MS, int(remaining * 1000)))
            try:
                response = client.models.embed_content(
                    model=EMBEDDING_MODEL,
                    contents=batch_texts,
                    config=types.EmbedContentConfig(
                        http_options=types.HttpOptions(
                            timeout=timeout_ms,
                            retry_options=types.HttpRetryOptions(attempts=1),
                        ),
                    ),
                )
                break
            except Exception as exc:
                LOGGER.warning("Batch embedding failed: %s", type(exc).__name__)
                if attempt + 1 < max_attempts:
                    remaining_after = budget - (time.monotonic() - start)
                    wait_s = compute_retry_wait(
                        exc,
                        remaining_after,
                        min_post_retry_budget=5.0,
                        max_retry_wait=3.0,
                    )
                    if wait_s is not None:
                        time.sleep(wait_s)
                        continue
                raise _map_embedding_exception(exc) from exc

        if response is None:
            raise ProviderUnavailableError("Batch embedding returned no response.")

        for emb in response.embeddings:
            embeddings_list.append(_validate_embedding_dimension(emb.values))

    embeddings = np.asarray(embeddings_list, dtype=np.float32)

    if embeddings.ndim != 2 or embeddings.shape[1] != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Expected 2D embedding array with width {EMBEDDING_DIMENSIONS}, got shape {embeddings.shape}"
        )

    return embeddings
