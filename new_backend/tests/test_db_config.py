"""Tests for DB configuration parsing and connection string building."""

from __future__ import annotations

from types import SimpleNamespace


def test_build_connection_string_uses_db_settings(monkeypatch):
    from common import db as db_module

    fake_settings = SimpleNamespace(
        database=SimpleNamespace(
            host="127.0.0.1",
            port=1433,
            name="AppDB",
            user="appuser",
            password="secret",
            driver="ODBC Driver 17 for SQL Server",
            encrypt=False,
            trust_server_certificate=True,
        )
    )
    monkeypatch.setattr(db_module, "get_settings", lambda: fake_settings)

    connection_string = db_module.build_connection_string()

    assert "SERVER={127.0.0.1,1433};" in connection_string
    assert "DATABASE={AppDB};" in connection_string
    assert "UID={appuser};" in connection_string
    assert "PWD={secret};" in connection_string
    assert "Encrypt=no;" in connection_string
    assert "TrustServerCertificate=yes;" in connection_string
    assert "PORT=" not in connection_string


def test_build_connection_string_respects_encrypt_flags(monkeypatch):
    from common import db as db_module

    fake_settings = SimpleNamespace(
        database=SimpleNamespace(
            host="db.internal",
            port=1444,
            name="ProdDB",
            user="svc_user",
            password="secret",
            driver="ODBC Driver 17 for SQL Server",
            encrypt=True,
            trust_server_certificate=False,
        )
    )
    monkeypatch.setattr(db_module, "get_settings", lambda: fake_settings)

    connection_string = db_module.build_connection_string()

    assert "SERVER={db.internal,1444};" in connection_string
    assert "Encrypt=yes;" in connection_string
    assert "TrustServerCertificate=no;" in connection_string


def test_get_settings_parses_db_boolean_flags(monkeypatch):
    import config

    monkeypatch.setattr(config, "_load_environment", lambda: None)
    config.get_settings.cache_clear()

    env = {
        "APP_ENV": "single",
        "APP_HOST": "0.0.0.0",
        "APP_PORT": "5000",
        "FRONTEND_URL": "http://localhost:8081",
        "BACKEND_PUBLIC_URL": "http://localhost:5000",
        "CORS_ALLOWED_ORIGINS": "http://localhost:8081",
        "SOCKET_ALLOWED_ORIGINS": "http://localhost:8081",
        "DB_HOST": "dbhost",
        "DB_PORT": "1433",
        "DB_NAME": "AppDB",
        "DB_USER": "appuser",
        "DB_PASSWORD": "secret",
        "DB_DRIVER": "ODBC Driver 17 for SQL Server",
        "DB_ENCRYPT": "yes",
        "DB_TRUST_SERVER_CERTIFICATE": "no",
        "JWT_ACCESS_SECRET": "access",
        "JWT_REFRESH_SECRET": "refresh",
        "JWT_ACCESS_TTL_MINUTES": "30",
        "JWT_REFRESH_TTL_DAYS": "7",
        "AI_REQUEST_TIMEOUT_SECONDS": "120",
        "AI_FEASIBILITY_TIMEOUT_SECONDS": "120",
        "AI_OPENAI_MODEL_BRD": "gpt-5.4",
        "EXECUTION_SERVER_HOST": "127.0.0.1",
        "ALLURE_PUBLIC_URL": "http://localhost:5000",
        "UPLOAD_ROOT": "./new_backend/uploads",
        "ARTIFACT_ROOT": "./artifacts",
        "SELENIUM_GRID_URL": "http://127.0.0.1:4444/wd/hub",
        "VNC_SERVER_HOST": "127.0.0.1",
        "VNC_PASSWORD": "secret",
        "NOVNC_INSTALL_PATH": "/tmp/novnc",
        "VITE_API_BASE_URL": "http://localhost:5000",
        "VITE_ENV": "single",
        "VITE_APP_NAME": "QFast Automation Platform",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    settings = config.get_settings()

    assert settings.database.encrypt is True
    assert settings.database.trust_server_certificate is False
    assert settings.ai.provider == "openai"
    assert settings.ai.timeout_seconds == 120
    assert settings.ai.feasibility_timeout_seconds == 120
    assert settings.ai.anthropic_api_key == ""
    assert settings.ai.anthropic_model_brd == "claude-sonnet-4-20250514"
    assert settings.ai.anthropic_version == "2023-06-01"
