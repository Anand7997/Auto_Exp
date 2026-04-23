"""
Phase 4 – Flask routes for traceability, flaky detection,
failure clustering, coverage dashboard, and stability scoring.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from common.auth_context import get_current_user, get_current_user_email, is_preflight_request
from reporting.traceability_service import (
    build_traceability_matrix,
    cluster_failures,
    detect_flaky_tests,
    get_coverage_dashboard,
)


def create_traceability_blueprint() -> Blueprint:
    bp = Blueprint("traceability", __name__)

    def _actor_context() -> tuple[str | None, bool]:
        actor = get_current_user()
        if not actor:
            return None, False
        return actor.email, actor.role == "Admin"

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    # ── Traceability matrix ────────────────────────────────────────────
    @bp.route("/api/reporting/traceability", methods=["GET"])
    def traceability_matrix():
        email, is_admin = _actor_context()
        project_id = request.args.get("project_id", type=int)
        try:
            result = build_traceability_matrix(
                actor_email=email,
                is_admin=is_admin,
                project_id=project_id,
            )
            return jsonify(result), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ── Flaky test detection ───────────────────────────────────────────
    @bp.route("/api/reporting/flaky-tests", methods=["GET"])
    def flaky_tests():
        email, is_admin = _actor_context()
        window = request.args.get("window", default=20, type=int)
        threshold = request.args.get("threshold", default=0.25, type=float)
        try:
            result = detect_flaky_tests(
                window_size=window,
                flaky_threshold=threshold,
                actor_email=email,
                is_admin=is_admin,
            )
            return jsonify(result), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ── Failure clustering ─────────────────────────────────────────────
    @bp.route("/api/reporting/failure-clusters", methods=["GET"])
    def failure_clusters():
        email, is_admin = _actor_context()
        limit = request.args.get("limit", default=500, type=int)
        try:
            result = cluster_failures(
                limit=limit,
                actor_email=email,
                is_admin=is_admin,
            )
            return jsonify(result), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ── Coverage dashboard ─────────────────────────────────────────────
    @bp.route("/api/reporting/coverage-dashboard", methods=["GET"])
    def coverage_dashboard():
        email, is_admin = _actor_context()
        project_id = request.args.get("project_id", type=int)
        try:
            result = get_coverage_dashboard(
                actor_email=email,
                is_admin=is_admin,
                project_id=project_id,
            )
            return jsonify(result), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    return bp
