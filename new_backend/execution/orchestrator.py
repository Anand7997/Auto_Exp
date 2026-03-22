from __future__ import annotations

from common.types import ExecutionRequest
from config import get_settings
from execution.executors import (
    CypressTestExecutor,
    PlaywrightTestExecutor,
    SeleniumTestExecutor,
)


class ExecutionOrchestrator:
    def __init__(self) -> None:
        self.settings = get_settings()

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
