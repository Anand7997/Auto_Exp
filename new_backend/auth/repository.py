from __future__ import annotations

import json
from datetime import datetime

from common.db import get_db_connection


def ensure_auth_schema() -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='Authentication' AND xtype='U')
            CREATE TABLE Authentication (
                id INT IDENTITY(1,1) PRIMARY KEY,
                username NVARCHAR(255) NOT NULL UNIQUE,
                email NVARCHAR(255) NOT NULL UNIQUE,
                password_hash NVARCHAR(255) NOT NULL,
                status NVARCHAR(50) DEFAULT 'Pending',
                role NVARCHAR(50) DEFAULT NULL,
                is_active BIT DEFAULT 1,
                created_at DATETIME DEFAULT GETDATE(),
                last_login DATETIME NULL
            )
            """
        )
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='Functions' AND xtype='U')
            CREATE TABLE Functions (
                id NVARCHAR(50) PRIMARY KEY,
                name NVARCHAR(255) NOT NULL,
                description NVARCHAR(500),
                icon NVARCHAR(50) DEFAULT 'Settings',
                color NVARCHAR(50) DEFAULT 'bg-gray-500',
                created_at DATETIME DEFAULT GETDATE()
            )
            """
        )
        default_functions = [
            ("requirements", "Requirements & Feasibility Analysis", "Analyze requirements and assess feasibility", "FileText", "bg-blue-500"),
            ("planning", "Automation Planning", "Plan automation strategy and timeline", "Calendar", "bg-green-500"),
            ("development", "Automation Development", "Develop automated test scripts", "Code", "bg-purple-500"),
            ("test_lab", "Test Lab", "Execute and monitor test runs", "TestTube", "bg-orange-500"),
            ("reporting", "Reporting", "Generate test reports and analytics", "BarChart3", "bg-red-500"),
            ("maintenance", "Maintenance", "Maintain and update test assets", "Settings", "bg-gray-500"),
            ("admin_users", "User Management", "Manage users and approvals", "Users", "bg-indigo-500"),
            ("admin_permissions", "Permission Management", "Manage roles and function assignments", "Shield", "bg-yellow-500"),
        ]
        # Migrate legacy capability names
        _LEGACY_RENAMES = {"test-lab": "test_lab"}
        for old_id, new_id in _LEGACY_RENAMES.items():
            cursor.execute("SELECT COUNT(1) FROM Functions WHERE id = ?", (new_id,))
            new_exists = bool(cursor.fetchone()[0])
            if new_exists:
                cursor.execute("DELETE FROM Functions WHERE id = ?", (old_id,))
            else:
                cursor.execute(
                    "UPDATE Functions SET id = ? WHERE id = ?",
                    (new_id, old_id),
                )
            cursor.execute(
                "UPDATE FunctionAssignments SET function_name = ? WHERE function_name = ?",
                (new_id, old_id),
            )
        for func_id, name, description, icon, color in default_functions:
            cursor.execute(
                """
                IF NOT EXISTS (SELECT 1 FROM Functions WHERE id = ?)
                INSERT INTO Functions (id, name, description, icon, color) VALUES (?, ?, ?, ?, ?)
                """,
                (func_id, func_id, name, description, icon, color),
            )
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='FunctionAssignments' AND xtype='U')
            CREATE TABLE FunctionAssignments (
                id INT IDENTITY(1,1) PRIMARY KEY,
                function_name NVARCHAR(100) NOT NULL,
                user_email NVARCHAR(255) NOT NULL,
                assigned_by NVARCHAR(255),
                assigned_on DATETIME DEFAULT GETDATE(),
                FOREIGN KEY (user_email) REFERENCES Authentication(email),
                UNIQUE(function_name, user_email)
            )
            """
        )
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='AuthRefreshTokens' AND xtype='U')
            CREATE TABLE AuthRefreshTokens (
                id INT IDENTITY(1,1) PRIMARY KEY,
                user_id INT NOT NULL,
                token_hash NVARCHAR(255) NOT NULL UNIQUE,
                jti NVARCHAR(64) NOT NULL,
                expires_at DATETIME NOT NULL,
                revoked_at DATETIME NULL,
                created_at DATETIME DEFAULT GETDATE(),
                ip_address NVARCHAR(64) NULL,
                user_agent NVARCHAR(512) NULL,
                FOREIGN KEY (user_id) REFERENCES Authentication(id)
            )
            """
        )
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='AuthAuditLogs' AND xtype='U')
            CREATE TABLE AuthAuditLogs (
                id INT IDENTITY(1,1) PRIMARY KEY,
                user_email NVARCHAR(255) NULL,
                actor_email NVARCHAR(255) NULL,
                event_type NVARCHAR(100) NOT NULL,
                event_details NVARCHAR(MAX) NULL,
                ip_address NVARCHAR(64) NULL,
                created_at DATETIME DEFAULT GETDATE()
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _row_to_user(row) -> dict | None:
    if not row:
        return None
    return {
        "id": row[0],
        "username": row[1],
        "email": row[2],
        "password_hash": row[3],
        "status": row[4],
        "role": row[5],
        "is_active": bool(row[6]),
        "created_at": row[7],
        "last_login": row[8],
    }


def fetch_user_by_email(email: str) -> dict | None:
    ensure_auth_schema()
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT id, username, email, password_hash, status, role, is_active, created_at, last_login
            FROM Authentication WHERE email = ?
            """,
            (email,),
        )
        return _row_to_user(cursor.fetchone())
    finally:
        conn.close()


def fetch_user_by_id(user_id: int) -> dict | None:
    ensure_auth_schema()
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT id, username, email, password_hash, status, role, is_active, created_at, last_login
            FROM Authentication WHERE id = ?
            """,
            (user_id,),
        )
        return _row_to_user(cursor.fetchone())
    finally:
        conn.close()


def update_last_login(user_id: int) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE Authentication SET last_login = GETDATE() WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def fetch_permissions_for_email(email: str, role: str | None = None, status: str | None = None) -> list[str]:
    ensure_auth_schema()
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        effective_role = role
        effective_status = status
        if effective_role is None or effective_status is None:
            cursor.execute("SELECT status, role FROM Authentication WHERE email = ?", (email,))
            row = cursor.fetchone()
            if not row:
                return []
            effective_status, effective_role = row[0], row[1]

        if effective_status != "Approved":
            return []

        if effective_role == "Admin":
            cursor.execute("SELECT id FROM Functions")
            return [row[0] for row in cursor.fetchall()]

        cursor.execute(
            """
            SELECT function_name FROM FunctionAssignments
            WHERE user_email = ?
            ORDER BY function_name
            """,
            (email,),
        )
        return [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()


def store_refresh_token(user_id: int, token_hash: str, jti: str, expires_at: datetime, ip_address: str | None, user_agent: str | None) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO AuthRefreshTokens (user_id, token_hash, jti, expires_at, ip_address, user_agent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, token_hash, jti, expires_at, ip_address, user_agent),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_refresh_token(token_hash: str) -> dict | None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT id, user_id, token_hash, jti, expires_at, revoked_at, created_at
            FROM AuthRefreshTokens
            WHERE token_hash = ?
            """,
            (token_hash,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "user_id": row[1],
            "token_hash": row[2],
            "jti": row[3],
            "expires_at": row[4],
            "revoked_at": row[5],
            "created_at": row[6],
        }
    finally:
        conn.close()


def revoke_refresh_token(token_hash: str) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            UPDATE AuthRefreshTokens
            SET revoked_at = COALESCE(revoked_at, GETDATE())
            WHERE token_hash = ?
            """,
            (token_hash,),
        )
        conn.commit()
    finally:
        conn.close()


def log_audit_event(event_type: str, user_email: str | None = None, actor_email: str | None = None, details: dict | None = None, ip_address: str | None = None) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO AuthAuditLogs (user_email, actor_email, event_type, event_details, ip_address)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_email,
                actor_email,
                event_type,
                json.dumps(details or {}),
                ip_address,
            ),
        )
        conn.commit()
    finally:
        conn.close()
