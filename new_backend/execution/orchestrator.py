from __future__ import annotations

from typing import Any

from common.types import ExecutionRequest
from config import get_settings
from execution.executors import (
    CypressTestExecutor,
    PlaywrightTestExecutor,
    SeleniumTestExecutor,
)
from execution.extreme import ExtremeTestExecutor
from execution.lab_service import ExecutionLabService
from execution.queue_service import ExecutionQueueService


class ExecutionOrchestrator:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.execution_lab = ExecutionLabService(settings=self.settings)
        self.queue_service: ExecutionQueueService | None = None
        self._durable_queue_ready = False

    def available_executors(self) -> list[dict]:
        executors = [
            {
                "name": "selenium",
                "display_name": "Selenium WebDriver",
                "description": "Traditional Selenium WebDriver for cross-browser testing",
                "available": True,
                "browser_support": ["Chrome", "Firefox", "Edge", "Safari"],
                "features": ["Cross-browser", "Mature ecosystem", "Wide language support"],
            },
            {
                "name": "playwright",
                "display_name": "Playwright",
                "description": "Modern browser automation with faster execution and better reliability",
                "available": True,
                "browser_support": ["Chromium", "Firefox", "WebKit"],
                "features": ["Fast execution", "Auto-wait", "Network interception", "Mobile testing"],
            },
            {
                "name": "cypress",
                "display_name": "Cypress",
                "description": "Cypress E2E testing via the Cypress runner",
                "available": True,
                "browser_support": ["Chrome", "Electron", "Edge"],
                "features": ["Fast local runs", "Time travel debugging", "Network stubbing"],
            },
        ]
        executors.append(
            {
                "name": "extreme",
                "display_name": "EXtreme",
                "description": "Independent next-generation executor package with AI-first planning, selector intelligence, and strategy-driven execution",
                "available": True,
                "browser_support": ["Independent runtime", "Future hybrid engine"],
                "features": [
                    "Independent package",
                    "AI-native planning",
                    "Selector intelligence",
                    "Mode strategy engine",
                ],
            }
        )
        return executors

    def _create_selenium_executor(self, request_data: dict[str, Any], **kwargs):
        kwargs.setdefault("grid_url", self.settings.selenium_grid_url)
        kwargs.setdefault("headless", bool(request_data.get("headless", False)))
        kwargs.setdefault("enable_isolation", bool(request_data.get("enable_isolation", True)))
        return SeleniumTestExecutor(**kwargs)

    def _create_playwright_executor(self, **kwargs):
        return PlaywrightTestExecutor(**kwargs)

    def _create_cypress_executor(self, request_data: dict[str, Any], **kwargs):
        kwargs.setdefault("headless", bool(request_data.get("headless", False)))
        return CypressTestExecutor(**kwargs)

    def _create_extreme_executor(self, request_data: dict[str, Any], **kwargs):
        kwargs.setdefault("enable_ai_healing", bool(request_data.get("enable_ai_healing", True)))
        kwargs.setdefault("ai_native_mode", bool(request_data.get("ai_native_mode", True)))
        kwargs.setdefault(
            "enable_binary_intelligence",
            bool(request_data.get("enable_binary_intelligence", True)),
        )
        kwargs.setdefault("headless", bool(request_data.get("headless", False)))
        kwargs.setdefault("strategy_profile", str(request_data.get("strategy_profile") or "balanced"))
        kwargs.setdefault(
            "browser_name",
            str(request_data.get("browser_type") or request_data.get("browser_name") or "chromium"),
        )
        return ExtremeTestExecutor(**kwargs)

    def create_extreme_executor(self, execution_request: ExecutionRequest, **kwargs) -> ExtremeTestExecutor:
        request_data = execution_request.request_data or {}
        return self._create_extreme_executor(request_data, **kwargs)

    def create_executor(self, execution_request: ExecutionRequest, **kwargs):
        executor_type = execution_request.executor_type.lower()
        request_data = execution_request.request_data or {}
        if executor_type == "extreme":
            return self.create_extreme_executor(execution_request, **kwargs)
        if executor_type == "playwright":
            return self._create_playwright_executor(**kwargs)
        if executor_type == "cypress":
            return self._create_cypress_executor(request_data, **kwargs)

        return self._create_selenium_executor(request_data, **kwargs)

    def configure_execution_lab(
        self,
        *,
        dispatcher=None,
        cancel_callback=None,
        sync_callback=None,
        auto_start_worker: bool = True,
        durable_queue: bool = True,
    ) -> None:
        self.execution_lab.set_dispatcher(dispatcher)
        self.execution_lab.set_cancel_callback(cancel_callback)
        durable_sync = self._configure_durable_queue() if durable_queue else None

        def _sync_all(snapshot: dict[str, Any]) -> None:
            if durable_sync:
                durable_sync(snapshot)
            if sync_callback:
                sync_callback(snapshot)

        self.execution_lab.set_sync_callback(_sync_all if durable_sync or sync_callback else None)
        if auto_start_worker:
            self.execution_lab.start_background_processors()

    def _configure_durable_queue(self):
        if self._durable_queue_ready and self.queue_service:
            return self.queue_service.sync_run_snapshot

        try:
            self.queue_service = self.queue_service or ExecutionQueueService()
            self.queue_service.ensure_schema()
            restored = self.execution_lab.hydrate_from_snapshots(
                self.queue_service.load_run_snapshots(limit=250)
            )
            if restored["recovered"]:
                for run in self.execution_lab.list_runs(limit=250):
                    self.queue_service.sync_run_snapshot(run)
            self._durable_queue_ready = True
            print(
                "[EXECUTION_LAB] Durable queue ready "
                f"(restored={restored['restored']}, recovered={restored['recovered']})"
            )
            return self.queue_service.sync_run_snapshot
        except Exception as exc:
            print(f"[EXECUTION_LAB] Durable queue unavailable; continuing with in-memory lab: {exc}")
            self._durable_queue_ready = False
            return None

    def start(self, payload: dict[str, Any], user_email: str, **options) -> dict[str, Any]:
        return self.execution_lab.submit_run(payload=payload, user_email=user_email, **options)

    def cancel(self, run_id: str, **options) -> dict[str, Any]:
        return self.execution_lab.cancel_run(run_id, **options)

    def status(self, run_id: str) -> dict[str, Any] | None:
        return self.execution_lab.get_run(run_id)

    def find_by_reference(self, reference_id: str) -> dict[str, Any] | None:
        return self.execution_lab.find_run_by_reference(reference_id)

    def dequeue_testcases(self, run_id: str, references: list[dict[str, Any]], **options) -> dict[str, Any]:
        return self.execution_lab.dequeue_testcases(run_id, references, **options)

    def list(self, *, limit: int = 25, statuses: list[str] | None = None) -> list[dict[str, Any]]:
        return self.execution_lab.list_runs(limit=limit, statuses=statuses)

    def retry(self, run_id: str, requested_by: str) -> dict[str, Any]:
        return self.execution_lab.retry_run(run_id, requested_by=requested_by)

    def overview(self, *, recent_limit: int = 8) -> dict[str, Any]:
        return self.execution_lab.get_overview(recent_limit=recent_limit)

    def list_agent_pools(self) -> list[dict[str, Any]]:
        return self.execution_lab.list_agent_pools()

    def upsert_agent_pool(self, data: dict[str, Any]) -> dict[str, Any]:
        return self.execution_lab.upsert_agent_pool(data)

    def list_environment_profiles(self) -> list[dict[str, Any]]:
        return self.execution_lab.list_environment_profiles()

    def upsert_environment_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        return self.execution_lab.upsert_environment_profile(data)

    def prune_artifacts(self) -> dict[str, Any]:
        return self.execution_lab.prune_expired_artifacts()
