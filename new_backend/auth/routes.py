from __future__ import annotations

from flask import Blueprint, jsonify, request

from auth import service
from common.auth_context import get_current_user, require_auth


auth_bp = Blueprint("auth_bp", __name__)


def _handle_signup():
    data = request.get_json() or {}
    username = data.get("username") or ""
    email = data.get("email") or ""
    password = data.get("password") or ""
    if not username or not email or not password:
        return jsonify({"error": "Username, email, and password are required"}), 400
    try:
        return jsonify(service.register_user(username, email, password)), 201
    except service.AuthServiceError as exc:
        status_code = 409 if str(exc) == "Username or email already exists" else 400
        return jsonify({"error": str(exc)}), status_code


def _handle_login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400
    try:
        return jsonify(service.login_user(email, password)), 200
    except service.AuthServiceError as exc:
        return jsonify({"error": str(exc)}), 401


@auth_bp.route("/api/signup", methods=["POST"])
def legacy_signup():
    return _handle_signup()


@auth_bp.route("/api/login", methods=["POST"])
def legacy_login():
    response, status_code = _handle_login()
    if status_code == 200:
        payload = response.get_json()
        payload["message"] = "Login successful"
        return jsonify(payload), 200
    return response, status_code


@auth_bp.route("/api/auth/signup", methods=["POST"])
def auth_signup():
    return _handle_signup()


@auth_bp.route("/api/auth/login", methods=["POST"])
def auth_login():
    return _handle_login()


@auth_bp.route("/api/auth/refresh", methods=["POST"])
def auth_refresh():
    data = request.get_json() or {}
    refresh_token = data.get("refresh_token") or ""
    if not refresh_token:
        return jsonify({"error": "Refresh token is required"}), 400
    try:
        return jsonify(service.refresh_session(refresh_token)), 200
    except service.AuthServiceError as exc:
        return jsonify({"error": str(exc)}), 401


@auth_bp.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    data = request.get_json() or {}
    refresh_token = data.get("refresh_token")
    current_user = get_current_user()
    service.logout_session(refresh_token, current_user.email if current_user else None)
    response = jsonify({"success": True})
    response.delete_cookie("qfast_access_token", path="/")
    return response, 200


@auth_bp.route("/api/auth/reset-request", methods=["POST"])
def auth_reset_request():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"error": "A valid email address is required"}), 400
    return jsonify({"error": "Password reset email is not configured for this deployment"}), 501


@auth_bp.route("/api/auth/me", methods=["GET"])
@require_auth
def auth_me():
    current_user = get_current_user()
    return jsonify(
        {
            "user": {
                "id": current_user.id,
                "username": current_user.username,
                "email": current_user.email,
                "status": current_user.status,
                "role": current_user.role,
            },
            "permissions": current_user.permissions.capabilities,
        }
    ), 200


@auth_bp.route("/api/auth/permissions", methods=["GET"])
@require_auth
def auth_permissions():
    current_user = get_current_user()
    return jsonify({"permissions": current_user.permissions.capabilities}), 200
