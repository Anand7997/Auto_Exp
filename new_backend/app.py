from __future__ import annotations

from app_factory import create_app
from runtime import *  # noqa: F401,F403
from runtime import build_ssl_context, initialize_startup_resources, print_startup_banner, settings


app = create_app()


if __name__ == "__main__":
    print_startup_banner()
    initialize_startup_resources()
    app.run(
        host=settings.host,
        port=settings.port,
        debug=False,
        use_reloader=False,
        threaded=True,
        ssl_context=build_ssl_context(),
    )
