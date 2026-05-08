from __future__ import annotations

from flask import Blueprint, jsonify

from common.db import check_db_connection
from config import get_settings


common_bp = Blueprint("common_bp", __name__)


@common_bp.route("/api/health", methods=["GET"])
def health_check():
    settings = get_settings()
    db_ok, _ = check_db_connection()
    ai_ok = bool(
        settings.ai.openai_api_key.strip() or settings.ai.anthropic_api_key.strip()
    )
    return (
        jsonify(
            {
                "status": "healthy" if db_ok else "degraded",
                "database": db_ok,
                "backend": True,
                "ai_provider": ai_ok,
                "environment": settings.app_env,
            }
        ),
        200,
    )


@common_bp.route("/api/config/bootstrap", methods=["GET"])
def bootstrap_config():
    settings = get_settings()
    return jsonify(settings.to_bootstrap_payload()), 200
