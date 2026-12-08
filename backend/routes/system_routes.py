import logging

from flask import Blueprint, g, jsonify

from auth import login_required
from memory import clear_memory

LOGGER = logging.getLogger(__name__)

system_bp = Blueprint("system", __name__)


@system_bp.route("/", methods=["GET"])
def home():
    return jsonify({
        "success": True,
        "message": "AI Study Assistant Backend Running",
    })


@system_bp.route("/health", methods=["GET"])
def health():
    return jsonify({
        "success": True,
        "status": "healthy",
    })


@system_bp.route("/reset", methods=["POST"])
@login_required
def reset():
    try:
        clear_memory(user_id=g.user_id)
        return jsonify({
            "success": True,
            "message": "Conversation history cleared.",
        })
    except Exception:
        LOGGER.exception("Conversation reset failed for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to clear conversation history."}), 500
