import logging

from flask import Blueprint, g, jsonify, request

from auth import login_required
from config import UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS, UPLOAD_INIT_RATE_LIMIT_WINDOW_SECONDS
from database import SingleDocumentConflictError
from providers.base_provider import ProviderRateLimitError, ProviderTimeoutError
from rate_limiter import (
    RateLimitStorageUnavailableError,
    check_rate_limit,
    rate_limit_exceeded_response,
)
from services.upload_service import (
    abort_signed_upload,
    complete_signed_upload,
    init_signed_upload,
)

LOGGER = logging.getLogger(__name__)

upload_bp = Blueprint("upload", __name__)


@upload_bp.route("/upload/init", methods=["POST"])
@login_required
def upload_init():
    """
    Validates PDF upload metadata, enforces the single-PDF-per-user rule,
    and returns an authenticated signed direct-to-storage upload URL.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Request body must be JSON."}), 400

    try:
        user_limit = check_rate_limit(
            "upload_init_user",
            str(int(g.user_id)),
            UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS,
            UPLOAD_INIT_RATE_LIMIT_WINDOW_SECONDS,
            increment=True,
        )
    except RateLimitStorageUnavailableError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    if not user_limit.allowed:
        return rate_limit_exceeded_response(
            "Too many upload requests. Please wait a moment and try again.",
            user_limit.retry_after,
        )

    filename = str(data.get("filename") or "").strip()
    file_size = data.get("file_size")
    mime_type = data.get("mime_type")

    try:
        result = init_signed_upload(
            user_id=g.user_id,
            filename=filename,
            file_size=file_size,
            mime_type=mime_type,
        )
        return jsonify({"success": True, **result}), 200
    except SingleDocumentConflictError as exc:
        return jsonify({"success": False, "error": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        LOGGER.exception("Signed upload init failed for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to initialize PDF upload."}), 500


@upload_bp.route("/upload/complete", methods=["POST"])
@login_required
def upload_complete():
    """
    Verifies a PDF uploaded directly to Supabase Storage, validates its signature
    and extractable text, stages chunks, and runs the initial indexing batch.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Request body must be JSON."}), 400

    filename = str(data.get("filename") or "").strip()
    if not filename:
        return jsonify({"success": False, "error": "Filename is required."}), 400

    try:
        doc = complete_signed_upload(user_id=g.user_id, filename=filename)
        return jsonify({
            "success": True,
            "message": (
                "Document uploaded and indexed successfully."
                if doc.get("status") == "Indexed"
                else "Document uploaded. Indexing in progress."
            ),
            "document": doc,
        }), 200
    except FileNotFoundError as exc:
        return jsonify({"success": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"success": False, "error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except ProviderRateLimitError as exc:
        if exc.retry_after:
            return rate_limit_exceeded_response(str(exc), exc.retry_after)
        return jsonify({"success": False, "error": str(exc)}), 429
    except ProviderTimeoutError as exc:
        return jsonify({"success": False, "error": str(exc)}), 504
    except RuntimeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        LOGGER.exception("Upload completion failed for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to process uploaded PDF."}), 500


@upload_bp.route("/upload/abort", methods=["POST"])
@login_required
def upload_abort():
    """Cleans up a failed or abandoned direct-to-storage upload."""
    data = request.get_json(silent=True) or {}
    filename = str(data.get("filename") or "").strip()
    if not filename:
        return jsonify({"success": False, "error": "Filename is required."}), 400

    try:
        abort_signed_upload(user_id=g.user_id, filename=filename)
        return jsonify({"success": True, "message": "Upload cleaned up."}), 200
    except PermissionError as exc:
        return jsonify({"success": False, "error": str(exc)}), 403
    except RuntimeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        LOGGER.exception("Upload abort failed for user=%s", g.user_id)
        return jsonify({"success": False, "error": "Unable to abort upload."}), 500


@upload_bp.route("/upload", methods=["POST"])
@login_required
def legacy_upload_blocked():
    """
    Rejects direct multipart PDF uploads through serverless functions to enforce
    signed direct-to-storage uploads and stay within Vercel body size limits.
    """
    return jsonify({
        "success": False,
        "error": "Direct server upload is disabled. Use signed storage upload (/api/upload/init).",
    }), 400
