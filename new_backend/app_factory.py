from __future__ import annotations

import logging
import os
from flask import Flask

from auth.routes import auth_bp
from common.auth_context import init_auth_context
from common.routes import common_bp
from config import get_settings
from extensions import init_extensions
from runtime import register_domain_blueprints

# INFO in development, WARNING in production — reduces noise in prod logs.
_log_level = logging.INFO if os.getenv("APP_ENV", "single") != "production" else logging.WARNING
logging.basicConfig(
    level=_log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def create_app() -> Flask:
    settings = get_settings()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = settings.jwt.access_secret
    app.config["QFAST_SETTINGS"] = settings
    app.config["JSON_SORT_KEYS"] = False
    init_extensions(app, settings)
    init_auth_context(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(common_bp)
    register_domain_blueprints(app)
    return app
