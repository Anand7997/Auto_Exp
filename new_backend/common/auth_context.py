from __future__ import annotations

from functools import wraps

from flask import g, jsonify, request

from auth import repository
from common.security import TokenError, decode_token
from common.types import CurrentUser, PermissionSet


def _build_current_user(user: dict) -> CurrentUser:
    permissions = repository.fetch_permissions_for_email(user["email"], user["role"], user["status"])
    return CurrentUser(
        id=user["id"],
        username=user["username"],
        email=user["email"],
        status=user["status"],
        role=user["role"],
        is_active=user["is_active"],
        permissions=PermissionSet(permissions),
    )


def _extract_bearer_token() -> str | None:
    header = request.headers.get("Authorization", "").strip()
    if header and header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip()

    cookie_token = request.cookies.get("qfast_access_token", "").strip()
    if cookie_token:
        return cookie_token

    return None


def init_auth_context(app) -> None:
    @app.before_request
    def resolve_current_user():
        g.current_user = None
        g.auth_error = None

        token = _extract_bearer_token()
        email = None

        if token:
            try:
                claims = decode_token(token, expected_type="access")
                email = (claims.get("email") or "").strip().lower()
            except TokenError as exc:
                g.auth_error = str(exc)

        if not email:
            return

        user = repository.fetch_user_by_email(email)
        if not user:
            return

        current_user = _build_current_user(user)
        g.current_user = current_user


def get_current_user() -> CurrentUser | None:
    return getattr(g, "current_user", None)


def get_current_user_email() -> str | None:
    user = get_current_user()
    return user.email if user else None


def is_preflight_request() -> bool:
    return request.method == "OPTIONS"


def require_auth(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if is_preflight_request():
            return view(*args, **kwargs)
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        return view(*args, **kwargs)

    return wrapper


def require_capability(capability: str):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if is_preflight_request():
                return view(*args, **kwargs)
            user = get_current_user()
            if not user:
                return jsonify({"error": "Authentication required"}), 401
            if user.role == "Admin" or user.permissions.has(capability):
                return view(*args, **kwargs)
            repository.log_audit_event(
                "permission_denied",
                user_email=user.email,
                actor_email=user.email,
                details={"capability": capability},
                ip_address=request.remote_addr,
            )
            return jsonify({"error": "Access denied"}), 403

        return wrapper

    return decorator
