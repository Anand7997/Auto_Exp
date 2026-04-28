"""Executor implementations grouped under a single backend package."""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "CypressTestExecutor",
    "PlaywrightTestExecutor",
    "SeleniumTestExecutor",
]


def __getattr__(name: str) -> Any:
    if name == "CypressTestExecutor":
        return import_module(".cypress_executor", __name__).CypressTestExecutor
    if name == "PlaywrightTestExecutor":
        return import_module(".playwright_executor", __name__).PlaywrightTestExecutor
    if name == "SeleniumTestExecutor":
        return import_module(".selenium_executor", __name__).SeleniumTestExecutor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
