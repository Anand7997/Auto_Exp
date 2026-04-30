"""Wait utilities for the EXtreme native CDP engine.

Provides:
  - Static sleep
  - Selector polling (wait for element to appear / become visible)
  - Document readyState polling
  - Network idle detection (wait until no in-flight requests)
  - JavaScript expression polling
  - URL change detection
"""

from __future__ import annotations

import threading
import time
from typing import Any

from .cdp_client import CDPSession
from .dom_service import DOMService, ElementHandle


class WaitService:
    """Polling and event-based waits for the EXtreme native engine."""

    def __init__(self, session: CDPSession, dom: DOMService | None = None) -> None:
        self.session = session
        self.dom = dom or DOMService(session)

    # ------------------------------------------------------------------
    # Static sleep
    # ------------------------------------------------------------------

    def sleep(self, milliseconds: int) -> None:
        """Sleep for *milliseconds* (minimum 0)."""
        time.sleep(max(0, milliseconds) / 1000)

    # ------------------------------------------------------------------
    # Selector waits
    # ------------------------------------------------------------------

    def wait_for_selector(
        self,
        selector: str,
        *,
        timeout: float = 15.0,
        visible: bool = False,
    ) -> ElementHandle | None:
        """Poll until an element matching *selector* exists (and optionally is visible)."""
        return self.dom.wait_for_selector(selector, timeout=timeout, visible=visible)

    def wait_for_selector_hidden(
        self,
        selector: str,
        *,
        timeout: float = 15.0,
    ) -> bool:
        """Wait until the element is no longer visible or is removed."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            el = self.dom.query_selector(selector)
            if el is None or not el.is_visible():
                return True
            time.sleep(0.25)
        return False

    # ------------------------------------------------------------------
    # Document ready
    # ------------------------------------------------------------------

    def wait_for_document_ready(self, *, timeout: float = 15.0) -> None:
        """Poll document.readyState until 'complete'."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                resp = self.session.send("Runtime.evaluate", {
                    "expression": "document.readyState",
                    "returnByValue": True,
                })
                if str(resp.result.get("result", {}).get("value", "")) == "complete":
                    return
            except Exception:
                pass
            time.sleep(0.2)
        raise TimeoutError(f"[EXTREME_NATIVE] Document readiness timed out after {timeout}s")

    # ------------------------------------------------------------------
    # Network idle
    # ------------------------------------------------------------------

    def wait_for_network_idle(
        self,
        *,
        idle_time_ms: int = 500,
        timeout: float = 30.0,
    ) -> bool:
        """Wait until no network requests are in-flight for *idle_time_ms*.

        Uses the Network domain's requestWillBeSent / loadingFinished /
        loadingFailed events to track in-flight counts.
        """
        inflight = {"count": 0}
        last_activity = {"ts": time.monotonic()}
        lock = threading.Lock()

        def _on_sent(params: dict) -> None:
            with lock:
                inflight["count"] += 1
                last_activity["ts"] = time.monotonic()

        def _on_done(params: dict) -> None:
            with lock:
                inflight["count"] = max(0, inflight["count"] - 1)
                last_activity["ts"] = time.monotonic()

        self.session.on("Network.requestWillBeSent", _on_sent)
        self.session.on("Network.loadingFinished", _on_done)
        self.session.on("Network.loadingFailed", _on_done)

        try:
            deadline = time.monotonic() + timeout
            idle_threshold = idle_time_ms / 1000
            while time.monotonic() < deadline:
                with lock:
                    is_idle = inflight["count"] == 0
                    time_since = time.monotonic() - last_activity["ts"]
                if is_idle and time_since >= idle_threshold:
                    return True
                time.sleep(0.1)
            return False
        finally:
            self.session.off("Network.requestWillBeSent", _on_sent)
            self.session.off("Network.loadingFinished", _on_done)
            self.session.off("Network.loadingFailed", _on_done)

    # ------------------------------------------------------------------
    # JavaScript expression polling
    # ------------------------------------------------------------------

    def wait_for_function(
        self,
        expression: str,
        *,
        timeout: float = 15.0,
        poll_interval: float = 0.25,
    ) -> Any:
        """Poll a JS expression until it returns a truthy value."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                resp = self.session.send("Runtime.evaluate", {
                    "expression": expression,
                    "returnByValue": True,
                })
                value = resp.result.get("result", {}).get("value")
                if value:
                    return value
            except Exception:
                pass
            time.sleep(poll_interval)
        raise TimeoutError(
            f"[EXTREME_NATIVE] wait_for_function timed out after {timeout}s: {expression[:80]}"
        )

    # ------------------------------------------------------------------
    # URL change detection
    # ------------------------------------------------------------------

    def wait_for_url(
        self,
        url_substring: str,
        *,
        timeout: float = 15.0,
    ) -> str:
        """Wait until the current URL contains *url_substring*."""
        deadline = time.monotonic() + timeout
        lowered = url_substring.lower()
        while time.monotonic() < deadline:
            try:
                current = self.dom.get_document_url()
                if lowered in current.lower():
                    return current
            except Exception:
                pass
            time.sleep(0.25)
        raise TimeoutError(
            f"[EXTREME_NATIVE] URL did not contain '{url_substring}' within {timeout}s"
        )