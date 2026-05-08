from __future__ import annotations

from app_factory import create_app
from extensions import socketio
from runtime import *  # noqa: F401,F403
from runtime import build_ssl_context, initialize_startup_resources, print_startup_banner, settings


app = create_app()


if __name__ == "__main__":
    print_startup_banner()
    initialize_startup_resources()
    socketio.run(
        app,
        host=settings.host,
        port=settings.port,
        debug=False,
        use_reloader=False,
        ssl_context=build_ssl_context(),
        allow_unsafe_werkzeug=True,
    )
