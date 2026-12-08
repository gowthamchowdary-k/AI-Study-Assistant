import logging

from flask import Blueprint, g, jsonify

from auth import login_required
from config import INDEX_RATE_LIMIT_MAX_REQUESTS, INDEX_RATE_LIMIT_WINDOW_SECONDS
from providers.base_provider import ProviderRateLimitError
from rate_limiter import (
    RateLimitStorageUnavailableError,
    check_rate_limit,
    rate_limit_exceeded_response,
)
from services.document_service import delete_document, list_documents
from services.rag_service import process_indexing_batch

LOGGER = logging.getLogger(__name__)

document_bp = Blueprint("documents", __name__)


@document_bp.route("/documents", methods=["GET"])
@login_required
def get_documents():
    """Returns all uploaded documents for the authenticated user."""
    try:
        documents = list_documents(user_id=g.user_id)
        return jsonify({
            "success": True,
            "count": len(documents),
            "documents": documents,
        })
    except Exception:
        LOGGER.exception("Failed to list documents for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to load documents."}), 500


@document_bp.route("/documents/<path:filename>/index", methods=["POST"])
@login_required
def index_document(filename):
    """
    Executes one bounded, idempotent, resumable indexing batch for a user-owned document.
    """
    try:
        user_limit = check_rate_limit(
            "index_user",
            str(int(g.user_id)),
            INDEX_RATE_LIMIT_MAX_REQUESTS,
            INDEX_RATE_LIMIT_WINDOW_SECONDS,
            increment=True,
        )
    except RateLimitStorageUnavailableError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    if not user_limit.allowed:
        return rate_limit_exceeded_response(
            "Too many indexing requests. Please wait a moment and try again.",
            user_limit.retry_after,
        )

    try:
        doc = process_indexing_batch(user_id=g.user_id, filename=filename)
        return jsonify({
            "success": True,
            "document": doc,
        }), 200
    except FileNotFoundError as exc:
        return jsonify({"success": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except ProviderRateLimitError as exc:
        if exc.retry_after:
            return rate_limit_exceeded_response(str(exc), exc.retry_after)
        return jsonify({"success": False, "error": str(exc)}), 429
    except RuntimeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        LOGGER.exception("Indexing batch error for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to index document."}), 500


@document_bp.route("/documents/<path:filename>", methods=["DELETE"])
@login_required
def remove_document(filename):
    """Deletes a user-owned document, its storage file, chunks, and active context."""
    try:
        deleted_file = delete_document(filename, user_id=g.user_id)
        return jsonify({
            "success": True,
            "message": f"{deleted_file} deleted successfully.",
        })
    except FileNotFoundError as exc:
        return jsonify({"success": False, "error": str(exc)}), 404
    except RuntimeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        LOGGER.exception("Document deletion failed for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to delete document."}), 500
