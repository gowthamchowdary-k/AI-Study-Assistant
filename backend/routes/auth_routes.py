import logging
import re

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from auth import generate_token, login_required
from config import (
    AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS,
    AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS,
    AUTH_LOGIN_IP_MAX_ATTEMPTS,
    AUTH_LOGIN_IP_WINDOW_SECONDS,
    AUTH_REGISTER_IP_MAX_ATTEMPTS,
    AUTH_REGISTER_IP_WINDOW_SECONDS,
    MAX_EMAIL_LENGTH,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
)
from database import (
    DuplicateRecordError,
    create_user,
    get_user_by_email,
    get_user_by_id,
)
from rate_limiter import (
    RateLimitStorageUnavailableError,
    check_rate_limit,
    get_client_ip,
    rate_limit_exceeded_response,
    reset_rate_limit,
)

LOGGER = logging.getLogger(__name__)
EMAIL_REGEX = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$", re.IGNORECASE)

# Pre-computed dummy hash to equalize timing when login email does not exist
_DUMMY_PASSWORD_HASH = generate_password_hash("dummy-timing-equalization-placeholder-secret")

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _validate_email(raw_email: object) -> tuple[str | None, str | None]:
    if not isinstance(raw_email, str):
        return None, "Email must be a valid string."
    if "\x00" in raw_email or any(ord(ch) < 32 for ch in raw_email):
        return None, "Please enter a valid email address."

    email = raw_email.strip().lower()
    if not email:
        return None, "Email and password are required."
    if len(email) > MAX_EMAIL_LENGTH:
        return None, f"Email address must not exceed {MAX_EMAIL_LENGTH} characters."

    local_part = email.split("@", 1)[0] if "@" in email else ""
    if not local_part or len(local_part) > 64 or ".." in email or not EMAIL_REGEX.match(email):
        return None, "Please enter a valid email address."

    return email, None


def _validate_password_input(raw_password: object, *, is_registration: bool) -> tuple[str | None, str | None]:
    if not isinstance(raw_password, str):
        return None, "Password must be a valid string."
    if "\x00" in raw_password:
        return None, "Password contains invalid characters."
    if not raw_password:
        return None, "Email and password are required."
    if len(raw_password) > MAX_PASSWORD_LENGTH:
        return None, f"Password must not exceed {MAX_PASSWORD_LENGTH} characters."
    if is_registration and len(raw_password) < MIN_PASSWORD_LENGTH:
        return None, f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
    return raw_password, None


@auth_bp.route("/register", methods=["POST"])
def register():
    """Registers a new user with strict credential validation and persistent IP rate limiting."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Request body must be JSON."}), 400

    email, email_err = _validate_email(data.get("email"))
    if email_err or not email:
        return jsonify({"success": False, "error": email_err or "Invalid email."}), 400

    password, pwd_err = _validate_password_input(data.get("password"), is_registration=True)
    if pwd_err or not password:
        return jsonify({"success": False, "error": pwd_err or "Invalid password."}), 400

    client_ip = get_client_ip(request)
    try:
        ip_limit = check_rate_limit(
            "register_ip",
            client_ip,
            AUTH_REGISTER_IP_MAX_ATTEMPTS,
            AUTH_REGISTER_IP_WINDOW_SECONDS,
            increment=True,
        )
    except RateLimitStorageUnavailableError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    if not ip_limit.allowed:
        return rate_limit_exceeded_response(
            "Too many registration attempts. Please try again later.",
            ip_limit.retry_after,
        )

    password_hash = generate_password_hash(password)

    try:
        user = create_user(email=email, password_hash=password_hash)
        token = generate_token(user["id"], email=user["email"])
        return jsonify({
            "success": True,
            "message": "User registered successfully.",
            "token": token,
            "user": {
                "id": user["id"],
                "email": user["email"],
            },
        }), 201
    except DuplicateRecordError:
        return jsonify({
            "success": False,
            "error": "A user with this email already exists.",
        }), 409
    except Exception as exc:
        LOGGER.error("User registration failed: %s", type(exc).__name__)
        return jsonify({
            "success": False,
            "error": "An internal error occurred during registration.",
        }), 500


@auth_bp.route("/login", methods=["POST"])
def login():
    """
    Authenticates an existing user with persistent IP/account rate limiting,
    timing equalization, and generic invalid-login responses.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Request body must be JSON."}), 400

    email, email_err = _validate_email(data.get("email"))
    if email_err or not email:
        return jsonify({"success": False, "error": email_err or "Email and password are required."}), 400

    password, pwd_err = _validate_password_input(data.get("password"), is_registration=False)
    if pwd_err or not password:
        return jsonify({"success": False, "error": pwd_err or "Email and password are required."}), 400

    client_ip = get_client_ip(request)
    try:
        ip_limit = check_rate_limit(
            "login_ip",
            client_ip,
            AUTH_LOGIN_IP_MAX_ATTEMPTS,
            AUTH_LOGIN_IP_WINDOW_SECONDS,
            increment=True,
        )
        if not ip_limit.allowed:
            return rate_limit_exceeded_response(
                "Too many login attempts from this network. Please try again later.",
                ip_limit.retry_after,
            )

        acct_limit = check_rate_limit(
            "login_account",
            email,
            AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS,
            AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS,
            increment=False,
        )
        if not acct_limit.allowed:
            return rate_limit_exceeded_response(
                "Too many failed login attempts for this account. Please try again later.",
                acct_limit.retry_after,
            )
    except RateLimitStorageUnavailableError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    try:
        user = get_user_by_email(email)
    except Exception as exc:
        LOGGER.error("Login query failed: %s", type(exc).__name__)
        return jsonify({"success": False, "error": "Authentication failed."}), 500

    if not user:
        # Equalize timing so missing emails do not return noticeably faster than wrong passwords
        check_password_hash(_DUMMY_PASSWORD_HASH, password)
        password_valid = False
    else:
        password_valid = check_password_hash(user["password_hash"], password)

    if not password_valid:
        try:
            fail_limit = check_rate_limit(
                "login_account",
                email,
                AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS,
                AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS,
                increment=True,
            )
            if not fail_limit.allowed:
                return rate_limit_exceeded_response(
                    "Too many failed login attempts for this account. Please try again later.",
                    fail_limit.retry_after,
                )
        except RateLimitStorageUnavailableError as exc:
            return jsonify({"success": False, "error": str(exc)}), 503

        return jsonify({"success": False, "error": "Invalid email or password."}), 401

    reset_rate_limit("login_account", email)

    token = generate_token(user["id"], email=user["email"])
    return jsonify({
        "success": True,
        "message": "Login successful.",
        "token": token,
        "user": {
            "id": user["id"],
            "email": user["email"],
        },
    })


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():
    """Returns the current authenticated user's profile."""
    try:
        user = get_user_by_id(g.user_id)
    except Exception as exc:
        LOGGER.error("Failed to fetch user profile: %s", type(exc).__name__)
        return jsonify({"success": False, "error": "Unable to fetch user profile."}), 500

    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    return jsonify({
        "success": True,
        "user": {
            "id": user["id"],
            "email": user["email"],
            "created_at": user.get("created_at"),
        },
    })
