from __future__ import annotations

from typing import Any

from common.types import ExecutionRequest
from config import get_settings
from execution.executors import (
    CypressTestExecutor,
    PlaywrightTestExecutor,
    SeleniumTestExecutor,
)
from execution.lab_service import ExecutionLabService


class ExecutionOrchestrator:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.execution_lab = ExecutionLabService(settings=self.settings)

    def available_executors(self) -> list[dict]:
        return [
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

    def create_executor(self, execution_request: ExecutionRequest, **kwargs):
        executor_type = execution_request.executor_type.lower()
        request_data = execution_request.request_data or {}
        if executor_type == "playwright":
            return PlaywrightTestExecutor(**kwargs)
        if executor_type == "cypress":
            kwargs.setdefault("headless", bool(request_data.get("headless", False)))
            return CypressTestExecutor(**kwargs)

        kwargs.setdefault("grid_url", self.settings.selenium_grid_url)
        kwargs.setdefault("headless", bool(request_data.get("headless", False)))
        kwargs.setdefault("enable_isolation", bool(request_data.get("enable_isolation", True)))
        return SeleniumTestExecutor(**kwargs)

    def configure_execution_lab(
        self,
        *,
        dispatcher=None,
        cancel_callback=None,
        sync_callback=None,
        auto_start_worker: bool = True,
    ) -> None:
        self.execution_lab.set_dispatcher(dispatcher)
        self.execution_lab.set_cancel_callback(cancel_callback)
        self.execution_lab.set_sync_callback(sync_callback)
        if auto_start_worker:
            self.execution_lab.start_background_processors()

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
