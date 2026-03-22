from __future__ import annotations

from datetime import datetime

from werkzeug.security import generate_password_hash

from auth import repository as auth_repository
from common.db import get_db_connection


class AdminServiceError(Exception):
    """Raised when admin operations fail."""


def _format_timestamp(dt) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            from datetime import timezone
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return dt


def _safe_rowcount(cursor) -> int:
    rowcount = getattr(cursor, "rowcount", 0)
    return rowcount if isinstance(rowcount, int) and rowcount > 0 else 0


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute(
        "SELECT COUNT(*) FROM sysobjects WHERE name = ? AND xtype = 'U'",
        (table_name,),
    )
    row = cursor.fetchone()
    return bool(row and row[0] > 0)


def _ensure_workspace_ownership_schema(cursor) -> None:
    cursor.execute("""
        IF OBJECT_ID('Projects', 'U') IS NOT NULL AND COL_LENGTH('Projects', 'owner_email') IS NULL
            ALTER TABLE Projects ADD owner_email NVARCHAR(255) NULL

        IF OBJECT_ID('Modules', 'U') IS NOT NULL AND COL_LENGTH('Modules', 'owner_email') IS NULL
            ALTER TABLE Modules ADD owner_email NVARCHAR(255) NULL

        IF OBJECT_ID('TestCases', 'U') IS NOT NULL AND COL_LENGTH('TestCases', 'owner_email') IS NULL
            ALTER TABLE TestCases ADD owner_email NVARCHAR(255) NULL

        IF OBJECT_ID('TestSuites', 'U') IS NOT NULL AND COL_LENGTH('TestSuites', 'owner_email') IS NULL
            ALTER TABLE TestSuites ADD owner_email NVARCHAR(255) NULL
    """)


def _normalize_email(user_email: str) -> str:
    return (user_email or "").strip().lower()


def _ensure_assignable_user(cursor, user_email: str) -> str:
    normalized_email = _normalize_email(user_email)
    if not normalized_email:
        raise AdminServiceError("user_email is required")

    cursor.execute(
        """
        SELECT id
        FROM Authentication
        WHERE email = ? AND status = 'Approved'
        """,
        (normalized_email,),
    )
    if not cursor.fetchone():
        raise AdminServiceError("Target user not found or not approved")

    return normalized_email


def _placeholders(values: list[int]) -> str:
    return ",".join("?" for _ in values)


def list_unassigned_workspace_assets() -> dict:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        _ensure_workspace_ownership_schema(cursor)

        cursor.execute(
            """
            SELECT id, username, email, role
            FROM Authentication
            WHERE status = 'Approved'
            ORDER BY username ASC, email ASC
            """
        )
        users = [
            {
                "id": row[0],
                "username": row[1],
                "email": row[2],
                "role": row[3],
            }
            for row in cursor.fetchall()
        ]

        projects_table_exists = _table_exists(cursor, "Projects")
        modules_table_exists = _table_exists(cursor, "Modules")
        testcases_table_exists = _table_exists(cursor, "TestCases")

        projects: list[dict] = []
        if projects_table_exists and modules_table_exists and testcases_table_exists:
            cursor.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.description,
                    p.created_date,
                    (
                        SELECT COUNT(*)
                        FROM Modules m
                        WHERE m.project_id = p.id AND m.owner_email IS NULL
                    ) AS unassigned_module_count,
                    (
                        SELECT COUNT(*)
                        FROM TestCases tc
                        WHERE tc.owner_email IS NULL
                          AND (
                              tc.project_id = p.id
                              OR tc.module_id IN (
                                  SELECT id FROM Modules WHERE project_id = p.id
                              )
                          )
                    ) AS unassigned_testcase_count
                FROM Projects p
                WHERE p.owner_email IS NULL
                ORDER BY p.created_date DESC, p.id DESC
                """
            )
            projects = [
                {
                    "id": row[0],
                    "name": row[1],
                    "description": row[2],
                    "created_date": _format_timestamp(row[3]),
                    "unassigned_module_count": row[4] or 0,
                    "unassigned_testcase_count": row[5] or 0,
                }
                for row in cursor.fetchall()
            ]
        elif projects_table_exists and modules_table_exists:
            cursor.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.description,
                    p.created_date,
                    (
                        SELECT COUNT(*)
                        FROM Modules m
                        WHERE m.project_id = p.id AND m.owner_email IS NULL
                    ) AS unassigned_module_count
                FROM Projects p
                WHERE p.owner_email IS NULL
                ORDER BY p.created_date DESC, p.id DESC
                """
            )
            projects = [
                {
                    "id": row[0],
                    "name": row[1],
                    "description": row[2],
                    "created_date": _format_timestamp(row[3]),
                    "unassigned_module_count": row[4] or 0,
                    "unassigned_testcase_count": 0,
                }
                for row in cursor.fetchall()
            ]
        elif projects_table_exists:
            cursor.execute(
                """
                SELECT id, name, description, created_date
                FROM Projects
                WHERE owner_email IS NULL
                ORDER BY created_date DESC, id DESC
                """
            )
            projects = [
                {
                    "id": row[0],
                    "name": row[1],
                    "description": row[2],
                    "created_date": _format_timestamp(row[3]),
                    "unassigned_module_count": 0,
                    "unassigned_testcase_count": 0,
                }
                for row in cursor.fetchall()
            ]

        modules: list[dict] = []
        if modules_table_exists and testcases_table_exists:
            cursor.execute(
                """
                SELECT
                    m.id,
                    m.module_name,
                    m.description,
                    m.created_at,
                    m.project_id,
                    p.name AS project_name,
                    CASE WHEN p.owner_email IS NULL THEN 1 ELSE 0 END AS requires_project_assignment,
                    (
                        SELECT COUNT(*)
                        FROM TestCases tc
                        WHERE tc.module_id = m.id AND tc.owner_email IS NULL
                    ) AS unassigned_testcase_count
                FROM Modules m
                LEFT JOIN Projects p ON m.project_id = p.id
                WHERE m.owner_email IS NULL
                ORDER BY m.created_at DESC, m.id DESC
                """
            )
            modules = [
                {
                    "id": row[0],
                    "module_name": row[1],
                    "description": row[2],
                    "created_at": _format_timestamp(row[3]),
                    "project_id": row[4],
                    "project_name": row[5],
                    "requires_project_assignment": bool(row[6]),
                    "unassigned_testcase_count": row[7] or 0,
                }
                for row in cursor.fetchall()
            ]
        elif modules_table_exists:
            cursor.execute(
                """
                SELECT
                    m.id,
                    m.module_name,
                    m.description,
                    m.created_at,
                    m.project_id,
                    p.name AS project_name,
                    CASE WHEN p.owner_email IS NULL THEN 1 ELSE 0 END AS requires_project_assignment
                FROM Modules m
                LEFT JOIN Projects p ON m.project_id = p.id
                WHERE m.owner_email IS NULL
                ORDER BY m.created_at DESC, m.id DESC
                """
            )
            modules = [
                {
                    "id": row[0],
                    "module_name": row[1],
                    "description": row[2],
                    "created_at": _format_timestamp(row[3]),
                    "project_id": row[4],
                    "project_name": row[5],
                    "requires_project_assignment": bool(row[6]),
                    "unassigned_testcase_count": 0,
                }
                for row in cursor.fetchall()
            ]

        testcases: list[dict] = []
        if testcases_table_exists and modules_table_exists and projects_table_exists:
            cursor.execute(
                """
                SELECT
                    tc.id,
                    tc.testcase_id,
                    tc.name,
                    tc.description,
                    tc.suite_type,
                    tc.created_date,
                    tc.project_id,
                    COALESCE(p1.name, p2.name) AS project_name,
                    tc.module_id,
                    m.module_name,
                    CASE WHEN COALESCE(p1.owner_email, p2.owner_email) IS NULL THEN 1 ELSE 0 END AS requires_project_assignment,
                    CASE WHEN m.id IS NOT NULL AND m.owner_email IS NULL THEN 1 ELSE 0 END AS requires_module_assignment
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.owner_email IS NULL
                ORDER BY tc.created_date DESC, tc.id DESC
                """
            )
            testcases = [
                {
                    "id": row[0],
                    "testcase_id": row[1],
                    "name": row[2],
                    "description": row[3],
                    "suite_type": row[4],
                    "created_date": _format_timestamp(row[5]),
                    "project_id": row[6],
                    "project_name": row[7],
                    "module_id": row[8],
                    "module_name": row[9],
                    "requires_project_assignment": bool(row[10]),
                    "requires_module_assignment": bool(row[11]),
                }
                for row in cursor.fetchall()
            ]
        elif testcases_table_exists:
            cursor.execute(
                """
                SELECT id, testcase_id, name, description, suite_type, created_date
                FROM TestCases
                WHERE owner_email IS NULL
                ORDER BY created_date DESC, id DESC
                """
            )
            testcases = [
                {
                    "id": row[0],
                    "testcase_id": row[1],
                    "name": row[2],
                    "description": row[3],
                    "suite_type": row[4],
                    "created_date": _format_timestamp(row[5]),
                    "project_id": None,
                    "project_name": None,
                    "module_id": None,
                    "module_name": None,
                    "requires_project_assignment": False,
                    "requires_module_assignment": False,
                }
                for row in cursor.fetchall()
            ]

        return {
            "users": users,
            "summary": {
                "projects": len(projects),
                "modules": len(modules),
                "testcases": len(testcases),
            },
            "projects": projects,
            "modules": modules,
            "testcases": testcases,
        }
    finally:
        conn.close()


def assign_workspace_ownership(asset_type: str, asset_ids: list[int], user_email: str) -> dict:
    normalized_asset_type = (asset_type or "").strip().lower()
    if normalized_asset_type not in {"project", "module", "testcase"}:
        raise AdminServiceError("asset_type must be project, module, or testcase")

    try:
        normalized_ids = sorted({int(asset_id) for asset_id in asset_ids if asset_id is not None})
    except (TypeError, ValueError) as exc:
        raise AdminServiceError("asset_ids must contain numeric values") from exc

    if not normalized_ids:
        raise AdminServiceError("At least one asset must be selected")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        _ensure_workspace_ownership_schema(cursor)
        normalized_email = _ensure_assignable_user(cursor, user_email)
        placeholders = _placeholders(normalized_ids)
        projects_table_exists = _table_exists(cursor, "Projects")
        modules_table_exists = _table_exists(cursor, "Modules")
        testcases_table_exists = _table_exists(cursor, "TestCases")
        test_suites_table_exists = _table_exists(cursor, "TestSuites")

        result = {
            "asset_type": normalized_asset_type,
            "assigned_to": normalized_email,
            "selected_count": len(normalized_ids),
            "projects_assigned": 0,
            "modules_assigned": 0,
            "test_suites_assigned": 0,
            "testcases_assigned": 0,
        }

        if normalized_asset_type == "project":
            if not projects_table_exists:
                raise AdminServiceError("Projects table not found")

            cursor.execute(
                f"UPDATE Projects SET owner_email = ? WHERE owner_email IS NULL AND id IN ({placeholders})",
                [normalized_email, *normalized_ids],
            )
            result["projects_assigned"] = _safe_rowcount(cursor)

            if modules_table_exists:
                cursor.execute(
                    f"UPDATE Modules SET owner_email = ? WHERE owner_email IS NULL AND project_id IN ({placeholders})",
                    [normalized_email, *normalized_ids],
                )
                result["modules_assigned"] = _safe_rowcount(cursor)

            if test_suites_table_exists and modules_table_exists:
                cursor.execute(
                    f"""
                    UPDATE TestSuites
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND module_id IN (
                          SELECT id FROM Modules WHERE project_id IN ({placeholders})
                      )
                    """,
                    [normalized_email, *normalized_ids],
                )
                result["test_suites_assigned"] = _safe_rowcount(cursor)

            if testcases_table_exists and modules_table_exists:
                cursor.execute(
                    f"""
                    UPDATE TestCases
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND (
                          project_id IN ({placeholders})
                          OR module_id IN (
                              SELECT id FROM Modules WHERE project_id IN ({placeholders})
                          )
                      )
                    """,
                    [normalized_email, *normalized_ids, *normalized_ids],
                )
                result["testcases_assigned"] = _safe_rowcount(cursor)
            elif testcases_table_exists:
                cursor.execute(
                    f"UPDATE TestCases SET owner_email = ? WHERE owner_email IS NULL AND project_id IN ({placeholders})",
                    [normalized_email, *normalized_ids],
                )
                result["testcases_assigned"] = _safe_rowcount(cursor)

        elif normalized_asset_type == "module":
            if not modules_table_exists:
                raise AdminServiceError("Modules table not found")

            if projects_table_exists:
                cursor.execute(
                    f"""
                    UPDATE Projects
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND id IN (
                          SELECT DISTINCT project_id
                          FROM Modules
                          WHERE id IN ({placeholders}) AND project_id IS NOT NULL
                      )
                    """,
                    [normalized_email, *normalized_ids],
                )
                result["projects_assigned"] = _safe_rowcount(cursor)

            cursor.execute(
                f"UPDATE Modules SET owner_email = ? WHERE owner_email IS NULL AND id IN ({placeholders})",
                [normalized_email, *normalized_ids],
            )
            result["modules_assigned"] = _safe_rowcount(cursor)

            if test_suites_table_exists:
                cursor.execute(
                    f"UPDATE TestSuites SET owner_email = ? WHERE owner_email IS NULL AND module_id IN ({placeholders})",
                    [normalized_email, *normalized_ids],
                )
                result["test_suites_assigned"] = _safe_rowcount(cursor)

            if testcases_table_exists:
                cursor.execute(
                    f"UPDATE TestCases SET owner_email = ? WHERE owner_email IS NULL AND module_id IN ({placeholders})",
                    [normalized_email, *normalized_ids],
                )
                result["testcases_assigned"] = _safe_rowcount(cursor)

        else:
            if not testcases_table_exists:
                raise AdminServiceError("TestCases table not found")

            if projects_table_exists and modules_table_exists:
                cursor.execute(
                    f"""
                    UPDATE Projects
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND id IN (
                          SELECT DISTINCT COALESCE(tc.project_id, m.project_id)
                          FROM TestCases tc
                          LEFT JOIN Modules m ON tc.module_id = m.id
                          WHERE tc.id IN ({placeholders})
                            AND COALESCE(tc.project_id, m.project_id) IS NOT NULL
                      )
                    """,
                    [normalized_email, *normalized_ids],
                )
                result["projects_assigned"] = _safe_rowcount(cursor)

            elif projects_table_exists:
                cursor.execute(
                    f"""
                    UPDATE Projects
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND id IN (
                          SELECT DISTINCT project_id
                          FROM TestCases
                          WHERE id IN ({placeholders}) AND project_id IS NOT NULL
                      )
                    """,
                    [normalized_email, *normalized_ids],
                )
                result["projects_assigned"] = _safe_rowcount(cursor)

            if modules_table_exists:
                cursor.execute(
                    f"""
                    UPDATE Modules
                    SET owner_email = ?
                    WHERE owner_email IS NULL
                      AND id IN (
                          SELECT DISTINCT module_id
                          FROM TestCases
                          WHERE id IN ({placeholders}) AND module_id IS NOT NULL
                      )
                    """,
                    [normalized_email, *normalized_ids],
                )
                result["modules_assigned"] = _safe_rowcount(cursor)

            cursor.execute(
                f"UPDATE TestCases SET owner_email = ? WHERE owner_email IS NULL AND id IN ({placeholders})",
                [normalized_email, *normalized_ids],
            )
            result["testcases_assigned"] = _safe_rowcount(cursor)

        conn.commit()
        return result
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# User CRUD
# ---------------------------------------------------------------------------

def list_users() -> list[dict]:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, username, email, status, role, created_at, last_login
            FROM Authentication
            ORDER BY created_at DESC
        """)
        return [
            {
                "id": row[0],
                "username": row[1],
                "email": row[2],
                "status": row[3],
                "role": row[4],
                "created_at": _format_timestamp(row[5]),
                "last_login": _format_timestamp(row[6]),
            }
            for row in cursor.fetchall()
        ]
    finally:
        conn.close()


def approve_user(user_id: int, role: str) -> None:
    if role not in ("User", "Admin"):
        raise AdminServiceError("Role must be User or Admin")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Authentication SET status = 'Approved', role = ? WHERE id = ?",
            (role, user_id),
        )
        if cursor.rowcount == 0:
            raise AdminServiceError("User not found")
        conn.commit()
    finally:
        conn.close()


def reject_user(user_id: int) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Authentication SET status = 'Rejected', role = NULL WHERE id = ?",
            (user_id,),
        )
        if cursor.rowcount == 0:
            raise AdminServiceError("User not found")
        conn.commit()
    finally:
        conn.close()


def create_user(username: str, email: str, password: str, role: str = "User", status: str = "Pending") -> dict:
    if not username or not email or not password:
        raise AdminServiceError("Username, email, and password are required")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM Authentication WHERE username = ? OR email = ?",
            (username, email),
        )
        if cursor.fetchone():
            raise AdminServiceError("Username or email already exists")

        password_hash = generate_password_hash(password)
        cursor.execute(
            """
            INSERT INTO Authentication (username, email, password_hash, status, role, created_at)
            VALUES (?, ?, ?, ?, ?, GETDATE())
            """,
            (username, email, password_hash, status, role),
        )
        user_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
        conn.commit()
        return {"id": user_id, "username": username, "email": email, "status": status, "role": role}
    finally:
        conn.close()


def update_user(user_id: int, username: str, email: str, role: str | None, status: str | None) -> None:
    if not username or not email:
        raise AdminServiceError("Username and email are required")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT username, email FROM Authentication WHERE id = ?", (user_id,))
        if not cursor.fetchone():
            raise AdminServiceError("User not found")

        cursor.execute(
            "SELECT id FROM Authentication WHERE (username = ? OR email = ?) AND id != ?",
            (username, email, user_id),
        )
        if cursor.fetchone():
            raise AdminServiceError("Username or email already exists")

        cursor.execute(
            "UPDATE Authentication SET username = ?, email = ?, role = ?, status = ? WHERE id = ?",
            (username, email, role, status, user_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_user(user_id: int) -> str:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT username FROM Authentication WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise AdminServiceError("User not found")
        username = row[0]

        cursor.execute("DELETE FROM Authentication WHERE id = ?", (user_id,))
        cursor.execute(
            "DELETE FROM FunctionAssignments WHERE user_email = (SELECT email FROM Authentication WHERE id = ?)",
            (user_id,),
        )
        conn.commit()
        return username
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Function / capability management
# ---------------------------------------------------------------------------

def list_functions() -> list[dict]:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, name, description, icon, color FROM Functions ORDER BY name")
        return [
            {"id": row[0], "name": row[1], "description": row[2], "icon": row[3], "color": row[4]}
            for row in cursor.fetchall()
        ]
    finally:
        conn.close()


def assign_function(function_name: str, user_email: str, assigned_by: str) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT status FROM Authentication WHERE email = ?", (user_email,))
        row = cursor.fetchone()
        if not row or row[0] != "Approved":
            raise AdminServiceError("User not found or not approved")

        cursor.execute(
            "SELECT id FROM FunctionAssignments WHERE function_name = ? AND user_email = ?",
            (function_name, user_email),
        )
        if cursor.fetchone():
            raise AdminServiceError("User already assigned to this function")

        cursor.execute(
            "INSERT INTO FunctionAssignments (function_name, user_email, assigned_by) VALUES (?, ?, ?)",
            (function_name, user_email, assigned_by),
        )
        conn.commit()
    finally:
        conn.close()


def get_function_assignments(function_name: str) -> list[dict]:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT fa.id, fa.user_email, fa.assigned_by, fa.assigned_on,
                   a.username, a.role
            FROM FunctionAssignments fa
            JOIN Authentication a ON fa.user_email = a.email
            WHERE fa.function_name = ? AND a.status = 'Approved'
            ORDER BY fa.assigned_on DESC
            """,
            (function_name,),
        )
        return [
            {
                "id": row[0],
                "user_email": row[1],
                "assigned_by": row[2],
                "assigned_on": _format_timestamp(row[3]),
                "username": row[4],
                "role": row[5],
            }
            for row in cursor.fetchall()
        ]
    finally:
        conn.close()


def remove_function_assignment(assignment_id: int) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM FunctionAssignments WHERE id = ?", (assignment_id,))
        if cursor.rowcount == 0:
            raise AdminServiceError("Assignment not found")
        conn.commit()
    finally:
        conn.close()
