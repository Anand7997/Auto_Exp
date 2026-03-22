from __future__ import annotations

from flask import Blueprint, jsonify

from config import get_settings


common_bp = Blueprint("common_bp", __name__)


@common_bp.route("/api/health", methods=["GET"])
def health_check():
    settings = get_settings()
    return (
        jsonify(
            {
                "status": "healthy",
                "database": settings.database.name,
                "server": settings.database.host,
                "environment": settings.app_env,
            }
        ),
        200,
    )


@common_bp.route("/api/config/bootstrap", methods=["GET"])
def bootstrap_config():
    settings = get_settings()
    return jsonify(settings.to_bootstrap_payload()), 200
