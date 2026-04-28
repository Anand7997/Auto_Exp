from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from common.db import get_db_connection


logger = logging.getLogger(__name__)


FINAL_JOB_STATUSES = {"completed", "failed", "cancelled"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    if isinstance(value, str):
        normalized = value.strip().replace("Z", "+00:00")
        if not normalized:
            return None
        parsed = datetime.fromisoformat(normalized)
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    raise ValueError(f"Unsupported datetime value: {value!r}")


def _json_dump(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=True, default=str)


def _json_load(value: Any, fallback: Any) -> Any:
    if value in (None, ""):
        return fallback
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except Exception:
        return fallback


class ExecutionQueueService:
    """SQL Server-backed durable queue and execution-lab snapshot store."""

    def __init__(self, connection_factory: Callable[..., Any] | None = None):
        self._connection_factory = connection_factory or get_db_connection

    def _connect(self):
        try:
            return self._connection_factory(autocommit=False)
        except TypeError:
            return self._connection_factory()

    def ensure_schema(self) -> None:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            for statement in SQL_SERVER_SCHEMA:
                cursor.execute(statement)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            logger.exception("Failed to ensure execution queue schema")
            raise
        finally:
            conn.close()

    def enqueue_job(self, job_data: dict[str, Any]) -> uuid.UUID:
        job_id = uuid.UUID(str(job_data.get("job_id") or uuid.uuid4()))
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO dbo.execution_jobs (
                    job_id,
                    testcase_id,
                    suite_name,
                    executor_type,
                    environment_profile,
                    parameters_json,
                    priority,
                    scheduled_at,
                    max_retries,
                    submitted_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(job_id),
                    str(job_data["testcase_id"]),
                    str(job_data.get("suite_name") or ""),
                    str(job_data["executor_type"]).lower(),
                    str(job_data.get("environment_profile") or "default"),
                    _json_dump(job_data.get("parameters") or {}),
                    int(job_data.get("priority") or 5),
                    _parse_datetime(job_data.get("scheduled_at")),
                    int(job_data.get("max_retries") or 3),
                    job_data.get("submitted_by"),
                ),
            )
            conn.commit()
            return job_id
        except Exception:
            conn.rollback()
            logger.exception("Failed to enqueue execution job")
            raise
        finally:
            conn.close()

    def claim_next_job(
        self,
        *,
        agent_id: str | uuid.UUID,
        agent_capabilities: dict[str, Any] | None = None,
        lease_seconds: int = 300,
    ) -> dict[str, Any] | None:
        supported_executors = [
            str(item).lower()
            for item in (agent_capabilities or {}).get("supported_executors", [])
            if str(item).strip()
        ]
        executor_clause = ""
        executor_params: list[Any] = []
        if supported_executors:
            placeholders = ", ".join("?" for _ in supported_executors)
            executor_clause = f" AND executor_type IN ({placeholders})"
            executor_params.extend(supported_executors)

        query = f"""
            ;WITH next_job AS (
                SELECT TOP (1) job_id
                FROM dbo.execution_jobs WITH (UPDLOCK, READPAST, ROWLOCK)
                WHERE status IN ('queued', 'retry_pending')
                  AND (scheduled_at IS NULL OR scheduled_at <= SYSUTCDATETIME())
                  AND (leased_until IS NULL OR leased_until <= SYSUTCDATETIME())
                  {executor_clause}
                ORDER BY priority ASC, created_at ASC
            )
            UPDATE dbo.execution_jobs
               SET status = 'dispatched',
                   assigned_agent_id = ?,
                   started_at = COALESCE(started_at, SYSUTCDATETIME()),
                   leased_until = DATEADD(second, ?, SYSUTCDATETIME()),
                   updated_at = SYSUTCDATETIME()
            OUTPUT
                INSERTED.job_id,
                INSERTED.testcase_id,
                INSERTED.suite_name,
                INSERTED.executor_type,
                INSERTED.environment_profile,
                INSERTED.parameters_json,
                INSERTED.status,
                INSERTED.priority,
                INSERTED.retry_count,
                INSERTED.max_retries,
                INSERTED.submitted_by,
                INSERTED.created_at,
                INSERTED.scheduled_at,
                INSERTED.started_at,
                INSERTED.assigned_agent_id
            WHERE job_id IN (SELECT job_id FROM next_job)
        """
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(query, (*executor_params, str(agent_id), int(lease_seconds)))
            row = cursor.fetchone()
            conn.commit()
            return self._job_row_to_dict(row) if row else None
        except Exception:
            conn.rollback()
            logger.exception("Failed to claim execution job")
            raise
        finally:
            conn.close()

    def update_job_status(self, job_id: str | uuid.UUID, status: str, error: str | None = None) -> bool:
        normalized_status = str(status or "").strip().lower()
        if not normalized_status:
            raise ValueError("Job status is required")

        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE dbo.execution_jobs
                   SET status = ?,
                       last_error = ?,
                       completed_at = CASE WHEN ? = 1 THEN SYSUTCDATETIME() ELSE completed_at END,
                       leased_until = CASE WHEN ? = 1 THEN NULL ELSE leased_until END,
                       updated_at = SYSUTCDATETIME()
                 WHERE job_id = ?
                """,
                (
                    normalized_status,
                    error,
                    1 if normalized_status in FINAL_JOB_STATUSES else 0,
                    1 if normalized_status in FINAL_JOB_STATUSES else 0,
                    str(job_id),
                ),
            )
            changed = cursor.rowcount > 0
            conn.commit()
            return changed
        except Exception:
            conn.rollback()
            logger.exception("Failed to update execution job status")
            raise
        finally:
            conn.close()

    def register_agent(self, agent_data: dict[str, Any]) -> uuid.UUID:
        agent_id = uuid.UUID(str(agent_data.get("agent_id") or uuid.uuid4()))
        hostname = str(agent_data["hostname"]).strip()
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                IF EXISTS (SELECT 1 FROM dbo.execution_agents WHERE agent_id = ?)
                BEGIN
                    UPDATE dbo.execution_agents
                       SET hostname = ?,
                           ip_address = ?,
                           capabilities_json = ?,
                           status = COALESCE(NULLIF(?, ''), status),
                           last_heartbeat = SYSUTCDATETIME(),
                           updated_at = SYSUTCDATETIME()
                     WHERE agent_id = ?
                END
                ELSE
                BEGIN
                    INSERT INTO dbo.execution_agents (
                        agent_id,
                        hostname,
                        ip_address,
                        capabilities_json,
                        status,
                        last_heartbeat
                    ) VALUES (?, ?, ?, ?, COALESCE(NULLIF(?, ''), 'idle'), SYSUTCDATETIME())
                END
                """,
                (
                    str(agent_id),
                    hostname,
                    agent_data.get("ip_address"),
                    _json_dump(agent_data.get("capabilities") or {}),
                    str(agent_data.get("status") or ""),
                    str(agent_id),
                    str(agent_id),
                    hostname,
                    agent_data.get("ip_address"),
                    _json_dump(agent_data.get("capabilities") or {}),
                    str(agent_data.get("status") or ""),
                ),
            )
            conn.commit()
            return agent_id
        except Exception:
            conn.rollback()
            logger.exception("Failed to register execution agent")
            raise
        finally:
            conn.close()

    def update_agent_heartbeat(
        self,
        agent_id: str | uuid.UUID,
        *,
        status: str | None = None,
        current_job_id: str | uuid.UUID | None = None,
    ) -> bool:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE dbo.execution_agents
                   SET last_heartbeat = SYSUTCDATETIME(),
                       status = COALESCE(NULLIF(?, ''), status),
                       current_job_id = ?,
                       updated_at = SYSUTCDATETIME()
                 WHERE agent_id = ?
                """,
                (
                    status or "",
                    str(current_job_id) if current_job_id else None,
                    str(agent_id),
                ),
            )
            changed = cursor.rowcount > 0
            conn.commit()
            return changed
        except Exception:
            conn.rollback()
            logger.exception("Failed to update execution agent heartbeat")
            raise
        finally:
            conn.close()

    def sync_run_snapshot(self, snapshot: dict[str, Any]) -> None:
        run_id = str(snapshot.get("run_id") or "").strip()
        if not run_id:
            return

        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(1) FROM dbo.execution_lab_runs WHERE run_id = ?", (run_id,))
            exists = int((cursor.fetchone() or [0])[0] or 0) > 0
            params = self._snapshot_params(snapshot)
            if exists:
                cursor.execute(
                    """
                    UPDATE dbo.execution_lab_runs
                       SET status = ?,
                           submitted_by = ?,
                           agent_pool = ?,
                           environment_profile = ?,
                           priority = ?,
                           submitted_at = ?,
                           queued_at = ?,
                           started_at = ?,
                           completed_at = ?,
                           scheduled_at = ?,
                           next_retry_at = ?,
                           attempts = ?,
                           max_attempts = ?,
                           external_execution_id = ?,
                           snapshot_json = ?,
                           updated_at = SYSUTCDATETIME()
                     WHERE run_id = ?
                    """,
                    (*params[1:], run_id),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO dbo.execution_lab_runs (
                        run_id,
                        status,
                        submitted_by,
                        agent_pool,
                        environment_profile,
                        priority,
                        submitted_at,
                        queued_at,
                        started_at,
                        completed_at,
                        scheduled_at,
                        next_retry_at,
                        attempts,
                        max_attempts,
                        external_execution_id,
                        snapshot_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    params,
                )
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception("Failed to sync execution lab run snapshot")
            raise
        finally:
            conn.close()

    def load_run_snapshots(self, *, statuses: list[str] | None = None, limit: int = 250) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if statuses:
            normalized = [status.strip().lower() for status in statuses if status.strip()]
            if normalized:
                placeholders = ", ".join("?" for _ in normalized)
                clauses.append(f"status IN ({placeholders})")
                params.extend(normalized)

        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT TOP ({max(int(limit), 1)}) snapshot_json
              FROM dbo.execution_lab_runs
              {where_clause}
             ORDER BY updated_at DESC, submitted_at DESC
        """
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(query, params)
            snapshots = []
            for row in cursor.fetchall():
                loaded = _json_load(row[0], {})
                if isinstance(loaded, dict) and loaded.get("run_id"):
                    snapshots.append(loaded)
            return snapshots
        finally:
            conn.close()

    def _snapshot_params(self, snapshot: dict[str, Any]) -> tuple[Any, ...]:
        return (
            str(snapshot["run_id"]),
            str(snapshot.get("status") or "queued").lower(),
            snapshot.get("submitted_by"),
            snapshot.get("agent_pool"),
            snapshot.get("environment_profile"),
            snapshot.get("priority"),
            _parse_datetime(snapshot.get("submitted_at")),
            _parse_datetime(snapshot.get("queued_at")),
            _parse_datetime(snapshot.get("started_at")),
            _parse_datetime(snapshot.get("completed_at")),
            _parse_datetime(snapshot.get("scheduled_at")),
            _parse_datetime(snapshot.get("next_retry_at")),
            int(snapshot.get("attempts") or 0),
            int(snapshot.get("max_attempts") or 1),
            snapshot.get("external_execution_id"),
            _json_dump(snapshot),
        )

    def _job_row_to_dict(self, row) -> dict[str, Any]:
        return {
            "job_id": str(row[0]),
            "testcase_id": row[1],
            "suite_name": row[2],
            "executor_type": row[3],
            "environment_profile": row[4],
            "parameters": _json_load(row[5], {}),
            "status": row[6],
            "priority": row[7],
            "retry_count": row[8],
            "max_retries": row[9],
            "submitted_by": row[10],
            "created_at": row[11],
            "scheduled_at": row[12],
            "started_at": row[13],
            "assigned_agent_id": str(row[14]) if row[14] else None,
        }


SQL_SERVER_SCHEMA = [
    """
    IF OBJECT_ID('dbo.execution_jobs', 'U') IS NULL
    CREATE TABLE dbo.execution_jobs (
        job_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_execution_jobs PRIMARY KEY DEFAULT NEWID(),
        testcase_id NVARCHAR(255) NOT NULL,
        suite_name NVARCHAR(255) NULL,
        executor_type NVARCHAR(50) NOT NULL,
        environment_profile NVARCHAR(100) NOT NULL CONSTRAINT DF_execution_jobs_environment DEFAULT 'default',
        parameters_json NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_execution_jobs_status DEFAULT 'queued',
        priority INT NOT NULL CONSTRAINT DF_execution_jobs_priority DEFAULT 5,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_jobs_created DEFAULT SYSUTCDATETIME(),
        scheduled_at DATETIME2(3) NULL,
        started_at DATETIME2(3) NULL,
        completed_at DATETIME2(3) NULL,
        leased_until DATETIME2(3) NULL,
        retry_count INT NOT NULL CONSTRAINT DF_execution_jobs_retry_count DEFAULT 0,
        max_retries INT NOT NULL CONSTRAINT DF_execution_jobs_max_retries DEFAULT 3,
        assigned_agent_id UNIQUEIDENTIFIER NULL,
        submitted_by NVARCHAR(255) NULL,
        last_error NVARCHAR(MAX) NULL,
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_jobs_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_execution_jobs_executor CHECK (executor_type IN ('selenium', 'playwright', 'cypress', 'extreme')),
        CONSTRAINT CK_execution_jobs_status CHECK (status IN ('queued', 'retry_pending', 'dispatched', 'running', 'completed', 'failed', 'cancelled'))
    )
    """,
    """
    IF OBJECT_ID('dbo.execution_agents', 'U') IS NULL
    CREATE TABLE dbo.execution_agents (
        agent_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_execution_agents PRIMARY KEY DEFAULT NEWID(),
        hostname NVARCHAR(255) NOT NULL,
        ip_address NVARCHAR(64) NULL,
        capabilities_json NVARCHAR(MAX) NULL,
        last_heartbeat DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_heartbeat DEFAULT SYSUTCDATETIME(),
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_execution_agents_status DEFAULT 'idle',
        current_job_id UNIQUEIDENTIFIER NULL,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_execution_agents_status CHECK (status IN ('idle', 'busy', 'offline'))
    )
    """,
    """
    IF OBJECT_ID('dbo.execution_lab_runs', 'U') IS NULL
    CREATE TABLE dbo.execution_lab_runs (
        run_id NVARCHAR(100) NOT NULL CONSTRAINT PK_execution_lab_runs PRIMARY KEY,
        status NVARCHAR(50) NOT NULL,
        submitted_by NVARCHAR(255) NULL,
        agent_pool NVARCHAR(100) NULL,
        environment_profile NVARCHAR(100) NULL,
        priority NVARCHAR(50) NULL,
        submitted_at DATETIME2(3) NULL,
        queued_at DATETIME2(3) NULL,
        started_at DATETIME2(3) NULL,
        completed_at DATETIME2(3) NULL,
        scheduled_at DATETIME2(3) NULL,
        next_retry_at DATETIME2(3) NULL,
        attempts INT NOT NULL CONSTRAINT DF_execution_lab_runs_attempts DEFAULT 0,
        max_attempts INT NOT NULL CONSTRAINT DF_execution_lab_runs_max_attempts DEFAULT 1,
        external_execution_id NVARCHAR(255) NULL,
        snapshot_json NVARCHAR(MAX) NOT NULL,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_lab_runs_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_lab_runs_updated DEFAULT SYSUTCDATETIME()
    )
    """,
    """
    IF NOT EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE name = 'IX_execution_jobs_claim'
          AND object_id = OBJECT_ID('dbo.execution_jobs')
    )
    CREATE INDEX IX_execution_jobs_claim
    ON dbo.execution_jobs(status, scheduled_at, leased_until, priority, created_at)
    """,
    """
    IF NOT EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE name = 'IX_execution_agents_heartbeat'
          AND object_id = OBJECT_ID('dbo.execution_agents')
    )
    CREATE INDEX IX_execution_agents_heartbeat
    ON dbo.execution_agents(status, last_heartbeat)
    """,
    """
    IF NOT EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE name = 'IX_execution_lab_runs_status'
          AND object_id = OBJECT_ID('dbo.execution_lab_runs')
    )
    CREATE INDEX IX_execution_lab_runs_status
    ON dbo.execution_lab_runs(status, updated_at)
    """,
]
