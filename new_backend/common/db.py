from __future__ import annotations

import queue
import re
import threading

import pyodbc

from config import get_settings


class _ConnectionPool:
    """Thread-safe pyodbc connection pool."""

    def __init__(self, maxsize: int = 10) -> None:
        self._pool: queue.Queue[pyodbc.Connection] = queue.Queue(maxsize=maxsize)
        self._lock = threading.Lock()
        self._maxsize = maxsize
        self._created = 0

    def _new_connection(self) -> pyodbc.Connection:
        conn = pyodbc.connect(build_connection_string(), autocommit=True)
        return conn

    def acquire(self, autocommit: bool = True) -> pyodbc.Connection:
        try:
            conn = self._pool.get_nowait()
            try:
                conn.cursor().execute("SELECT 1")
                conn.autocommit = autocommit
                return conn
            except Exception:
                pass
        except queue.Empty:
            pass
        with self._lock:
            conn = self._new_connection()
            conn.autocommit = autocommit
            return conn

    def release(self, conn: pyodbc.Connection) -> None:
        try:
            if not self._pool.full():
                conn.autocommit = True
                self._pool.put_nowait(conn)
            else:
                conn.close()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass


_pool: _ConnectionPool | None = None
_pool_lock = threading.Lock()


def _get_pool() -> _ConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                try:
                    size = get_settings().database.pool_size
                except Exception:
                    size = 10
                _pool = _ConnectionPool(maxsize=size)
    return _pool


TESTSTEPS_TABLE_NAME = "TestSteps"
TESTSTEPS_OPTIONAL_COMPAT_COLUMNS = {
    "assertion_type": "NVARCHAR(MAX) NULL",
    "positional_hint": "NVARCHAR(50) NULL",
    "confidence_score": "FLOAT NULL",
}


def _sanitize_table_name(name: str) -> str:
    sanitized = re.sub(r"[ \-]+", "_", str(name or ""))
    sanitized = re.sub(r"[^\w]", "", sanitized)
    return sanitized


def _legacy_teststeps_table_name(project_name: str | None, module_name: str | None, testcase_name: str) -> str:
    if project_name and module_name:
        proj_part = _sanitize_table_name(project_name)
        mod_part = _sanitize_table_name(module_name)
        tc_part = _sanitize_table_name(testcase_name)
        table_name = f"{proj_part}_{mod_part}_{tc_part}"
        if len(table_name) > 128:
            available_for_tc = 128 - len(f"{proj_part[:30]}_{mod_part[:30]}_") - 1
            tc_part = tc_part[:available_for_tc] if available_for_tc > 0 else tc_part[:50]
            table_name = f"{proj_part[:30]}_{mod_part[:30]}_{tc_part}"
        return table_name
    return _sanitize_table_name(testcase_name)


def _escape_identifier(identifier: str) -> str:
    return str(identifier).replace("]", "]]")


def _table_exists(cursor, table_name: str, schema_name: str = "dbo") -> bool:
    cursor.execute(
        """
        SELECT 1
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
        """,
        (schema_name, table_name),
    )
    return cursor.fetchone() is not None


def _table_columns(cursor, table_name: str, schema_name: str = "dbo") -> set[str]:
    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
        """,
        (schema_name, table_name),
    )
    return {str(row[0]) for row in cursor.fetchall()}


def ensure_teststeps_table(cursor) -> None:
    """Create or upgrade the consolidated TestSteps table without touching legacy tables."""
    if not _table_exists(cursor, TESTSTEPS_TABLE_NAME):
        cursor.execute(
            """
            CREATE TABLE [dbo].[TestSteps] (
                id INT IDENTITY PRIMARY KEY,
                testcase_id INT NOT NULL FOREIGN KEY REFERENCES [dbo].[TestCases](id) ON DELETE CASCADE,
                step_no INT,
                test_step_description NVARCHAR(MAX),
                element_name NVARCHAR(MAX),
                action_type NVARCHAR(100),
                xpath NVARCHAR(MAX),
                [values] NVARCHAR(MAX),
                expected_result NVARCHAR(MAX),
                actual_result NVARCHAR(MAX),
                status NVARCHAR(20) DEFAULT 'Not Executed',
                page NVARCHAR(255) NULL,
                positional_hint NVARCHAR(50) NULL,
                confidence_score FLOAT NULL,
                secondary_action NVARCHAR(50) NULL,
                secondary_value NVARCHAR(MAX) NULL
            )
            """
        )

    cursor.execute(
        """
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestSteps_testcase_id'
              AND object_id = OBJECT_ID(N'[dbo].[TestSteps]')
        )
        CREATE INDEX IX_TestSteps_testcase_id ON [dbo].[TestSteps](testcase_id)
        """
    )

    existing_columns = _table_columns(cursor, TESTSTEPS_TABLE_NAME)
    for column_name, definition in TESTSTEPS_OPTIONAL_COMPAT_COLUMNS.items():
        if column_name not in existing_columns:
            cursor.execute(f"ALTER TABLE [dbo].[TestSteps] ADD [{column_name}] {definition}")


def _coerce_step_value(step: dict, *keys: str, default=None):
    for key in keys:
        if key in step:
            return step.get(key)
    return default


def insert_teststep(cursor, *, testcase_id: int, step: dict) -> int | None:
    """Insert one step into the consolidated table and return the row id when available."""
    ensure_teststeps_table(cursor)
    cursor.execute(
        """
        INSERT INTO [dbo].[TestSteps] (
            testcase_id, step_no, test_step_description, element_name, action_type,
            xpath, [values], expected_result, actual_result, status, page,
            assertion_type, positional_hint, confidence_score, secondary_action, secondary_value
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(testcase_id),
            _coerce_step_value(step, "step_no"),
            _coerce_step_value(step, "test_step_description", "description", default=""),
            _coerce_step_value(step, "element_name", default=""),
            _coerce_step_value(step, "action_type", default=""),
            _coerce_step_value(step, "xpath", default=""),
            _coerce_step_value(step, "values", "value", default=""),
            _coerce_step_value(step, "expected_result", default=""),
            _coerce_step_value(step, "actual_result", default=""),
            _coerce_step_value(step, "status", default="Not Executed") or "Not Executed",
            _coerce_step_value(step, "page", default=None),
            _coerce_step_value(step, "assertion_type", default=None),
            _coerce_step_value(step, "positional_hint", default=None),
            _coerce_step_value(step, "confidence_score", "confidence", default=None),
            _coerce_step_value(step, "secondary_action", default=None),
            _coerce_step_value(step, "secondary_value", default=None),
        ),
    )
    try:
        return cursor.execute("SELECT CAST(SCOPE_IDENTITY() AS INT)").fetchone()[0]
    except Exception:
        return None


def replace_teststeps_for_testcase(cursor, *, testcase_id: int, steps: list[dict]) -> int:
    """Replace all consolidated steps for one TestCases.id."""
    ensure_teststeps_table(cursor)
    cursor.execute("DELETE FROM [dbo].[TestSteps] WHERE testcase_id = ?", (int(testcase_id),))
    inserted_count = 0
    for index, step in enumerate(steps, start=1):
        step_payload = dict(step)
        step_payload["step_no"] = step_payload.get("step_no") or index
        insert_teststep(cursor, testcase_id=int(testcase_id), step=step_payload)
        inserted_count += 1
    return inserted_count


def fetch_teststeps_for_testcase(cursor, testcase_id: int) -> list[dict]:
    """Fetch consolidated test steps for one TestCases.id."""
    if not _table_exists(cursor, TESTSTEPS_TABLE_NAME):
        return []

    columns = _table_columns(cursor, TESTSTEPS_TABLE_NAME)
    assertion_select = "ts.assertion_type" if "assertion_type" in columns else "CAST(NULL AS NVARCHAR(MAX)) AS assertion_type"
    positional_hint_select = "ts.positional_hint" if "positional_hint" in columns else "CAST(NULL AS NVARCHAR(50)) AS positional_hint"
    confidence_select = "ts.confidence_score" if "confidence_score" in columns else "CAST(NULL AS FLOAT) AS confidence_score"
    cursor.execute(
        f"""
        SELECT
            ts.id,
            tc.testcase_id AS tc_id,
            ts.step_no,
            ts.test_step_description,
            ts.element_name,
            ts.action_type,
            ts.xpath,
            ts.[values],
            ts.page,
            {assertion_select},
            {positional_hint_select},
            {confidence_select},
            ts.secondary_action,
            ts.secondary_value,
            ts.expected_result,
            ts.actual_result,
            ts.status
        FROM [dbo].[TestSteps] ts
        INNER JOIN [dbo].[TestCases] tc ON tc.id = ts.testcase_id
        WHERE ts.testcase_id = ?
        ORDER BY ts.step_no, ts.id
        """,
        (int(testcase_id),),
    )
    steps = []
    for row in cursor.fetchall():
        steps.append(
            {
                "id": row[0],
                "tc_id": row[1],
                "step_no": row[2],
                "test_step_description": row[3],
                "element_name": row[4],
                "action_type": row[5],
                "xpath": row[6],
                "values": row[7],
                "page": row[8],
                "assertion_type": row[9],
                "positional_hint": row[10],
                "confidence_score": row[11],
                "secondary_action": row[12],
                "secondary_value": row[13],
                "expected_result": row[14],
                "actual_result": row[15],
                "status": row[16],
            }
        )
    return steps


def fetch_legacy_teststeps_table(cursor, table_name: str) -> list[dict]:
    """Read a legacy per-testcase table without altering it."""
    if not _table_exists(cursor, table_name):
        return []

    columns = _table_columns(cursor, table_name)

    def expr(column_name: str, default_sql: str) -> str:
        return f"[{_escape_identifier(column_name)}]" if column_name in columns else f"{default_sql} AS [{column_name}]"

    escaped_table_name = _escape_identifier(table_name)
    order_expr = "[step_no]" if "step_no" in columns else ("[id]" if "id" in columns else "1")
    cursor.execute(
        f"""
        SELECT
            {expr("id", "CAST(NULL AS INT)")},
            {expr("tc_id", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("step_no", "CAST(NULL AS INT)")},
            {expr("test_step_description", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("element_name", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("action_type", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("xpath", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("values", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("page", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("assertion_type", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("secondary_action", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("secondary_value", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("expected_result", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("actual_result", "CAST(NULL AS NVARCHAR(MAX))")},
            {expr("status", "CAST(NULL AS NVARCHAR(20))")}
        FROM [dbo].[{escaped_table_name}]
        ORDER BY {order_expr}
        """
    )
    return [
        {
            "id": row[0],
            "tc_id": row[1],
            "step_no": row[2],
            "test_step_description": row[3],
            "element_name": row[4],
            "action_type": row[5],
            "xpath": row[6],
            "values": row[7],
            "page": row[8],
            "assertion_type": row[9],
            "secondary_action": row[10],
            "secondary_value": row[11],
            "expected_result": row[12],
            "actual_result": row[13],
            "status": row[14],
        }
        for row in cursor.fetchall()
    ]


def migrate_dynamic_tables_to_teststeps(*, dry_run: bool = True, replace_existing: bool = False, conn=None) -> dict:
    """
    Copy legacy per-testcase step tables into TestSteps.

    This migration is non-destructive: it does not drop, rename, or alter the legacy tables.
    """
    owns_connection = conn is None
    conn = conn or get_db_connection(autocommit=False)
    cursor = conn.cursor()
    summary = {
        "dry_run": dry_run,
        "replace_existing": replace_existing,
        "testcases_seen": 0,
        "tables_found": 0,
        "tables_missing": 0,
        "rows_to_copy": 0,
        "rows_copied": 0,
        "skipped_existing": 0,
        "errors": [],
    }

    try:
        ensure_teststeps_table(cursor)
        cursor.execute(
            """
            SELECT
                tc.id,
                tc.name,
                COALESCE(project_direct.name, project_from_module.name, NULL) AS project_name,
                COALESCE(module.module_name, NULL) AS module_name
            FROM [dbo].[TestCases] tc
            LEFT JOIN [dbo].[Modules] module ON module.id = tc.module_id
            LEFT JOIN [dbo].[Projects] project_direct ON project_direct.id = tc.project_id
            LEFT JOIN [dbo].[Projects] project_from_module ON project_from_module.id = module.project_id
            ORDER BY tc.id
            """
        )
        testcases = cursor.fetchall()
        summary["testcases_seen"] = len(testcases)

        for testcase_id, testcase_name, project_name, module_name in testcases:
            table_name = _legacy_teststeps_table_name(project_name, module_name, testcase_name)
            escaped_table_name = _escape_identifier(table_name)
            try:
                if not _table_exists(cursor, table_name):
                    summary["tables_missing"] += 1
                    continue

                summary["tables_found"] += 1
                source_columns = _table_columns(cursor, table_name)
                cursor.execute(f"SELECT COUNT(*) FROM [dbo].[{escaped_table_name}]")
                source_count = int(cursor.fetchone()[0] or 0)
                summary["rows_to_copy"] += source_count

                if dry_run or source_count == 0:
                    continue

                cursor.execute("SELECT COUNT(*) FROM [dbo].[TestSteps] WHERE testcase_id = ?", (int(testcase_id),))
                target_count = int(cursor.fetchone()[0] or 0)
                if target_count and not replace_existing:
                    summary["skipped_existing"] += 1
                    continue
                if target_count and replace_existing:
                    cursor.execute("DELETE FROM [dbo].[TestSteps] WHERE testcase_id = ?", (int(testcase_id),))

                def expr(column_name: str, default_sql: str) -> str:
                    return f"[{_escape_identifier(column_name)}]" if column_name in source_columns else default_sql

                assertion_expr = expr("assertion_type", "CAST(NULL AS NVARCHAR(MAX))")
                cursor.execute(
                    f"""
                    INSERT INTO [dbo].[TestSteps] (
                        testcase_id, step_no, test_step_description, element_name, action_type,
                        xpath, [values], expected_result, actual_result, status, page,
                        assertion_type, secondary_action, secondary_value
                    )
                    SELECT
                        ?,
                        {expr("step_no", "NULL")},
                        {expr("test_step_description", "CAST(NULL AS NVARCHAR(MAX))")},
                        {expr("element_name", "CAST(NULL AS NVARCHAR(MAX))")},
                        {expr("action_type", "CAST(NULL AS NVARCHAR(100))")},
                        {expr("xpath", "CAST(NULL AS NVARCHAR(MAX))")},
                        {expr("values", "CAST(NULL AS NVARCHAR(MAX))")},
                        {expr("expected_result", "CAST(NULL AS NVARCHAR(MAX))")},
                        {expr("actual_result", "CAST(NULL AS NVARCHAR(MAX))")},
                        COALESCE({expr("status", "CAST(NULL AS NVARCHAR(20))")}, 'Not Executed'),
                        {expr("page", "CAST(NULL AS NVARCHAR(255))")},
                        {assertion_expr},
                        {expr("secondary_action", "CAST(NULL AS NVARCHAR(50))")},
                        {expr("secondary_value", "CAST(NULL AS NVARCHAR(MAX))")}
                    FROM [dbo].[{escaped_table_name}]
                    ORDER BY {expr("step_no", "id")}
                    """,
                    (int(testcase_id),),
                )
                summary["rows_copied"] += source_count
            except Exception as exc:
                summary["errors"].append(
                    {
                        "testcase_id": int(testcase_id),
                        "testcase_name": testcase_name,
                        "table_name": table_name,
                        "error": str(exc),
                    }
                )

        if dry_run:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if owns_connection:
            conn.close()

    return summary


def ensure_audit_log_table(cursor) -> None:
    """Create AuditLog table if it does not exist."""
    cursor.execute(
        """
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_NAME = 'AuditLog'
        )
        CREATE TABLE [dbo].[AuditLog] (
            id         INT IDENTITY PRIMARY KEY,
            entity_type   NVARCHAR(50) NOT NULL,
            entity_id     INT NOT NULL,
            field_changed NVARCHAR(100) NULL,
            old_value     NVARCHAR(MAX) NULL,
            new_value     NVARCHAR(MAX) NULL,
            changed_by    NVARCHAR(255) NULL,
            changed_at    DATETIME DEFAULT GETUTCDATE()
        )
        """
    )


def write_audit_row(
    cursor,
    *,
    entity_type: str,
    entity_id: int,
    field_changed: str | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
    changed_by: str | None = None,
) -> None:
    """Insert one audit row.  Silently ignores errors so writes never block requests."""
    try:
        ensure_audit_log_table(cursor)
        cursor.execute(
            """
            INSERT INTO [dbo].[AuditLog]
                (entity_type, entity_id, field_changed, old_value, new_value, changed_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (entity_type, int(entity_id), field_changed, old_value, new_value, changed_by),
        )
    except Exception:
        pass


def fetch_audit_log(cursor, *, entity_type: str, entity_id: int, limit: int = 50) -> list[dict]:
    """Return recent audit rows for an entity."""
    try:
        ensure_audit_log_table(cursor)
        cursor.execute(
            """
            SELECT TOP (?) id, entity_type, entity_id, field_changed, old_value, new_value, changed_by, changed_at
            FROM [dbo].[AuditLog]
            WHERE entity_type = ? AND entity_id = ?
            ORDER BY changed_at DESC
            """,
            (limit, entity_type, int(entity_id)),
        )
        cols = [col[0] for col in cursor.description]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]
    except Exception:
        return []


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


def get_db_connection(autocommit: bool = True) -> pyodbc.Connection:
    return _get_pool().acquire(autocommit=autocommit)


def release_db_connection(conn: pyodbc.Connection) -> None:
    _get_pool().release(conn)


def check_db_connection() -> tuple[bool, str | None]:
    """Return whether the configured database is reachable."""
    try:
        conn = get_db_connection()
    except pyodbc.Error as exc:
        return False, str(exc)
    else:
        conn.close()
        return True, None
