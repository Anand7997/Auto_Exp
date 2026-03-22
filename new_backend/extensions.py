from flask_cors import CORS
from flask_socketio import SocketIO


socketio = SocketIO()


def init_extensions(app, settings) -> None:
    CORS(
        app,
        origins=settings.cors_allowed_origins,
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-Skip-Auth-Refresh",
            "x-skip-auth-refresh",
            "Accept",
            "Origin",
            "X-Requested-With",
        ],
        supports_credentials=False,
    )
    socketio.init_app(app, cors_allowed_origins=settings.socket_allowed_origins)
