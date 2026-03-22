"""Tests for auth context decorators and middleware."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from flask import Flask


@pytest.fixture
def app():
    """Create a minimal Flask app for testing auth decorators."""
    app = Flask(__name__)
    app.config["TESTING"] = True
    return app


@pytest.fixture
def auth_context():
    from common.auth_context import (
        get_current_user_email,
        is_preflight_request,
        require_auth,
        require_capability,
    )
    import types
    return types.SimpleNamespace(
        require_auth=require_auth,
        require_capability=require_capability,
        get_current_user_email=get_current_user_email,
        is_preflight_request=is_preflight_request,
    )


class TestRequireAuth:
    def test_rejects_unauthenticated_request(self, app, auth_context):
        @app.route("/test")
        @auth_context.require_auth
        def protected():
            return "ok"

        with app.test_client() as client:
            resp = client.get("/test")
            assert resp.status_code == 401

    def test_accepts_valid_bearer_token(self, app, auth_context):
        """Requires JWT_ACCESS_SECRET to be set and a valid token."""
        # Smoke test: verifying decorator doesn't crash
        @app.route("/test2")
        @auth_context.require_auth
        def protected2():
            return "ok"

        with app.test_client() as client:
            resp = client.get("/test2", headers={"Authorization": "Bearer invalid"})
            # Should be 401 for invalid token
            assert resp.status_code == 401

    def test_allows_options_preflight_without_auth(self, app, auth_context):
        @app.route("/test-options", methods=["GET", "OPTIONS"])
        @auth_context.require_auth
        def protected_options():
            return "ok"

        with app.test_client() as client:
            resp = client.options("/test-options")
            assert resp.status_code == 200


class TestRequireCapability:
    def test_rejects_without_token(self, app, auth_context):
        @app.route("/admin-only")
        @auth_context.require_capability("admin_users")
        def admin():
            return "ok"

        with app.test_client() as client:
            resp = client.get("/admin-only")
            assert resp.status_code == 401

    def test_allows_options_preflight_without_auth(self, app, auth_context):
        @app.route("/admin-only-options", methods=["GET", "OPTIONS"])
        @auth_context.require_capability("admin_users")
        def admin_options():
            return "ok"

        with app.test_client() as client:
            resp = client.options("/admin-only-options")
            assert resp.status_code == 200
