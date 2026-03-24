from __future__ import annotations

import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from execution.lab_service import ExecutionLabService


class Clock:
    def __init__(self, current: datetime):
        self.current = current

    def now(self) -> datetime:
        return self.current

    def advance(self, *, seconds: int = 0, minutes: int = 0, days: int = 0) -> None:
        self.current = self.current + timedelta(seconds=seconds, minutes=minutes, days=days)


def build_service(tmp_path: Path, *, dispatcher, now_provider=None) -> ExecutionLabService:
    settings = SimpleNamespace(
        artifact_root=tmp_path / "artifacts",
        frontend_url="http://localhost:8081",
        app_env="test",
    )
    return ExecutionLabService(
        settings=settings,
        dispatcher=dispatcher,
        auto_start_worker=False,
        worker_interval_seconds=0.01,
        now_provider=now_provider,
    )


@pytest.fixture
def workspace_tmp_path() -> Path:
    path = Path(__file__).resolve().parent / ".tmp" / uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def wait_for_status(service: ExecutionLabService, run_id: str, expected: str, timeout: float = 2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = service.get_run(run_id)
        if run and run["status"] == expected:
            return run
        time.sleep(0.02)
    run = service.get_run(run_id)
    raise AssertionError(f"Run {run_id} did not reach status '{expected}'. Final state: {run}")


def test_submit_and_complete_run(workspace_tmp_path: Path):
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "external_execution_id": "exec-001",
            "summary": {"total": 1, "passed": 1, "failed": 0},
            "results": [
                {
                    "testcase_name": "TC_Login",
                    "testrun_id": "regression_TC_Login_TR001",
                    "result_id": "TC001_TR001",
                }
            ],
        },
    )

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Login"}], "selected_suites": []},
        user_email="qa@example.com",
    )

    assert run["status"] == "queued"
    service.process_pending_runs()
    completed = wait_for_status(service, run["run_id"], "completed")

    assert completed["external_execution_id"] == "exec-001"
    assert completed["summary"]["passed"] == 1
    assert completed["linked_result_ids"] == ["TC001_TR001"]
    assert completed["linked_testrun_ids"] == ["regression_TC_Login_TR001"]
    assert completed["artifacts"]
    assert service.find_run_by_reference("exec-001")["run_id"] == run["run_id"]
    assert service.find_run_by_reference("TC001_TR001")["run_id"] == run["run_id"]
    assert service.find_run_by_reference("regression_TC_Login_TR001")["run_id"] == run["run_id"]


def test_scheduled_run_waits_until_due(workspace_tmp_path: Path):
    clock = Clock(datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc))
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
        now_provider=clock.now,
    )

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Smoke"}], "selected_suites": []},
        user_email="qa@example.com",
        schedule_at=(clock.now() + timedelta(minutes=30)).isoformat(),
    )

    assert run["status"] == "scheduled"
    service.process_pending_runs()
    assert service.get_run(run["run_id"])["status"] == "scheduled"

    clock.advance(minutes=31)
    service.process_pending_runs()
    completed = wait_for_status(service, run["run_id"], "completed")
    assert completed["started_at"] is not None


def test_failed_run_retries_and_then_completes(workspace_tmp_path: Path):
    attempts = {"count": 0}

    def dispatcher(payload):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return {
                "success": False,
                "status": "failed",
                "error": "Transient grid failure",
            }
        return {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        }

    clock = Clock(datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc))
    service = build_service(workspace_tmp_path, dispatcher=dispatcher, now_provider=clock.now)

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Retry"}], "selected_suites": []},
        user_email="qa@example.com",
        retry_policy={"max_attempts": 2, "backoff_seconds": 0},
    )

    service.process_pending_runs()
    retry_pending = wait_for_status(service, run["run_id"], "retry_pending")
    assert retry_pending["attempts"] == 1

    clock.advance(seconds=6)
    service.process_pending_runs()
    completed = wait_for_status(service, run["run_id"], "completed")
    assert completed["attempts"] == 2


def test_cancel_queued_run(workspace_tmp_path: Path):
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
    )

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Cancel"}], "selected_suites": []},
        user_email="qa@example.com",
    )
    cancelled = service.cancel_run(run["run_id"], requested_by="qa@example.com", reason="Not needed")

    assert cancelled["status"] == "cancelled"
    service.process_pending_runs()
    assert service.get_run(run["run_id"])["status"] == "cancelled"


def test_dequeue_selected_testcases_from_pending_run(workspace_tmp_path: Path):
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
    )

    run = service.submit_run(
        payload={
            "test_cases": [
                {"name": "TC_One", "testcase_id": "TC_ONE", "result_id": "R1", "testrun_id": "TR1"},
                {"name": "TC_Two", "testcase_id": "TC_TWO", "result_id": "R2", "testrun_id": "TR2"},
            ],
            "selected_suites": [],
        },
        user_email="qa@example.com",
    )

    updated = service.dequeue_testcases(
        run["run_id"],
        [{"testcase_id": "TC_ONE", "result_id": "R1"}],
        requested_by="qa@example.com",
    )

    assert len(updated["removed"]) == 1
    assert updated["removed"][0]["name"] == "TC_One"
    assert updated["run"]["status"] == "queued"
    assert len(updated["run"]["payload"]["test_cases"]) == 1
    assert updated["run"]["payload"]["test_cases"][0]["name"] == "TC_Two"


def test_dequeue_last_testcase_cancels_pending_run(workspace_tmp_path: Path):
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
    )

    run = service.submit_run(
        payload={
            "test_cases": [
                {"name": "TC_Delete", "testcase_id": "TC_DELETE", "result_id": "R_DELETE", "testrun_id": "TR_DELETE"},
            ],
            "selected_suites": [],
        },
        user_email="qa@example.com",
    )

    updated = service.dequeue_testcases(
        run["run_id"],
        [{"testcase_id": "TC_DELETE", "result_id": "R_DELETE"}],
        requested_by="qa@example.com",
        reason="Deleted from queue",
    )

    assert len(updated["removed"]) == 1
    assert updated["run"]["status"] == "cancelled"
    assert updated["run"]["payload"]["test_cases"] == []


def test_prune_expired_artifacts(workspace_tmp_path: Path):
    clock = Clock(datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc))
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
        now_provider=clock.now,
    )

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Artifacts"}], "selected_suites": []},
        user_email="qa@example.com",
        artifact_policy={"retention_days": 1, "auto_cleanup": True},
    )
    service.process_pending_runs()
    completed = wait_for_status(service, run["run_id"], "completed")

    manifest_path = Path(completed["artifacts"][0]["path"])
    assert manifest_path.exists()

    clock.advance(days=2)
    result = service.prune_expired_artifacts()
    assert result["count"] == 1
    assert service.get_run(run["run_id"])["history"][-1]["status"] == "artifacts_pruned"


def test_sync_callback_receives_run_snapshots(workspace_tmp_path: Path):
    snapshots = []
    service = build_service(
        workspace_tmp_path,
        dispatcher=lambda payload: {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        },
    )
    service.set_sync_callback(lambda record: snapshots.append(record))

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Sync"}], "selected_suites": []},
        user_email="qa@example.com",
    )

    assert snapshots[-1]["run_id"] == run["run_id"]
    assert snapshots[-1]["status"] == "queued"

    service.process_pending_runs()
    wait_for_status(service, run["run_id"], "completed")

    statuses = {snapshot["status"] for snapshot in snapshots}
    assert "running" in statuses
    assert "completed" in statuses


def test_dispatch_payload_includes_execution_lab_metadata(workspace_tmp_path: Path):
    captured = {}

    def dispatcher(payload):
        captured.update(payload)
        return {
            "success": True,
            "status": "completed",
            "summary": {"total": 1, "passed": 1},
        }

    clock = Clock(datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc))
    service = build_service(workspace_tmp_path, dispatcher=dispatcher, now_provider=clock.now)

    run = service.submit_run(
        payload={"test_cases": [{"name": "TC_Metadata"}], "selected_suites": []},
        user_email="qa@example.com",
        agent_pool="shared-lab",
        environment_profile="default",
        schedule_at=(clock.now() + timedelta(minutes=15)).isoformat(),
        retry_policy={"max_attempts": 3, "backoff_seconds": 60},
        artifact_policy={"retention_days": 10, "auto_cleanup": True},
    )

    clock.advance(minutes=16)
    service.process_pending_runs()
    wait_for_status(service, run["run_id"], "completed")

    assert captured["run_id"] == run["run_id"]
    assert captured["agent_pool"] == "shared-lab"
    assert captured["environment_profile"] == "default"
    assert captured["attempt_number"] == 1
    assert captured["max_attempts"] == 3
    assert captured["artifact_retention_days"] == 10
    assert captured["auto_cleanup_artifacts"] is True
