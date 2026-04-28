"""Navigation helpers for the EXtreme native CDP engine."""

from __future__ import annotations

import threading
import time

from .cdp_client import CDPSession


class NavigationService:
    """Page navigation and browser-history helpers over CDP."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    def navigate(self, url: str, *, wait_until_ready: bool = True, timeout: float = 30.0) -> None:
        """Navigate to a URL and wait for the page to fully load.

        Uses Page.loadEventFired event to detect when the new page has
        finished loading, rather than polling document.readyState which
        can return 'complete' for the *previous* page immediately after
        Page.navigate is sent.
        """
        if wait_until_ready:
            load_event = threading.Event()

            def _on_load(params: dict) -> None:
                load_event.set()

            self.session.on("Page.loadEventFired", _on_load)
            try:
                self.session.send("Page.navigate", {"url": url})
                # Wait for the load event; fall back to readyState polling on timeout
                if not load_event.wait(timeout=timeout):
                    # Fallback: poll readyState
                    self._poll_ready_state(timeout=5.0)
            finally:
                self.session.off("Page.loadEventFired", _on_load)
        else:
            self.session.send("Page.navigate", {"url": url})

    def refresh(self, *, timeout: float = 30.0) -> None:
        load_event = threading.Event()

        def _on_load(params: dict) -> None:
            load_event.set()

        self.session.on("Page.loadEventFired", _on_load)
        try:
            self.session.send("Page.reload", {})
            if not load_event.wait(timeout=timeout):
                self._poll_ready_state(timeout=5.0)
        finally:
            self.session.off("Page.loadEventFired", _on_load)

    def go_back(self) -> None:
        self.session.send("Runtime.evaluate", {
            "expression": "history.back()",
            "returnByValue": True,
        })
        # Brief wait for navigation to start
        time.sleep(0.5)
        self._poll_ready_state(timeout=10.0)

    def go_forward(self) -> None:
        self.session.send("Runtime.evaluate", {
            "expression": "history.forward()",
            "returnByValue": True,
        })
        time.sleep(0.5)
        self._poll_ready_state(timeout=10.0)

    def current_url(self) -> str:
        resp = self.session.send("Runtime.evaluate", {
            "expression": "window.location.href",
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    def wait_for_load(self, *, timeout: float = 30.0) -> None:
        """Wait for the page to reach 'complete' readyState."""
        self._poll_ready_state(timeout=timeout)

    def _poll_ready_state(self, *, timeout: float = 15.0) -> None:
        """Poll document.readyState until 'complete'."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                resp = self.session.send("Runtime.evaluate", {
                    "expression": "document.readyState",
                    "returnByValue": True,
                })
                ready_state = str(resp.result.get("result", {}).get("value", ""))
                if ready_state == "complete":
                    return
            except Exception:
                pass
            time.sleep(0.25)
        # Don't raise — partial loads are acceptable; let element waits handle timeouts
