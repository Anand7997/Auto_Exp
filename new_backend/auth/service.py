from __future__ import annotations

from datetime import datetime, timezone

from flask import request
from werkzeug.security import check_password_hash, generate_password_hash

from auth import repository
from common.security import TokenError, decode_token, generate_token, hash_token


class AuthServiceError(Exception):
    """Raised when auth operations fail."""


def _serialize_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"],
        "status": user["status"],
        "role": user["role"],
        "last_login": user["last_login"].isoformat() if user["last_login"] else None,
    }


def _build_session_payload(user: dict) -> dict:
    permissions = repository.fetch_permissions_for_email(user["email"], user["role"], user["status"])
    access_token, access_claims = generate_token(
        user["id"],
        "access",
        {
            "email": user["email"],
            "username": user["username"],
            "status": user["status"],
            "role": user["role"],
            "permissions": permissions,
        },
    )
    refresh_token, refresh_claims = generate_token(
        user["id"],
        "refresh",
        {
            "email": user["email"],
        },
    )
    repository.store_refresh_token(
        user["id"],
        hash_token(refresh_token),
        refresh_claims["jti"],
        datetime.fromtimestamp(refresh_claims["exp"], tz=timezone.utc),
        request.remote_addr,
        request.headers.get("User-Agent"),
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": int(access_claims["exp"]) - int(access_claims["iat"]),
        "permissions": permissions,
        "user": _serialize_user(user),
    }


def login_user(email: str, password: str) -> dict:
    repository.ensure_auth_schema()
    user = repository.fetch_user_by_email(email.strip().lower())
    if not user or not check_password_hash(user["password_hash"], password):
        raise AuthServiceError("Invalid email or password")
    if not user["is_active"]:
        raise AuthServiceError("Account is deactivated")

    repository.update_last_login(user["id"])
    refreshed_user = repository.fetch_user_by_email(user["email"]) or user
    payload = _build_session_payload(refreshed_user)
    repository.log_audit_event(
        "login_success",
        user_email=refreshed_user["email"],
        actor_email=refreshed_user["email"],
        details={"role": refreshed_user["role"], "status": refreshed_user["status"]},
        ip_address=request.remote_addr,
    )
    return payload


def register_user(username: str, email: str, password: str) -> dict:
    repository.ensure_auth_schema()

    normalized_username = username.strip()
    normalized_email = email.strip().lower()

    if len(normalized_username) < 3:
        raise AuthServiceError("Username must be at least 3 characters long")
    if len(password) < 6:
        raise AuthServiceError("Password must be at least 6 characters long")
    if "@" not in normalized_email:
        raise AuthServiceError("Invalid email format")

    if repository.fetch_user_by_email(normalized_email):
        raise AuthServiceError("Username or email already exists")

    conn = repository.get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM Authentication WHERE username = ? OR email = ?", (normalized_username, normalized_email))
        existing_user = cursor.fetchone()
        if existing_user:
            raise AuthServiceError("Username or email already exists")

        cursor.execute(
            """
            INSERT INTO Authentication (username, email, password_hash, status, role, created_at)
            VALUES (?, ?, ?, 'Pending', NULL, GETDATE())
            """,
            (normalized_username, normalized_email, generate_password_hash(password)),
        )
        conn.commit()
    finally:
        conn.close()

    repository.log_audit_event(
        "signup_success",
        user_email=normalized_email,
        actor_email=normalized_email,
        details={"username": normalized_username},
        ip_address=request.remote_addr,
    )
    return {
        "message": "User registered successfully",
        "username": normalized_username,
        "email": normalized_email,
    }


def refresh_session(refresh_token: str) -> dict:
    try:
        claims = decode_token(refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise AuthServiceError(str(exc)) from exc

    stored = repository.fetch_refresh_token(hash_token(refresh_token))
    if not stored or stored["revoked_at"] is not None:
        raise AuthServiceError("Refresh token is revoked or unknown")
    if stored["jti"] != claims.get("jti"):
        raise AuthServiceError("Refresh token mismatch")

    user = repository.fetch_user_by_id(int(claims["sub"]))
    if not user or not user["is_active"]:
        raise AuthServiceError("Account is deactivated")

    repository.revoke_refresh_token(hash_token(refresh_token))
    payload = _build_session_payload(user)
    repository.log_audit_event(
        "token_refresh",
        user_email=user["email"],
        actor_email=user["email"],
        details={"jti": claims.get("jti")},
        ip_address=request.remote_addr,
    )
    return payload


def logout_session(refresh_token: str | None, actor_email: str | None) -> None:
    if refresh_token:
        repository.revoke_refresh_token(hash_token(refresh_token))
    repository.log_audit_event(
        "logout",
        user_email=actor_email,
        actor_email=actor_email,
        details={},
        ip_address=request.remote_addr,
    )
