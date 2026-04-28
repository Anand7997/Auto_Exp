"""Wait utilities for the EXtreme native CDP engine."""

from __future__ import annotations

import time

from .cdp_client import CDPSession
from .dom_service import DOMService, ElementHandle


class WaitService:
    """Polling-based waits for the current page."""

    def __init__(self, session: CDPSession, dom: DOMService | None = None) -> None:
        self.session = session
        self.dom = dom or DOMService(session)

    def sleep(self, milliseconds: int) -> None:
        time.sleep(max(0, milliseconds) / 1000)

    def wait_for_selector(self, selector: str, *, timeout: float = 15.0, visible: bool = False) -> ElementHandle | None:
        return self.dom.wait_for_selector(selector, timeout=timeout, visible=visible)

    def wait_for_document_ready(self, *, timeout: float = 15.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            resp = self.session.send("Runtime.evaluate", {
                "expression": "document.readyState",
                "returnByValue": True,
            })
            if str(resp.result.get("result", {}).get("value", "")) == "complete":
                return
            time.sleep(0.2)
        raise TimeoutError(f"[EXTREME_NATIVE] Document readiness timed out after {timeout}s")