from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import os
from dataclasses import dataclass
from typing import Optional

from flask import Request, jsonify, request

from config import IS_VERCEL, RATE_LIMIT_FAIL_OPEN, TRUST_PROXY_HEADERS
from supabase_client import get_supabase_client

LOGGER = logging.getLogger(__name__)


class RateLimitStorageUnavailableError(RuntimeError):
    """Raised when persistent rate-limit storage is unavailable and fail-open is disabled."""


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    current_count: int
    retry_after: int


def _parse_ip(raw_value: Optional[str]) -> Optional[str]:
    if not raw_value:
        return None
    candidate = raw_value.split(",", 1)[0].strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def get_client_ip(req: Optional[Request] = None) -> str:
    """
    Extracts the client IP safely without trusting arbitrary forwarding headers.

    - On Vercel (`VERCEL` env set), prefers `x-vercel-forwarded-for` (or `x-real-ip`)
      populated by Vercel's edge proxy before falling back to `remote_addr`.
    - Outside Vercel, uses `remote_addr` unless `TRUST_PROXY_HEADERS=true` is explicitly set.
    """
    active_req = req or request

    if IS_VERCEL:
        for header_name in ("x-vercel-forwarded-for", "x-real-ip"):
            parsed = _parse_ip(active_req.headers.get(header_name))
            if parsed:
                return parsed
    elif TRUST_PROXY_HEADERS:
        for header_name in ("x-real-ip", "x-forwarded-for"):
            parsed = _parse_ip(active_req.headers.get(header_name))
            if parsed:
                return parsed

    parsed_remote = _parse_ip(active_req.remote_addr)
    return parsed_remote or "unknown"


def _hash_secret() -> bytes:
    secret = (
        os.getenv("RATE_LIMIT_HASH_SECRET", "").strip()
        or os.getenv("JWT_SECRET_KEY", "").strip()
        or os.getenv("SUPABASE_KEY", "").strip()
        or "ai-study-assistant-rate-limit-domain"
    )
    return secret.encode("utf-8")


def hash_rate_limit_identifier(scope: str, identifier: str) -> str:
    """Returns a privacy-preserving HMAC-SHA256 bucket key for rate limiting."""
    normalized = f"{scope}:{identifier}".encode("utf-8")
    digest = hmac.new(_hash_secret(), normalized, hashlib.sha256).hexdigest()
    return f"{scope}:{digest}"


def check_rate_limit(
    scope: str,
    identifier: str,
    max_attempts: int,
    window_seconds: int,
    *,
    increment: bool = True,
) -> RateLimitResult:
    """
    Atomically checks (and optionally increments) a persistent PostgreSQL rate-limit bucket.
    Fails closed by default when rate-limit storage is unavailable.
    """
    if max_attempts <= 0 or window_seconds <= 0:
        return RateLimitResult(allowed=True, current_count=0, retry_after=0)

    bucket_key = hash_rate_limit_identifier(scope, identifier)

    try:
        sb = get_supabase_client()
        response = sb.rpc(
            "consume_rate_limit",
            {
                "p_bucket_key": bucket_key,
                "p_scope": scope,
                "p_max_attempts": int(max_attempts),
                "p_window_seconds": int(window_seconds),
                "p_increment": bool(increment),
            },
        ).execute()
        rows = list(response.data or [])
        if not rows:
            raise RuntimeError("Empty rate-limit RPC response.")
        row = rows[0]
        return RateLimitResult(
            allowed=bool(row.get("allowed", True)),
            current_count=int(row.get("current_count") or 0),
            retry_after=max(0, int(row.get("retry_after_seconds") or 0)),
        )
    except Exception as exc:
        LOGGER.warning("Rate-limit storage check failed scope=%s: %s", scope, type(exc).__name__)
        if RATE_LIMIT_FAIL_OPEN:
            return RateLimitResult(allowed=True, current_count=0, retry_after=0)
        raise RateLimitStorageUnavailableError(
            "Rate-limiting service is temporarily unavailable. Please try again shortly."
        ) from exc


def reset_rate_limit(scope: str, identifier: str) -> None:
    """Clears a rate-limit bucket (e.g., failed login counter after successful login)."""
    bucket_key = hash_rate_limit_identifier(scope, identifier)
    try:
        sb = get_supabase_client()
        sb.rpc("reset_rate_limit", {"p_bucket_key": bucket_key}).execute()
    except Exception as exc:
        LOGGER.warning("Rate-limit reset failed scope=%s: %s", scope, type(exc).__name__)


def rate_limit_exceeded_response(message: str, retry_after: int):
    """Builds a standard HTTP 429 JSON response with Retry-After header."""
    wait_seconds = max(1, int(retry_after or 1))
    response = jsonify({
        "success": False,
        "error": message,
        "retry_after": wait_seconds,
    })
    response.status_code = 429
    response.headers["Retry-After"] = str(wait_seconds)
    return response
