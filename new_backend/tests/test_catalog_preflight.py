"""Preflight/CORS behavior for protected catalog routes."""

from __future__ import annotations

from flask import Flask

from catalog.routes import create_catalog_blueprint


def test_catalog_projects_options_does_not_require_auth():
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(create_catalog_blueprint())

    with app.test_client() as client:
        response = client.options(
            "/api/projects",
            headers={
                "Origin": "http://localhost:8081",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

    assert response.status_code == 200
