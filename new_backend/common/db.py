from __future__ import annotations

import pyodbc

from config import get_settings


def _odbc_attr(name: str, value: str | int) -> str:
    escaped = str(value).replace("}", "}}")
    return f"{name}={{{escaped}}};"


def build_connection_string() -> str:
    settings = get_settings()
    db = settings.database
    server = db.host if not db.port else f"{db.host},{db.port}"
    encrypt = "yes" if db.encrypt else "no"
    trust_server_certificate = "yes" if db.trust_server_certificate else "no"
    return (
        f"{_odbc_attr('DRIVER', db.driver)}"
        f"{_odbc_attr('SERVER', server)}"
        f"{_odbc_attr('DATABASE', db.name)}"
        f"{_odbc_attr('UID', db.user)}"
        f"{_odbc_attr('PWD', db.password)}"
        f"Encrypt={encrypt};"
        f"TrustServerCertificate={trust_server_certificate};"
    )


def get_db_connection(autocommit: bool = True):
    return pyodbc.connect(build_connection_string(), autocommit=autocommit)


def check_db_connection() -> tuple[bool, str | None]:
    """Return whether the configured database is reachable."""
    try:
        conn = get_db_connection()
    except pyodbc.Error as exc:
        return False, str(exc)
    else:
        conn.close()
        return True, None
