from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from execution.lab_service import ExecutionLabService
from execution.queue_service import ExecutionQueueService


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.statements = []
        self.rowcount = 1

    def execute(self, statement, params=None):
        self.statements.append((statement, params))
        return self

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows = list(self.rows)
        self.rows.clear()
        return rows


class FakeConnection:
    def __init__(self, rows=None):
        self.cursor_obj = FakeCursor(rows=rows)
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def build_lab(tmp_path: Path) -> ExecutionLabService:
    settings = SimpleNamespace(
        artifact_root=tmp_path / "artifacts",
        frontend_url="http://localhost:8081",
        app_env="test",
    )
    return ExecutionLabService(settings=settings, dispatcher=lambda payload: {"status": "completed"})


@pytest.fixture
def workspace_tmp_path() -> Path:
    path = Path(__file__).resolve().parent / ".tmp" / uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_enqueue_job_uses_sql_server_connection_and_json_payload():
    fake_conn = FakeConnection()
    service = ExecutionQueueService(connection_factory=lambda **_: fake_conn)

    job_id = service.enqueue_job(
        {
            "testcase_id": "TC-001",
            "suite_name": "Smoke",
            "executor_type": "selenium",
            "environment_profile": "qa",
            "parameters": {"browser": "chrome"},
            "priority": 2,
            "max_retries": 1,
            "submitted_by": "qa@example.com",
        }
    )

    statement, params = fake_conn.cursor_obj.statements[0]
    assert "INSERT INTO dbo.execution_jobs" in statement
    assert params[5] == json.dumps({"browser": "chrome"}, ensure_ascii=True, default=str)
    assert str(job_id) == params[0]
    assert fake_conn.commits == 1
    assert fake_conn.closed


def test_sync_run_snapshot_upserts_execution_lab_runs():
    fake_conn = FakeConnection(rows=[[0]])
    service = ExecutionQueueService(connection_factory=lambda **_: fake_conn)

    service.sync_run_snapshot(
        {
            "run_id": "run-123",
            "status": "queued",
            "submitted_by": "qa@example.com",
            "agent_pool": "shared-lab",
            "environment_profile": "default",
            "priority": "normal",
            "submitted_at": "2026-04-22T10:00:00+00:00",
            "attempts": 0,
            "max_attempts": 2,
            "payload": {"test_cases": [{"name": "TC_Login"}]},
        }
    )

    statements = fake_conn.cursor_obj.statements
    assert "SELECT COUNT(1) FROM dbo.execution_lab_runs" in statements[0][0]
    assert "INSERT INTO dbo.execution_lab_runs" in statements[1][0]
    assert statements[1][1][0] == "run-123"
    assert json.loads(statements[1][1][-1])["payload"]["test_cases"][0]["name"] == "TC_Login"


def test_hydrate_from_snapshots_restores_and_recovers_active_runs(workspace_tmp_path):
    service = build_lab(workspace_tmp_path)

    result = service.hydrate_from_snapshots(
        [
            {
                "run_id": "run-restart",
                "status": "running",
                "submitted_by": "qa@example.com",
                "agent_pool": "shared-lab",
                "environment_profile": "default",
                "priority": "normal",
                "submitted_at": "2026-04-22T10:00:00+00:00",
                "started_at": "2026-04-22T10:01:00+00:00",
                "attempts": 1,
                "max_attempts": 2,
                "payload": {"test_cases": [{"name": "TC_Login"}], "selected_suites": []},
            }
        ]
    )

    restored = service.get_run("run-restart")
    assert result == {"restored": 1, "recovered": 1}
    assert restored["status"] == "queued"
    assert restored["started_at"] is None
    assert restored["payload"]["test_cases"][0]["name"] == "TC_Login"
    assert restored["history"][-1]["message"] == "Recovered after backend restart; run returned to queue"
