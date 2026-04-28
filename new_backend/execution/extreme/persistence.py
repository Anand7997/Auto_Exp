"""Database persistence helpers for the EXtreme executor.

Covers:
  B1 — Selector history persistence (flush in-memory history → DB, warm up on start)
  C2 — CommandTraceEvent persistence (write step trace rows to DB)

All DB operations are best-effort: failures are logged but never propagate to
the caller so that a DB outage cannot break test execution.

Schema (auto-created on first use if the tables don't exist):

  extreme_selector_history
    selector_key        NVARCHAR(512) PRIMARY KEY
    attempts            INT
    successes           INT
    failures            INT
    stability_score     FLOAT
    average_confidence  FLOAT
    last_confidence     FLOAT
    confidence_trend    NVARCHAR(32)
    operation           NVARCHAR(128)
    updated_at          DATETIME DEFAULT GETDATE()

  extreme_command_trace
    id                  INT IDENTITY PRIMARY KEY
    execution_id        NVARCHAR(128)
    testcase_name       NVARCHAR(512)
    step_number         INT
    command_action      NVARCHAR(128)
    selector            NVARCHAR(1024)
    selector_strategy   NVARCHAR(64)
    status              NVARCHAR(32)
    duration_ms         FLOAT
    error_message       NVARCHAR(MAX)
    adapter_used        NVARCHAR(64)
    mode_selected       NVARCHAR(64)
    confidence          FLOAT
    healing_applied     BIT
    created_at          DATETIME DEFAULT GETDATE()
"""

from __future__ import annotations

import traceback
from typing import Any

# ---------------------------------------------------------------------------
# DB connection helper — reuse the shared project connection
# ---------------------------------------------------------------------------

def _get_connection():
    """Return a live pyodbc connection using the project's shared helper."""
    try:
        from common.db import get_db_connection
        return get_db_connection()
    except Exception:
        pass
    try:
        from common.db import build_connection_string
        import pyodbc
        return pyodbc.connect(build_connection_string())
    except Exception as exc:
        raise RuntimeError(f"[EXTREME_PERSIST] Cannot obtain DB connection: {exc}") from exc


# ---------------------------------------------------------------------------
# Schema bootstrap
# ---------------------------------------------------------------------------

_SELECTOR_HISTORY_DDL = """
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'extreme_selector_history'
)
BEGIN
    CREATE TABLE extreme_selector_history (
        selector_key       NVARCHAR(512)  NOT NULL PRIMARY KEY,
        attempts           INT            NOT NULL DEFAULT 0,
        successes          INT            NOT NULL DEFAULT 0,
        failures           INT            NOT NULL DEFAULT 0,
        stability_score    FLOAT          NOT NULL DEFAULT 0.5,
        average_confidence FLOAT          NOT NULL DEFAULT 0.5,
        last_confidence    FLOAT          NOT NULL DEFAULT 0.5,
        confidence_trend   NVARCHAR(32)   NOT NULL DEFAULT 'initializing',
        operation          NVARCHAR(128)  NOT NULL DEFAULT '',
        updated_at         DATETIME       NOT NULL DEFAULT GETDATE()
    )
END
"""

_COMMAND_TRACE_DDL = """
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'extreme_command_trace'
)
BEGIN
    CREATE TABLE extreme_command_trace (
        id               INT IDENTITY(1,1) PRIMARY KEY,
        execution_id     NVARCHAR(128)  NOT NULL,
        testcase_name    NVARCHAR(512)  NOT NULL DEFAULT '',
        step_number      INT            NOT NULL DEFAULT 0,
        command_action   NVARCHAR(128)  NOT NULL DEFAULT '',
        selector         NVARCHAR(1024) NOT NULL DEFAULT '',
        selector_strategy NVARCHAR(64)  NOT NULL DEFAULT '',
        status           NVARCHAR(32)   NOT NULL DEFAULT '',
        duration_ms      FLOAT          NOT NULL DEFAULT 0,
        error_message    NVARCHAR(MAX)  NOT NULL DEFAULT '',
        adapter_used     NVARCHAR(64)   NOT NULL DEFAULT '',
        mode_selected    NVARCHAR(64)   NOT NULL DEFAULT '',
        confidence       FLOAT          NOT NULL DEFAULT 0,
        healing_applied  BIT            NOT NULL DEFAULT 0,
        created_at       DATETIME       NOT NULL DEFAULT GETDATE()
    )
END
"""


def _ensure_schema(cursor) -> None:
    """Create EXtreme tables if they don't exist yet."""
    cursor.execute(_SELECTOR_HISTORY_DDL)
    cursor.execute(_COMMAND_TRACE_DDL)


# ---------------------------------------------------------------------------
# B1: Selector history persistence
# ---------------------------------------------------------------------------

def flush_selector_history(history_snapshot: dict[str, Any]) -> int:
    """Persist in-memory selector history to the database.

    Uses MERGE (upsert) so repeated flushes are idempotent.
    Returns the number of rows written (0 on failure).
    """
    if not history_snapshot:
        return 0

    written = 0
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        _ensure_schema(cursor)

        upsert_sql = """
MERGE extreme_selector_history AS target
USING (SELECT ? AS selector_key) AS source
ON target.selector_key = source.selector_key
WHEN MATCHED THEN
    UPDATE SET
        attempts           = ?,
        successes          = ?,
        failures           = ?,
        stability_score    = ?,
        average_confidence = ?,
        last_confidence    = ?,
        confidence_trend   = ?,
        operation          = ?,
        updated_at         = GETDATE()
WHEN NOT MATCHED THEN
    INSERT (selector_key, attempts, successes, failures,
            stability_score, average_confidence, last_confidence,
            confidence_trend, operation)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
"""
        for selector_key, data in history_snapshot.items():
            if not isinstance(data, dict):
                continue
            params = (
                # USING clause
                selector_key,
                # UPDATE SET
                int(data.get("attempts", 0)),
                int(data.get("successes", 0)),
                int(data.get("failures", 0)),
                float(data.get("stability_score", 0.5)),
                float(data.get("average_confidence", 0.5)),
                float(data.get("last_confidence", 0.5)),
                str(data.get("confidence_trend", "initializing"))[:32],
                str(data.get("operation", ""))[:128],
                # INSERT VALUES
                selector_key,
                int(data.get("attempts", 0)),
                int(data.get("successes", 0)),
                int(data.get("failures", 0)),
                float(data.get("stability_score", 0.5)),
                float(data.get("average_confidence", 0.5)),
                float(data.get("last_confidence", 0.5)),
                str(data.get("confidence_trend", "initializing"))[:32],
                str(data.get("operation", ""))[:128],
            )
            cursor.execute(upsert_sql, params)
            written += 1

        conn.commit()
        cursor.close()
        conn.close()
        print(f"[EXTREME_PERSIST] Flushed {written} selector history rows to DB")
    except Exception as exc:
        print(f"[EXTREME_PERSIST] flush_selector_history failed: {exc}")
        traceback.print_exc()

    return written


def load_selector_history() -> dict[str, Any]:
    """Load all selector history rows from the database.

    Returns a dict keyed by selector_key suitable for passing to
    SelectorResolutionService.load_history_snapshot().
    """
    result: dict[str, Any] = {}
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        _ensure_schema(cursor)

        cursor.execute("""
            SELECT selector_key, attempts, successes, failures,
                   stability_score, average_confidence, last_confidence,
                   confidence_trend, operation
            FROM extreme_selector_history
        """)
        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        for row in rows:
            result[row[0]] = {
                "selector_key": row[0],
                "attempts": row[1],
                "successes": row[2],
                "failures": row[3],
                "stability_score": row[4],
                "average_confidence": row[5],
                "last_confidence": row[6],
                "confidence_trend": row[7],
                "operation": row[8],
            }
        print(f"[EXTREME_PERSIST] Loaded {len(result)} selector history rows from DB")
    except Exception as exc:
        print(f"[EXTREME_PERSIST] load_selector_history failed: {exc}")
        traceback.print_exc()

    return result


# ---------------------------------------------------------------------------
# C2: CommandTraceEvent persistence
# ---------------------------------------------------------------------------

def persist_command_trace(
    execution_id: str,
    testcase_name: str,
    step_number: int,
    trace_event: dict[str, Any],
) -> bool:
    """Persist a single CommandTraceEvent row to the database.

    Returns True on success, False on failure.
    """
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        _ensure_schema(cursor)

        insert_sql = """
INSERT INTO extreme_command_trace
    (execution_id, testcase_name, step_number, command_action,
     selector, selector_strategy, status, duration_ms,
     error_message, adapter_used, mode_selected, confidence, healing_applied)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
        params = (
            str(execution_id or "")[:128],
            str(testcase_name or "")[:512],
            int(step_number or 0),
            str(trace_event.get("command_action") or trace_event.get("action") or "")[:128],
            str(trace_event.get("selector") or "")[:1024],
            str(trace_event.get("selector_strategy") or trace_event.get("strategy") or "")[:64],
            str(trace_event.get("status") or "")[:32],
            float(trace_event.get("duration_ms") or 0),
            str(trace_event.get("error_message") or trace_event.get("error") or ""),
            str(trace_event.get("adapter_used") or "")[:64],
            str(trace_event.get("mode_selected") or trace_event.get("mode") or "")[:64],
            float(trace_event.get("confidence") or 0),
            int(bool(trace_event.get("healing_applied", False))),
        )
        cursor.execute(insert_sql, params)
        conn.commit()
        cursor.close()
        conn.close()
        return True

    except Exception as exc:
        print(f"[EXTREME_PERSIST] persist_command_trace failed: {exc}")
        return False


def persist_command_trace_batch(
    execution_id: str,
    testcase_name: str,
    trace_events: list[dict[str, Any]],
) -> int:
    """Persist a batch of CommandTraceEvent rows in a single transaction.

    Returns the number of rows successfully written.
    """
    if not trace_events:
        return 0

    written = 0
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        _ensure_schema(cursor)

        insert_sql = """
INSERT INTO extreme_command_trace
    (execution_id, testcase_name, step_number, command_action,
     selector, selector_strategy, status, duration_ms,
     error_message, adapter_used, mode_selected, confidence, healing_applied)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
        for idx, event in enumerate(trace_events, 1):
            params = (
                str(execution_id or "")[:128],
                str(testcase_name or "")[:512],
                int(event.get("step_number") or idx),
                str(event.get("command_action") or event.get("action") or "")[:128],
                str(event.get("selector") or "")[:1024],
                str(event.get("selector_strategy") or event.get("strategy") or "")[:64],
                str(event.get("status") or "")[:32],
                float(event.get("duration_ms") or 0),
                str(event.get("error_message") or event.get("error") or ""),
                str(event.get("adapter_used") or "")[:64],
                str(event.get("mode_selected") or event.get("mode") or "")[:64],
                float(event.get("confidence") or 0),
                int(bool(event.get("healing_applied", False))),
            )
            cursor.execute(insert_sql, params)
            written += 1

        conn.commit()
        cursor.close()
        conn.close()
        print(f"[EXTREME_PERSIST] Persisted {written} command trace rows for execution {execution_id}")
    except Exception as exc:
        print(f"[EXTREME_PERSIST] persist_command_trace_batch failed: {exc}")
        traceback.print_exc()

    return written


def fetch_command_trace(execution_id: str) -> list[dict[str, Any]]:
    """Fetch all command trace rows for a given execution_id.

    Returns a list of dicts (empty on failure).
    """
    rows_out: list[dict[str, Any]] = []
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        _ensure_schema(cursor)

        cursor.execute("""
            SELECT id, execution_id, testcase_name, step_number, command_action,
                   selector, selector_strategy, status, duration_ms,
                   error_message, adapter_used, mode_selected, confidence,
                   healing_applied, created_at
            FROM extreme_command_trace
            WHERE execution_id = ?
            ORDER BY step_number ASC, id ASC
        """, (str(execution_id),))

        cols = [desc[0] for desc in cursor.description]
        for row in cursor.fetchall():
            rows_out.append(dict(zip(cols, row)))

        cursor.close()
        conn.close()
    except Exception as exc:
        print(f"[EXTREME_PERSIST] fetch_command_trace failed: {exc}")

    return rows_out
