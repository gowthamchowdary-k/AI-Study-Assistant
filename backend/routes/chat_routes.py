import logging
from threading import Lock

from flask import Blueprint, g, jsonify, request

from auth import login_required
from config import CHAT_RATE_LIMIT_MAX_REQUESTS, CHAT_RATE_LIMIT_WINDOW_SECONDS
from memory import get_history
from providers.base_provider import (
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from rate_limiter import (
    RateLimitStorageUnavailableError,
    check_rate_limit,
    rate_limit_exceeded_response,
)
from services.chat_service import process_chat

LOGGER = logging.getLogger(__name__)

chat_bp = Blueprint("chat", __name__)

_in_flight_lock = Lock()
_in_flight_requests: set[tuple[int, str, str | None]] = set()


@chat_bp.route("/chat", methods=["POST"])
@login_required
def chat():
    """Handles authenticated RAG and general-knowledge chat queries with safe error mapping."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Invalid request body."}), 400

    question = str(data.get("question") or "").strip()
    action_id = data.get("action_id") or data.get("action") or None

    if not question:
        return jsonify({"success": False, "error": "Question cannot be empty."}), 400

    try:
        user_limit = check_rate_limit(
            "chat_user",
            str(int(g.user_id)),
            CHAT_RATE_LIMIT_MAX_REQUESTS,
            CHAT_RATE_LIMIT_WINDOW_SECONDS,
            increment=True,
        )
    except RateLimitStorageUnavailableError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    if not user_limit.allowed:
        return rate_limit_exceeded_response(
            "Too many chat requests. Please wait a moment and try again.",
            user_limit.retry_after,
        )

    dedup_key = (int(g.user_id), " ".join(question.lower().split()), action_id)
    with _in_flight_lock:
        if dedup_key in _in_flight_requests:
            return jsonify({
                "success": False,
                "error": "This question is already being processed. Please wait a moment.",
            }), 429
        _in_flight_requests.add(dedup_key)

    try:
        result = process_chat(question, action_id=action_id, user_id=g.user_id)
        LOGGER.info(
            "Chat completed user=%s action=%s chunks=%s source=%s",
            g.user_id,
            result.get("action"),
            result.get("chunksRetrieved", 0),
            result.get("answerSource", "unknown"),
        )
        payload = {k: v for k, v in result.items() if k != "prompt"}
        return jsonify({"success": True, **payload})

    except ValueError as exc:
        LOGGER.warning("Chat validation error user=%s: %s", g.user_id, type(exc).__name__)
        return jsonify({"success": False, "error": str(exc)}), 400
    except ProviderRateLimitError as exc:
        LOGGER.warning("Chat rate limit user=%s", g.user_id)
        if exc.retry_after:
            return rate_limit_exceeded_response(str(exc), exc.retry_after)
        return jsonify({"success": False, "error": str(exc)}), 429
    except ProviderTimeoutError as exc:
        LOGGER.warning("Chat provider timeout user=%s", g.user_id)
        return jsonify({"success": False, "error": str(exc)}), 504
    except ProviderUnavailableError as exc:
        LOGGER.warning("Chat provider unavailable user=%s", g.user_id)
        return jsonify({"success": False, "error": str(exc)}), 503
    except ProviderError as exc:
        LOGGER.warning("Chat provider error user=%s", g.user_id)
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        LOGGER.exception("Chat processing failed unexpectedly user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to process chat request."}), 500
    finally:
        with _in_flight_lock:
            _in_flight_requests.discard(dedup_key)


@chat_bp.route("/history", methods=["GET"])
@login_required
def history():
    """Returns persisted conversation history for the authenticated user."""
    try:
        messages = get_history(user_id=g.user_id)
        return jsonify({
            "success": True,
            "messages": messages,
        })
    except Exception:
        LOGGER.exception("History retrieval failed user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to load history."}), 500
