from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Dict

import jwt
from flask import g, jsonify, request

from config import IS_PRODUCTION, JWT_ALGORITHM, JWT_EXPIRATION_HOURS
from database import get_user_by_id

_KNOWN_PLACEHOLDER_SECRETS = {
    "",
    "study-assistant-super-jwt-secret-key-2026",
    "your_jwt_secret_key_here",
    "replace_with_a_secure_random_secret_at_least_32_characters_long",
    "change-me",
    "changeme",
    "secret",
}


def get_jwt_secret() -> str:
    """
    Returns the cryptographic JWT signing secret from environment variables.
    Rejects missing, placeholder, or low-entropy secrets in production.
    """
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY environment variable is not configured.")

    if IS_PRODUCTION and (
        secret.lower() in _KNOWN_PLACEHOLDER_SECRETS
        or len(secret) < 32
        or len(set(secret)) < 8
    ):
        raise RuntimeError(
            "JWT_SECRET_KEY must be a strong, non-default secret (>= 32 chars) in production."
        )

    return secret


def _validate_positive_user_id(value: Any) -> int:
    if value is None or isinstance(value, bool):
        raise ValueError("Invalid user identifier.")
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned.isdigit():
            raise ValueError("Invalid user identifier.")
        uid = int(cleaned)
    elif isinstance(value, int):
        uid = value
    else:
        raise ValueError("Invalid user identifier.")

    if uid <= 0:
        raise ValueError("User identifier must be a positive integer.")
    return uid


def generate_token(user_id: int, email: str | None = None) -> str:
    """Generates a signed, expiring HS256 JWT for the authenticated user."""
    uid = _validate_positive_user_id(user_id)
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": str(uid),
        "iat": now,
        "exp": now + timedelta(hours=JWT_EXPIRATION_HOURS),
    }
    if email:
        payload["email"] = email

    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> int:
    """Validates JWT signature, expiration, and positive integer subject claim."""
    payload = jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "exp", "iat"]},
    )
    sub = payload.get("sub")
    try:
        return _validate_positive_user_id(sub)
    except ValueError as exc:
        raise jwt.InvalidTokenError("Invalid subject claim.") from exc


def login_required(f):
    """
    Requires a valid Bearer JWT in the Authorization header.
    Derives g.user_id exclusively from verified token claims and verifies user existence.
    """

    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"success": False, "error": "Authentication required."}), 401

        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return jsonify({"success": False, "error": "Authentication required."}), 401

        try:
            user_id = decode_token(token)
        except jwt.ExpiredSignatureError:
            return jsonify({"success": False, "error": "Session expired. Please sign in again."}), 401
        except (jwt.InvalidTokenError, ValueError):
            return jsonify({"success": False, "error": "Invalid authentication token."}), 401
        except RuntimeError:
            return jsonify({"success": False, "error": "Authentication service misconfigured."}), 500

        try:
            user = get_user_by_id(user_id)
        except Exception:
            return jsonify({"success": False, "error": "Unable to verify user session."}), 500

        if not user:
            return jsonify({"success": False, "error": "Invalid authentication token."}), 401

        g.user_id = int(user["id"])
        g.current_user = user
        return f(*args, **kwargs)

    return decorated
