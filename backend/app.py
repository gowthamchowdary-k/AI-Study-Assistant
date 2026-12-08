import logging
import os

from flask import Flask, jsonify
from flask_cors import CORS

from config import ALLOWED_ORIGINS, IS_PRODUCTION
from routes.auth_routes import auth_bp
from routes.chat_routes import chat_bp
from routes.document_routes import document_bp
from routes.system_routes import system_bp
from routes.upload_routes import upload_bp


def _configure_logging() -> None:
    level = logging.INFO if IS_PRODUCTION else logging.DEBUG
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    # Suppress overly verbose HTTP/SDK debug logging that could include payloads
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("hpack").setLevel(logging.WARNING)


def create_app() -> Flask:
    _configure_logging()

    app = Flask(__name__)
    app.config["DEBUG"] = False
    app.config["TESTING"] = False
    # Limit Flask API request bodies (PDFs are uploaded directly to Supabase Storage)
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

    if ALLOWED_ORIGINS:
        CORS(
            app,
            resources={r"/api/*": {"origins": ALLOWED_ORIGINS}},
            allow_headers=["Content-Type", "Authorization"],
            methods=["GET", "POST", "DELETE", "OPTIONS"],
        )

    # All API endpoints are mounted under /api for same-origin Vercel routing
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(chat_bp, url_prefix="/api")
    app.register_blueprint(upload_bp, url_prefix="/api")
    app.register_blueprint(document_bp, url_prefix="/api")
    app.register_blueprint(system_bp, url_prefix="/api")

    @app.errorhandler(400)
    def handle_bad_request(_err):
        return jsonify({"success": False, "error": "Bad request."}), 400

    @app.errorhandler(404)
    def handle_not_found(_err):
        return jsonify({"success": False, "error": "Endpoint not found."}), 404

    @app.errorhandler(413)
    def handle_payload_too_large(_err):
        return jsonify({
            "success": False,
            "error": "Request body too large. Upload PDFs directly using signed storage URLs.",
        }), 413

    @app.errorhandler(405)
    def handle_method_not_allowed(_err):
        return jsonify({"success": False, "error": "Method not allowed."}), 405

    @app.errorhandler(500)
    def handle_internal_error(_err):
        return jsonify({"success": False, "error": "An internal server error occurred."}), 500

    return app


app = create_app()


if __name__ == "__main__":
    dev_debug = not IS_PRODUCTION and os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=dev_debug,
    )
