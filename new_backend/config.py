from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env"


def _load_environment() -> None:
    if DEFAULT_ENV_FILE.exists():
        load_dotenv(DEFAULT_ENV_FILE, override=False)
        return

    raise RuntimeError(
        f"Missing {DEFAULT_ENV_FILE}. Create the file in the project root and add the required runtime values."
    )


def _env(name: str, default: str | None = None, required: bool = False, allow_blank: bool = False) -> str:
    value = os.getenv(name, default)
    if value is None:
        if required:
            raise RuntimeError(f"Missing required environment variable: {name}")
        return ""

    value = value.strip()
    if required and not allow_blank and value == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name, "true" if default else "false")
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise RuntimeError(f"Invalid boolean environment variable for {name}: {value}")


def _parse_csv(name: str, default: str = "") -> list[str]:
    return [part.strip() for part in _env(name, default).split(",") if part.strip()]


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    name: str
    user: str
    password: str
    driver: str
    encrypt: bool
    trust_server_certificate: bool


@dataclass(frozen=True)
class JWTConfig:
    access_secret: str
    refresh_secret: str
    access_ttl_minutes: int
    refresh_ttl_days: int


@dataclass(frozen=True)
class AIProviderConfig:
    provider: str
    timeout_seconds: int
    groq_api_key: str
    groq_model_brd: str
    openai_api_key: str
    openai_model_brd: str


@dataclass(frozen=True)
class AppConfig:
    app_env: str
    host: str
    port: int
    frontend_url: str
    backend_public_url: str
    cors_allowed_origins: list[str]
    socket_allowed_origins: list[str]
    database: DatabaseConfig
    jwt: JWTConfig
    ai: AIProviderConfig
    execution_server_host: str
    allure_public_url: str
    upload_root: Path
    artifact_root: Path
    selenium_grid_url: str
    vnc_server_host: str
    vnc_password: str
    novnc_install_path: str
    vite_api_base_url: str
    vite_env: str
    vite_app_name: str

    def to_bootstrap_payload(self) -> dict:
        return {
            "app_name": self.vite_app_name,
            "environment": self.app_env,
            "frontend_url": self.frontend_url,
            "backend_public_url": self.backend_public_url,
            "auth_mode": "jwt",
            "ai_provider": self.ai.provider,
        }


@lru_cache(maxsize=1)
def get_settings() -> AppConfig:
    _load_environment()

    database = DatabaseConfig(
        host=_env("DB_HOST", required=True),
        port=int(_env("DB_PORT", "1433", required=True)),
        name=_env("DB_NAME", required=True),
        user=_env("DB_USER", required=True),
        password=_env("DB_PASSWORD", required=True),
        driver=_env("DB_DRIVER", "ODBC Driver 17 for SQL Server", required=True),
        encrypt=_env_bool("DB_ENCRYPT", False),
        trust_server_certificate=_env_bool("DB_TRUST_SERVER_CERTIFICATE", True),
    )
    jwt = JWTConfig(
        access_secret=_env("JWT_ACCESS_SECRET", required=True),
        refresh_secret=_env("JWT_REFRESH_SECRET", required=True),
        access_ttl_minutes=int(_env("JWT_ACCESS_TTL_MINUTES", "30", required=True)),
        refresh_ttl_days=int(_env("JWT_REFRESH_TTL_DAYS", "7", required=True)),
    )
    ai = AIProviderConfig(
        provider=_env("AI_PROVIDER", "openai", required=True),
        timeout_seconds=int(_env("AI_REQUEST_TIMEOUT_SECONDS", "60", required=True)),
        groq_api_key=_env("AI_GROQ_API_KEY", ""),
        groq_model_brd=_env("AI_GROQ_MODEL_BRD", "llama-3.3-70b-versatile", required=True),
        openai_api_key=_env("AI_OPENAI_API_KEY", ""),
        openai_model_brd=_env("AI_OPENAI_MODEL_BRD", "gpt-5.4", required=True),
    )

    return AppConfig(
        app_env=_env("APP_ENV", "single", required=True),
        host=_env("APP_HOST", "0.0.0.0", required=True),
        port=int(_env("APP_PORT", "5000", required=True)),
        frontend_url=_env("FRONTEND_URL", "http://localhost:8081", required=True),
        backend_public_url=_env("BACKEND_PUBLIC_URL", "http://localhost:5000", required=True),
        cors_allowed_origins=_parse_csv("CORS_ALLOWED_ORIGINS", "http://localhost:8081,http://localhost:3000"),
        socket_allowed_origins=_parse_csv("SOCKET_ALLOWED_ORIGINS", "http://localhost:8081,http://localhost:3000"),
        database=database,
        jwt=jwt,
        ai=ai,
        execution_server_host=_env("EXECUTION_SERVER_HOST", database.host, required=True),
        allure_public_url=_env("ALLURE_PUBLIC_URL", _env("BACKEND_PUBLIC_URL", "http://localhost:5000")),
        upload_root=_resolve_path(_env("UPLOAD_ROOT", "./new_backend/uploads", required=True)),
        artifact_root=_resolve_path(_env("ARTIFACT_ROOT", "./artifacts", required=True)),
        selenium_grid_url=_env("SELENIUM_GRID_URL", f"http://{database.host}:4444/wd/hub"),
        vnc_server_host=_env("VNC_SERVER_HOST", database.host),
        vnc_password=_env("VNC_PASSWORD", "secret"),
        novnc_install_path=_env("NOVNC_INSTALL_PATH", "/home/admin/Anand_QFast/novnc_local"),
        vite_api_base_url=_env("VITE_API_BASE_URL", "http://localhost:5000", required=True),
        vite_env=_env("VITE_ENV", "single", required=True),
        vite_app_name=_env("VITE_APP_NAME", "QFast Automation Platform", required=True),
    )


def reload_settings() -> AppConfig:
    get_settings.cache_clear()
    return get_settings()
