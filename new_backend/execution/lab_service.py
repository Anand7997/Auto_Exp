from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from config import get_settings


DispatchCallback = Callable[[dict[str, Any]], dict[str, Any]]
CancelCallback = Callable[[str, str | None], bool]
SyncCallback = Callable[[dict[str, Any]], None]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        normalized = value.strip()
        if not normalized:
            return None
        normalized = normalized.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    raise ValueError("Invalid datetime value")


def _priority_value(label: str) -> int:
    mapping = {
        "critical": 0,
        "high": 10,
        "normal": 20,
        "medium": 20,
        "low": 30,
    }
    return mapping.get(str(label or "normal").strip().lower(), 20)


@dataclass
class AgentPoolRecord:
    name: str
    display_name: str
    description: str
    max_agents: int
    supports_streaming: bool = False
    supported_executors: list[str] = field(default_factory=lambda: ["selenium", "playwright", "cypress"])
    tags: list[str] = field(default_factory=list)
    active_run_ids: set[str] = field(default_factory=set)
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        active_runs = len(self.active_run_ids)
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "max_agents": self.max_agents,
            "supports_streaming": self.supports_streaming,
            "supported_executors": list(self.supported_executors),
            "tags": list(self.tags),
            "active_runs": active_runs,
            "available_agents": max(self.max_agents - active_runs, 0),
            "created_at": _to_iso(self.created_at),
            "updated_at": _to_iso(self.updated_at),
        }


@dataclass
class EnvironmentProfileRecord:
    name: str
    display_name: str
    description: str
    base_url: str | None = None
    variables: dict[str, Any] = field(default_factory=dict)
    execution_defaults: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "base_url": self.base_url,
            "variables": copy.deepcopy(self.variables),
            "execution_defaults": copy.deepcopy(self.execution_defaults),
            "created_at": _to_iso(self.created_at),
            "updated_at": _to_iso(self.updated_at),
        }


@dataclass
class ExecutionLabRun:
    run_id: str
    submitted_by: str
    payload: dict[str, Any]
    agent_pool: str
    environment_profile: str
    priority: str
    status: str
    submitted_at: datetime
    scheduled_at: datetime | None
    max_attempts: int
    backoff_seconds: int
    artifact_retention_days: int
    auto_cleanup_artifacts: bool
    attempts: int = 0
    queued_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    next_retry_at: datetime | None = None
    cancellation_requested_at: datetime | None = None
    cancellation_reason: str | None = None
    external_execution_id: str | None = None
    dispatch: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    linked_result_ids: list[str] = field(default_factory=list)
    linked_testrun_ids: list[str] = field(default_factory=list)
    error: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    manifest_dir: Path | None = None
    manifest_path: Path | None = None
    retry_of: str | None = None

    def sort_key(self) -> tuple[int, float]:
        queue_time = self.queued_at or self.submitted_at
        return (_priority_value(self.priority), queue_time.timestamp())

    @property
    def artifact_expires_at(self) -> str | None:
        if not self.completed_at:
            return None
        expires_at = self.completed_at + timedelta(days=self.artifact_retention_days)
        return _to_iso(expires_at)

    def to_dict(self, include_payload: bool = False) -> dict[str, Any]:
        record = {
            "run_id": self.run_id,
            "status": self.status,
            "submitted_by": self.submitted_by,
            "agent_pool": self.agent_pool,
            "environment_profile": self.environment_profile,
            "priority": self.priority,
            "submitted_at": _to_iso(self.submitted_at),
            "queued_at": _to_iso(self.queued_at),
            "started_at": _to_iso(self.started_at),
            "completed_at": _to_iso(self.completed_at),
            "scheduled_at": _to_iso(self.scheduled_at),
            "next_retry_at": _to_iso(self.next_retry_at),
            "cancellation_requested_at": _to_iso(self.cancellation_requested_at),
            "cancellation_reason": self.cancellation_reason,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "backoff_seconds": self.backoff_seconds,
            "artifact_retention_days": self.artifact_retention_days,
            "artifact_expires_at": self.artifact_expires_at,
            "auto_cleanup_artifacts": self.auto_cleanup_artifacts,
            "external_execution_id": self.external_execution_id,
            "dispatch": copy.deepcopy(self.dispatch),
            "summary": copy.deepcopy(self.summary),
            "artifacts": copy.deepcopy(self.artifacts),
            "linked_result_ids": list(self.linked_result_ids),
            "linked_testrun_ids": list(self.linked_testrun_ids),
            "error": self.error,
            "history": copy.deepcopy(self.history),
            "retry_of": self.retry_of,
            "test_cases_count": len(self.payload.get("test_cases", []) or []),
            "selected_suites_count": len(self.payload.get("selected_suites", []) or []),
        }
        if include_payload:
            record["payload"] = copy.deepcopy(self.payload)
        return record


class ExecutionLabService:
    def __init__(
        self,
        settings=None,
        dispatcher: DispatchCallback | None = None,
        cancel_callback: CancelCallback | None = None,
        sync_callback: SyncCallback | None = None,
        auto_start_worker: bool = False,
        worker_interval_seconds: float = 1.0,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._dispatcher = dispatcher
        self._cancel_callback = cancel_callback
        self._sync_callback = sync_callback
        self._worker_interval_seconds = worker_interval_seconds
        self._now_provider = now_provider or _utc_now
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._runs: dict[str, ExecutionLabRun] = {}
        self._agent_pools: dict[str, AgentPoolRecord] = {}
        self._environment_profiles: dict[str, EnvironmentProfileRecord] = {}
        self._artifact_root = Path(self.settings.artifact_root) / "execution_lab"
        self._artifact_root.mkdir(parents=True, exist_ok=True)
        self._seed_defaults()

        if auto_start_worker:
            self.start_background_processors()

    def _now(self) -> datetime:
        current = self._now_provider()
        return current if current.tzinfo else current.replace(tzinfo=timezone.utc)

    def set_dispatcher(self, dispatcher: DispatchCallback | None) -> None:
        self._dispatcher = dispatcher

    def set_cancel_callback(self, cancel_callback: CancelCallback | None) -> None:
        self._cancel_callback = cancel_callback

    def set_sync_callback(self, sync_callback: SyncCallback | None) -> None:
        self._sync_callback = sync_callback

    def hydrate_from_snapshots(self, snapshots: list[dict[str, Any]]) -> dict[str, Any]:
        """Restore persisted lab runs into memory during backend startup."""
        restored = 0
        recovered = 0
        now = self._now()
        with self._lock:
            for snapshot in snapshots:
                try:
                    run = self._run_from_snapshot(snapshot)
                except Exception as exc:
                    print(f"[EXECUTION_LAB] Skipping invalid persisted run snapshot: {exc}")
                    continue

                if run.status in {"dispatching", "running", "cancellation_requested"}:
                    run.status = "queued"
                    run.queued_at = now
                    run.started_at = None
                    run.cancellation_requested_at = None
                    run.cancellation_reason = None
                    self._add_history_locked(
                        run,
                        "queued",
                        message="Recovered after backend restart; run returned to queue",
                    )
                    recovered += 1

                self._runs[run.run_id] = run
                run.manifest_dir = self._artifact_root / run.run_id
                run.manifest_path = run.manifest_dir / "run.json"
                restored += 1

        return {"restored": restored, "recovered": recovered}

    def start_background_processors(self) -> None:
        with self._lock:
            if self._worker_thread and self._worker_thread.is_alive():
                return
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="execution-lab-worker",
                daemon=True,
            )
            self._worker_thread.start()

    def stop_background_processors(self) -> None:
        self._stop_event.set()
        worker = self._worker_thread
        if worker and worker.is_alive():
            worker.join(timeout=2)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.process_pending_runs()
                self.prune_expired_artifacts()
            except Exception as exc:
                print(f"[EXECUTION_LAB] Worker loop error: {exc}")
            self._stop_event.wait(self._worker_interval_seconds)

    def _seed_defaults(self) -> None:
        default_pools = [
            {
                "name": "shared-lab",
                "display_name": "Shared Lab",
                "description": "Balanced shared execution pool for day-to-day enterprise runs.",
                "max_agents": max(2, min(os.cpu_count() or 4, 4)),
                "supports_streaming": False,
                "tags": ["shared", "managed"],
            },
            {
                "name": "streaming-lab",
                "display_name": "Streaming Lab",
                "description": "Reserved pool for live-streamed runs and VNC-assisted triage.",
                "max_agents": 2,
                "supports_streaming": True,
                "tags": ["streaming", "triage"],
            },
            {
                "name": "headless-batch",
                "display_name": "Headless Batch",
                "description": "High-throughput pool for scheduled and retry-heavy batch execution.",
                "max_agents": max(3, min(os.cpu_count() or 6, 6)),
                "supports_streaming": False,
                "tags": ["batch", "retry"],
            },
        ]
        for pool in default_pools:
            self.upsert_agent_pool(pool)

        frontend_url = getattr(self.settings, "frontend_url", None)
        app_env = getattr(self.settings, "app_env", "single")
        default_profiles = [
            {
                "name": "default",
                "display_name": "Default",
                "description": "Baseline execution profile aligned to the shared lab.",
                "base_url": frontend_url,
                "variables": {"APP_ENV": app_env},
                "execution_defaults": {
                    "enable_streaming": False,
                    "enable_parallel": False,
                    "max_concurrent": 1,
                    "server_execution": True,
                },
            },
            {
                "name": "qa",
                "display_name": "QA",
                "description": "Managed QA environment profile for collaborative validation runs.",
                "base_url": frontend_url,
                "variables": {"TARGET_ENV": "qa"},
                "execution_defaults": {
                    "enable_streaming": False,
                    "enable_parallel": True,
                    "max_concurrent": 2,
                    "server_execution": True,
                },
            },
            {
                "name": "uat",
                "display_name": "UAT",
                "description": "UAT-ready profile with conservative execution defaults and longer retention.",
                "base_url": frontend_url,
                "variables": {"TARGET_ENV": "uat"},
                "execution_defaults": {
                    "enable_streaming": False,
                    "enable_parallel": False,
                    "max_concurrent": 1,
                    "server_execution": True,
                },
            },
        ]
        for profile in default_profiles:
            self.upsert_environment_profile(profile)

    def upsert_agent_pool(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("Agent pool name is required")

        with self._lock:
            existing = self._agent_pools.get(name)
            active_run_ids = existing.active_run_ids if existing else set()
            record = AgentPoolRecord(
                name=name,
                display_name=str(data.get("display_name") or name.replace("-", " ").title()).strip(),
                description=str(data.get("description") or "").strip(),
                max_agents=max(int(data.get("max_agents") or 1), 1),
                supports_streaming=bool(data.get("supports_streaming", False)),
                supported_executors=list(data.get("supported_executors") or ["selenium", "playwright", "cypress"]),
                tags=list(data.get("tags") or []),
                active_run_ids=active_run_ids,
                created_at=existing.created_at if existing else self._now(),
                updated_at=self._now(),
            )
            self._agent_pools[name] = record
            return record.to_dict()

    def list_agent_pools(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._agent_pools[name].to_dict() for name in sorted(self._agent_pools)]

    def upsert_environment_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("Environment profile name is required")

        with self._lock:
            existing = self._environment_profiles.get(name)
            record = EnvironmentProfileRecord(
                name=name,
                display_name=str(data.get("display_name") or name.replace("-", " ").title()).strip(),
                description=str(data.get("description") or "").strip(),
                base_url=data.get("base_url"),
                variables=copy.deepcopy(data.get("variables") or {}),
                execution_defaults=copy.deepcopy(data.get("execution_defaults") or {}),
                created_at=existing.created_at if existing else self._now(),
                updated_at=self._now(),
            )
            self._environment_profiles[name] = record
            return record.to_dict()

    def list_environment_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                self._environment_profiles[name].to_dict()
                for name in sorted(self._environment_profiles)
            ]

    def submit_run(
        self,
        payload: dict[str, Any],
        user_email: str,
        *,
        priority: str = "normal",
        schedule_at: str | datetime | None = None,
        agent_pool: str | None = None,
        environment_profile: str | None = None,
        retry_policy: dict[str, Any] | None = None,
        artifact_policy: dict[str, Any] | None = None,
        retry_of: str | None = None,
    ) -> dict[str, Any]:
        if not payload.get("test_cases"):
            raise ValueError("At least one test case is required")

        with self._lock:
            profile_name = environment_profile or "default"
            if profile_name not in self._environment_profiles:
                raise ValueError(f"Unknown environment profile: {profile_name}")

            pool_name = agent_pool or self._default_agent_pool_for_payload(payload)
            if pool_name not in self._agent_pools:
                raise ValueError(f"Unknown agent pool: {pool_name}")

            retry_policy = retry_policy or {}
            max_attempts = max(int(retry_policy.get("max_attempts") or 1), 1)
            raw_backoff_seconds = retry_policy.get("backoff_seconds")
            backoff_seconds = 30 if raw_backoff_seconds is None else max(int(raw_backoff_seconds), 0)
            artifact_policy = artifact_policy or {}
            retention_days = max(int(artifact_policy.get("retention_days") or 14), 1)
            auto_cleanup = bool(artifact_policy.get("auto_cleanup", True))

            scheduled_at = _parse_datetime(schedule_at)
            now = self._now()
            status = "scheduled" if scheduled_at and scheduled_at > now else "queued"
            queued_at = None if status == "scheduled" else now

            merged_payload = self._apply_environment_profile(
                payload=payload,
                profile=self._environment_profiles[profile_name],
                agent_pool=pool_name,
                user_email=user_email,
            )

            run = ExecutionLabRun(
                run_id=str(uuid.uuid4()),
                submitted_by=user_email,
                payload=merged_payload,
                agent_pool=pool_name,
                environment_profile=profile_name,
                priority=str(priority or "normal").strip().lower() or "normal",
                status=status,
                submitted_at=now,
                scheduled_at=scheduled_at,
                queued_at=queued_at,
                max_attempts=max_attempts,
                backoff_seconds=backoff_seconds,
                artifact_retention_days=retention_days,
                auto_cleanup_artifacts=auto_cleanup,
                retry_of=retry_of,
            )
            self._runs[run.run_id] = run
            self._add_history_locked(
                run,
                status,
                message="Run submitted to execution lab",
                actor=user_email,
            )
            self._sync_manifest_locked(run)
            return run.to_dict(include_payload=True)

    def list_runs(self, *, limit: int = 25, statuses: list[str] | None = None) -> list[dict[str, Any]]:
        with self._lock:
            normalized = {status.strip().lower() for status in (statuses or []) if status.strip()}
            runs = list(self._runs.values())
            if normalized:
                runs = [run for run in runs if run.status.lower() in normalized]
            runs.sort(key=lambda run: run.submitted_at, reverse=True)
            return [run.to_dict(include_payload=True) for run in runs[: max(limit, 1)]]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._runs.get(run_id)
            return run.to_dict(include_payload=True) if run else None

    def dequeue_testcases(
        self,
        run_id: str,
        references: list[dict[str, Any]],
        *,
        requested_by: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if not run:
                raise KeyError(f"Run not found: {run_id}")

            if run.status not in {"scheduled", "queued", "retry_pending"}:
                raise ValueError(f"Run {run_id} cannot be modified while in status '{run.status}'")

            normalized_refs = [ref for ref in (references or []) if isinstance(ref, dict)]
            if not normalized_refs:
                return {
                    "run": run.to_dict(include_payload=True),
                    "removed": [],
                }

            removed: list[dict[str, Any]] = []
            remaining: list[dict[str, Any]] = []
            for test_case in run.payload.get("test_cases", []) or []:
                if self._matches_testcase_reference(test_case, normalized_refs):
                    removed.append(copy.deepcopy(test_case))
                else:
                    remaining.append(test_case)

            if not removed:
                return {
                    "run": run.to_dict(include_payload=True),
                    "removed": [],
                }

            run.payload["test_cases"] = remaining
            if remaining:
                self._add_history_locked(
                    run,
                    run.status,
                    message=reason or f"Dequeued {len(removed)} testcase(s) for immediate execution",
                    actor=requested_by,
                )
            else:
                run.cancellation_requested_at = self._now()
                run.cancellation_reason = reason or "Dequeued for immediate execution"
                run.status = "cancelled"
                run.completed_at = self._now()
                pool = self._agent_pools.get(run.agent_pool)
                if pool:
                    pool.active_run_ids.discard(run.run_id)
                self._add_history_locked(
                    run,
                    "cancelled",
                    message=run.cancellation_reason,
                    actor=requested_by,
                )

            self._sync_manifest_locked(run)
            return {
                "run": run.to_dict(include_payload=True),
                "removed": removed,
            }

    def find_run_by_reference(self, reference_id: str) -> dict[str, Any] | None:
        token = str(reference_id or "").strip()
        if not token:
            return None

        with self._lock:
            runs = sorted(
                self._runs.values(),
                key=lambda run: run.submitted_at,
                reverse=True,
            )
            for run in runs:
                if self._matches_reference(run, token):
                    return run.to_dict(include_payload=True)
        return None

    def retry_run(self, run_id: str, requested_by: str) -> dict[str, Any]:
        with self._lock:
            original = self._runs.get(run_id)
            if not original:
                raise KeyError(f"Run not found: {run_id}")
            payload = copy.deepcopy(original.payload)
            retry_policy = {
                "max_attempts": original.max_attempts,
                "backoff_seconds": original.backoff_seconds,
            }
            artifact_policy = {
                "retention_days": original.artifact_retention_days,
                "auto_cleanup": original.auto_cleanup_artifacts,
            }

        return self.submit_run(
            payload=payload,
            user_email=requested_by,
            priority=original.priority,
            agent_pool=original.agent_pool,
            environment_profile=original.environment_profile,
            retry_policy=retry_policy,
            artifact_policy=artifact_policy,
            retry_of=run_id,
        )

    def cancel_run(self, run_id: str, *, requested_by: str | None = None, reason: str | None = None) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if not run:
                raise KeyError(f"Run not found: {run_id}")

            if run.status in {"completed", "failed", "cancelled"}:
                return run.to_dict(include_payload=True)

            run.cancellation_requested_at = self._now()
            run.cancellation_reason = reason or "Cancelled from execution lab"

            if run.status in {"scheduled", "queued", "retry_pending", "dispatching"}:
                run.status = "cancelled"
                run.completed_at = self._now()
                pool = self._agent_pools.get(run.agent_pool)
                if pool:
                    pool.active_run_ids.discard(run.run_id)
                self._add_history_locked(
                    run,
                    "cancelled",
                    message=run.cancellation_reason,
                    actor=requested_by,
                )
                self._sync_manifest_locked(run)
                return run.to_dict(include_payload=True)

            run.status = "cancellation_requested"
            self._add_history_locked(
                run,
                "cancellation_requested",
                message=run.cancellation_reason,
                actor=requested_by,
            )
            self._sync_manifest_locked(run)
            external_execution_id = run.external_execution_id

        if self._cancel_callback and external_execution_id:
            self._cancel_callback(external_execution_id, reason)

        return self.get_run(run_id) or {}

    def process_pending_runs(self) -> None:
        run_ids_to_dispatch: list[str] = []
        with self._lock:
            now = self._now()
            for run in self._runs.values():
                if run.status == "scheduled" and run.scheduled_at and run.scheduled_at <= now:
                    run.status = "queued"
                    run.queued_at = now
                    self._add_history_locked(run, "queued", message="Scheduled run is now due")
                    self._sync_manifest_locked(run)
                elif run.status == "retry_pending" and run.next_retry_at and run.next_retry_at <= now:
                    run.status = "queued"
                    run.queued_at = now
                    self._add_history_locked(run, "queued", message="Retry window opened")
                    self._sync_manifest_locked(run)

            queued_runs = sorted(
                [run for run in self._runs.values() if run.status == "queued"],
                key=lambda run: run.sort_key(),
            )

            available_by_pool = {
                name: max(pool.max_agents - len(pool.active_run_ids), 0)
                for name, pool in self._agent_pools.items()
            }

            for run in queued_runs:
                if available_by_pool.get(run.agent_pool, 0) <= 0:
                    continue
                pool = self._agent_pools[run.agent_pool]
                pool.active_run_ids.add(run.run_id)
                pool.updated_at = now
                available_by_pool[run.agent_pool] -= 1
                run.status = "dispatching"
                run.started_at = now
                run.attempts += 1
                self._add_history_locked(
                    run,
                    "dispatching",
                    message=f"Dispatching attempt {run.attempts} to pool '{run.agent_pool}'",
                )
                self._sync_manifest_locked(run)
                run_ids_to_dispatch.append(run.run_id)

        for run_id in run_ids_to_dispatch:
            thread = threading.Thread(
                target=self._dispatch_run,
                args=(run_id,),
                name=f"execution-lab-run-{run_id[:8]}",
                daemon=True,
            )
            thread.start()

    def prune_expired_artifacts(self) -> dict[str, Any]:
        pruned_runs: list[str] = []
        with self._lock:
            now = self._now()
            for run in self._runs.values():
                if not run.auto_cleanup_artifacts or not run.completed_at or not run.manifest_dir:
                    continue
                expires_at = run.completed_at + timedelta(days=run.artifact_retention_days)
                if expires_at > now or not run.manifest_dir.exists():
                    continue

                for child in sorted(run.manifest_dir.rglob("*"), reverse=True):
                    if child.is_file():
                        child.unlink(missing_ok=True)
                    elif child.is_dir():
                        child.rmdir()
                if run.manifest_dir.exists():
                    run.manifest_dir.rmdir()

                run.artifacts = [
                    {
                        "kind": "manifest",
                        "name": "Artifacts pruned",
                        "path": str(run.manifest_dir),
                        "pruned_at": _to_iso(now),
                    }
                ]
                self._add_history_locked(
                    run,
                    "artifacts_pruned",
                    message="Artifact retention window expired; artifacts pruned",
                )
                pruned_runs.append(run.run_id)
                self._sync_manifest_locked(run)

        return {"pruned_runs": pruned_runs, "count": len(pruned_runs)}

    def get_overview(self, *, recent_limit: int = 8) -> dict[str, Any]:
        with self._lock:
            counts: dict[str, int] = {}
            for run in self._runs.values():
                counts[run.status] = counts.get(run.status, 0) + 1

            recent_runs = sorted(
                self._runs.values(),
                key=lambda run: run.submitted_at,
                reverse=True,
            )[: max(recent_limit, 1)]

            scheduled_candidates = [
                run
                for run in self._runs.values()
                if run.status in {"scheduled", "retry_pending"}
                and (run.scheduled_at or run.next_retry_at)
            ]
            next_scheduled = None
            if scheduled_candidates:
                next_run = min(
                    scheduled_candidates,
                    key=lambda run: (run.scheduled_at or run.next_retry_at or self._now()).timestamp(),
                )
                next_scheduled = next_run.to_dict(include_payload=False)

            return {
                "counts": counts,
                "agent_pools": self.list_agent_pools(),
                "environment_profiles": self.list_environment_profiles(),
                "recent_runs": [run.to_dict(include_payload=False) for run in recent_runs],
                "next_scheduled_run": next_scheduled,
            }

    def _dispatch_run(self, run_id: str) -> None:
        with self._lock:
            run = self._runs.get(run_id)
            dispatcher = self._dispatcher
            if not run:
                return
            run.status = "running"
            self._add_history_locked(run, "running", message="Execution started in managed lab")
            self._sync_manifest_locked(run)
            payload = copy.deepcopy(run.payload)
            payload["run_id"] = run.run_id
            payload["submitted_by"] = run.submitted_by
            payload["agent_pool"] = run.agent_pool
            payload["environment_profile"] = run.environment_profile
            payload["priority"] = run.priority
            payload["scheduled_at"] = _to_iso(run.scheduled_at)
            payload["attempt_number"] = run.attempts
            payload["max_attempts"] = run.max_attempts
            payload["retry_of"] = run.retry_of
            payload["retry_backoff_seconds"] = run.backoff_seconds
            payload["artifact_retention_days"] = run.artifact_retention_days
            payload["artifact_expires_at"] = _to_iso(
                run.completed_at + timedelta(days=run.artifact_retention_days)
            ) if run.completed_at else None
            payload["auto_cleanup_artifacts"] = run.auto_cleanup_artifacts

        if not dispatcher:
            outcome: dict[str, Any] = {
                "success": False,
                "status": "failed",
                "error": "Execution lab dispatcher is not configured",
            }
        else:
            try:
                outcome = dispatcher(payload) or {}
            except Exception as exc:
                outcome = {
                    "success": False,
                    "status": "failed",
                    "error": str(exc),
                }

        self._finalize_run(run_id, outcome)

    def _finalize_run(self, run_id: str, outcome: dict[str, Any]) -> None:
        with self._lock:
            run = self._runs.get(run_id)
            if not run:
                return

            pool = self._agent_pools.get(run.agent_pool)
            if pool:
                pool.active_run_ids.discard(run.run_id)
                pool.updated_at = self._now()

            normalized = self._normalize_outcome(run, outcome)
            run.external_execution_id = normalized["external_execution_id"]
            run.dispatch = normalized["dispatch"]
            run.summary = normalized["summary"]
            run.error = normalized["error"]
            run.artifacts = normalized["artifacts"]
            run.linked_result_ids = normalized["linked_result_ids"]
            run.linked_testrun_ids = normalized["linked_testrun_ids"]

            now = self._now()
            final_status = normalized["status"]

            if final_status == "failed" and run.attempts < run.max_attempts and run.status != "cancelled":
                retry_delay = max(run.backoff_seconds * max(run.attempts, 1), 5)
                run.status = "retry_pending"
                run.next_retry_at = now + timedelta(seconds=retry_delay)
                run.error = normalized["error"] or "Retry scheduled after failure"
                self._add_history_locked(
                    run,
                    "retry_pending",
                    message=f"Attempt {run.attempts} failed; retry scheduled in {retry_delay} seconds",
                )
            else:
                run.status = final_status
                run.completed_at = now
                run.next_retry_at = None
                self._add_history_locked(
                    run,
                    final_status,
                    message=normalized["message"],
                )

            self._sync_manifest_locked(run)

    def _normalize_outcome(self, run: ExecutionLabRun, outcome: dict[str, Any]) -> dict[str, Any]:
        status = str(outcome.get("status") or "").strip().lower()
        success = bool(outcome.get("success"))
        if not status:
            status = "completed" if success else "failed"

        if run.cancellation_requested_at and (outcome.get("cancelled") or status == "cancelled"):
            status = "cancelled"

        summary = copy.deepcopy(outcome.get("summary") or {})
        dispatch = copy.deepcopy(outcome.get("dispatch") or {})
        error = outcome.get("error")
        results = outcome.get("results") or []
        artifacts = self._collect_artifacts(run, outcome, results)
        linked_references = self._collect_linked_references(results)
        message = str(outcome.get("message") or self._default_message_for_status(status)).strip()

        return {
            "status": status,
            "external_execution_id": outcome.get("external_execution_id"),
            "dispatch": dispatch,
            "summary": summary,
            "error": error,
            "artifacts": artifacts,
            "linked_result_ids": linked_references["result_ids"],
            "linked_testrun_ids": linked_references["testrun_ids"],
            "message": message,
        }

    def _collect_artifacts(
        self,
        run: ExecutionLabRun,
        outcome: dict[str, Any],
        results: list[Any],
    ) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        if run.manifest_path:
            collected.append(
                {
                    "kind": "manifest",
                    "name": "Execution lab manifest",
                    "path": str(run.manifest_path),
                }
            )

        for artifact in outcome.get("artifacts") or []:
            if isinstance(artifact, dict):
                collected.append(copy.deepcopy(artifact))

        for result in results:
            if not isinstance(result, dict):
                continue
            for key, kind in (
                ("allure_report_url", "report"),
                ("report_url", "report"),
                ("screenshot", "screenshot"),
                ("video_path", "video"),
                ("log_path", "log"),
            ):
                value = result.get(key)
                if value:
                    collected.append(
                        {
                            "kind": kind,
                            "name": f"{result.get('testcase_name') or result.get('testCase') or 'execution'} {key}",
                            "path": value,
                        }
                    )

        seen: set[tuple[str, str]] = set()
        unique: list[dict[str, Any]] = []
        for artifact in collected:
            locator = str(artifact.get("path") or artifact.get("url") or "")
            token = (str(artifact.get("kind") or ""), locator)
            if token in seen:
                continue
            seen.add(token)
            unique.append(artifact)
        return unique

    def _collect_linked_references(self, results: list[Any]) -> dict[str, list[str]]:
        result_ids: list[str] = []
        testrun_ids: list[str] = []
        seen_result_ids: set[str] = set()
        seen_testrun_ids: set[str] = set()

        def _append_unique(target: list[str], seen: set[str], value: Any) -> None:
            token = str(value or "").strip()
            if not token or token in seen:
                return
            seen.add(token)
            target.append(token)

        def _visit(node: Any) -> None:
            if isinstance(node, dict):
                _append_unique(result_ids, seen_result_ids, node.get("result_id"))
                _append_unique(testrun_ids, seen_testrun_ids, node.get("testrun_id"))
                for value in node.values():
                    if isinstance(value, (dict, list, tuple)):
                        _visit(value)
                return

            if isinstance(node, (list, tuple)):
                for item in node:
                    _visit(item)

        _visit(results)
        return {
            "result_ids": result_ids,
            "testrun_ids": testrun_ids,
        }

    def _matches_reference(self, run: ExecutionLabRun, reference_id: str) -> bool:
        if reference_id == run.run_id:
            return True
        if reference_id == (run.external_execution_id or ""):
            return True
        if reference_id in run.linked_result_ids:
            return True
        if reference_id in run.linked_testrun_ids:
            return True
        return False

    def _matches_testcase_reference(self, test_case: dict[str, Any], references: list[dict[str, Any]]) -> bool:
        testcase_id = str(test_case.get("testcase_id") or "").strip()
        result_id = str(test_case.get("result_id") or "").strip()
        testrun_id = str(test_case.get("testrun_id") or "").strip()
        testcase_name = str(test_case.get("name") or test_case.get("testcase_name") or "").strip()

        for reference in references:
            ref_result_id = str(reference.get("result_id") or "").strip()
            ref_testrun_id = str(reference.get("testrun_id") or "").strip()
            ref_testcase_id = str(reference.get("testcase_id") or "").strip()
            ref_testcase_name = str(reference.get("testcase_name") or "").strip()

            if ref_result_id and ref_result_id == result_id:
                return True
            if ref_testrun_id and ref_testrun_id == testrun_id:
                return True
            if ref_testcase_id and ref_testcase_id == testcase_id:
                return True
            if ref_testcase_name and ref_testcase_name == testcase_name:
                return True
        return False

    def _default_message_for_status(self, status: str) -> str:
        mapping = {
            "completed": "Execution completed successfully",
            "failed": "Execution failed",
            "cancelled": "Execution was cancelled",
        }
        return mapping.get(status, f"Execution status changed to {status}")

    def _apply_environment_profile(
        self,
        *,
        payload: dict[str, Any],
        profile: EnvironmentProfileRecord,
        agent_pool: str,
        user_email: str,
    ) -> dict[str, Any]:
        merged = copy.deepcopy(payload)
        execution_defaults = copy.deepcopy(profile.execution_defaults)
        for key, value in execution_defaults.items():
            merged.setdefault(key, value)

        merged.setdefault("environment_profile", profile.name)
        merged.setdefault("environment_context", copy.deepcopy(profile.variables))
        merged.setdefault("server_execution", True)
        merged["agent_pool"] = agent_pool

        test_cases = []
        for test_case in merged.get("test_cases", []) or []:
            enriched = copy.deepcopy(test_case)
            enriched.setdefault("environment_profile", profile.name)
            enriched.setdefault("submitted_by", user_email)
            test_cases.append(enriched)
        merged["test_cases"] = test_cases
        return merged

    def _default_agent_pool_for_payload(self, payload: dict[str, Any]) -> str:
        if payload.get("enable_streaming"):
            return "streaming-lab"
        if payload.get("enable_parallel"):
            return "headless-batch"
        return "shared-lab"

    def _add_history_locked(
        self,
        run: ExecutionLabRun,
        status: str,
        *,
        message: str,
        actor: str | None = None,
    ) -> None:
        run.history.append(
            {
                "timestamp": _to_iso(self._now()),
                "status": status,
                "message": message,
                "actor": actor,
            }
        )

    def _sync_manifest_locked(self, run: ExecutionLabRun) -> None:
        run_dir = self._artifact_root / run.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "run.json"
        snapshot = run.to_dict(include_payload=True)
        manifest_path.write_text(
            json.dumps(snapshot, indent=2),
            encoding="utf-8",
        )
        run.manifest_dir = run_dir
        run.manifest_path = manifest_path
        if self._sync_callback:
            try:
                self._sync_callback(snapshot)
            except Exception as exc:
                print(f"[EXECUTION_LAB] Sync callback error: {exc}")

    def _run_from_snapshot(self, snapshot: dict[str, Any]) -> ExecutionLabRun:
        payload = copy.deepcopy(snapshot.get("payload") or {})
        if not isinstance(payload, dict):
            payload = {}
        run_id = str(snapshot.get("run_id") or "").strip()
        if not run_id:
            raise ValueError("Persisted run snapshot is missing run_id")

        agent_pool = str(snapshot.get("agent_pool") or "shared-lab").strip() or "shared-lab"
        if agent_pool not in self._agent_pools:
            self.upsert_agent_pool(
                {
                    "name": agent_pool,
                    "display_name": agent_pool.replace("-", " ").title(),
                    "description": "Recovered persisted execution pool.",
                    "max_agents": 1,
                }
            )

        environment_profile = str(snapshot.get("environment_profile") or "default").strip() or "default"
        if environment_profile not in self._environment_profiles:
            self.upsert_environment_profile(
                {
                    "name": environment_profile,
                    "display_name": environment_profile.replace("-", " ").title(),
                    "description": "Recovered persisted execution environment.",
                    "variables": {},
                    "execution_defaults": {},
                }
            )

        return ExecutionLabRun(
            run_id=run_id,
            submitted_by=str(snapshot.get("submitted_by") or ""),
            payload=payload,
            agent_pool=agent_pool,
            environment_profile=environment_profile,
            priority=str(snapshot.get("priority") or "normal").strip().lower() or "normal",
            status=str(snapshot.get("status") or "queued").strip().lower() or "queued",
            submitted_at=_parse_datetime(snapshot.get("submitted_at")) or self._now(),
            scheduled_at=_parse_datetime(snapshot.get("scheduled_at")),
            queued_at=_parse_datetime(snapshot.get("queued_at")),
            started_at=_parse_datetime(snapshot.get("started_at")),
            completed_at=_parse_datetime(snapshot.get("completed_at")),
            next_retry_at=_parse_datetime(snapshot.get("next_retry_at")),
            cancellation_requested_at=_parse_datetime(snapshot.get("cancellation_requested_at")),
            cancellation_reason=snapshot.get("cancellation_reason"),
            max_attempts=max(int(snapshot.get("max_attempts") or 1), 1),
            backoff_seconds=max(int(snapshot.get("backoff_seconds") or 30), 0),
            artifact_retention_days=max(int(snapshot.get("artifact_retention_days") or 14), 1),
            auto_cleanup_artifacts=bool(snapshot.get("auto_cleanup_artifacts", True)),
            attempts=max(int(snapshot.get("attempts") or 0), 0),
            external_execution_id=snapshot.get("external_execution_id"),
            dispatch=copy.deepcopy(snapshot.get("dispatch") or {}),
            summary=copy.deepcopy(snapshot.get("summary") or {}),
            artifacts=copy.deepcopy(snapshot.get("artifacts") or []),
            linked_result_ids=list(snapshot.get("linked_result_ids") or []),
            linked_testrun_ids=list(snapshot.get("linked_testrun_ids") or []),
            error=snapshot.get("error"),
            history=copy.deepcopy(snapshot.get("history") or []),
            retry_of=snapshot.get("retry_of"),
        )
