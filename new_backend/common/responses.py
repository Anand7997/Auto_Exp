from __future__ import annotations

from flask import jsonify


def api_success(payload: dict, status_code: int = 200):
    return jsonify(payload), status_code


def api_error(message: str, status_code: int = 400, **extra):
    payload = {"error": message}
    payload.update(extra)
    return jsonify(payload), status_code
