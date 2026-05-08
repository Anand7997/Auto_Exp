from flask_cors import CORS
from flask_socketio import SocketIO


socketio = SocketIO(async_mode="threading")


def init_extensions(app, settings) -> None:
    # Build origins list: configured origins + regex for chrome-extension:// scheme
    allowed_origins = list(settings.cors_allowed_origins) + [
        r"chrome-extension://.*",  # Allow all Chrome extension origins
    ]

    CORS(
        app,
        origins=allowed_origins,
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-Skip-Auth-Refresh",
            "x-skip-auth-refresh",
            "X-User-Email",
            "x-user-email",
            "Accept",
            "Origin",
            "X-Requested-With",
        ],
        supports_credentials=False,
    )
    socketio.init_app(app, cors_allowed_origins=settings.socket_allowed_origins)
