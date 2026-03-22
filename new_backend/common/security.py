from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt

from config import get_settings


class TokenError(Exception):
    """Raised when a token cannot be decoded or validated."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_secret(token_type: str) -> str:
    settings = get_settings()
    if token_type == "refresh":
        return settings.jwt.refresh_secret
    return settings.jwt.access_secret


def generate_token(subject: int, token_type: str, extra_claims: dict | None = None) -> tuple[str, dict]:
    settings = get_settings()
    now = _utcnow()
    ttl = timedelta(days=settings.jwt.refresh_ttl_days) if token_type == "refresh" else timedelta(minutes=settings.jwt.access_ttl_minutes)
    payload = {
        "sub": str(subject),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": uuid4().hex,
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, _get_secret(token_type), algorithm="HS256")
    return token, payload


def decode_token(token: str, expected_type: str | None = None) -> dict:
    try:
        preliminary = jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])
        token_type = preliminary.get("type", "access")
        verified = jwt.decode(token, _get_secret(token_type), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid token") from exc

    if expected_type and verified.get("type") != expected_type:
        raise TokenError(f"Invalid token type. Expected {expected_type}.")
    return verified


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
