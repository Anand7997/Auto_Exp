"""Network helpers for the EXtreme native CDP engine.

Provides:
  - Network domain enable/disable
  - Request interception via Fetch domain (route, fulfill, abort)
  - Request/response event capture for the live execution panel
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from .cdp_client import CDPSession


@dataclass
class CapturedRequest:
    """A network request captured by the NetworkService."""

    request_id: str
    url: str
    method: str
    resource_type: str = ""
    status: int = 0
    status_text: str = ""
    response_headers: dict[str, str] = field(default_factory=dict)
    timing_ms: float = 0.0
    failed: bool = False
    error_text: str = ""


class NetworkService:
    """Network instrumentation and route interception over CDP."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session
        self._enabled = False
        self._fetch_enabled = False
        self._intercept_patterns: list[dict[str, Any]] = []
        self._intercept_handlers: dict[str, Callable] = {}
        self._captured: list[CapturedRequest] = []
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Enable / disable
    # ------------------------------------------------------------------

    def enable(self) -> None:
        """Enable the Network domain for request/response capture."""
        if self._enabled:
            return
        self.session.send("Network.enable", {})
        self.session.on("Network.requestWillBeSent", self._on_request)
        self.session.on("Network.responseReceived", self._on_response)
        self.session.on("Network.loadingFailed", self._on_failed)
        self._enabled = True

    def disable(self) -> None:
        if self._enabled:
            self.session.send("Network.disable", {})
            self._enabled = False
        if self._fetch_enabled:
            self.session.send("Fetch.disable", {})
            self._fetch_enabled = False

    # ------------------------------------------------------------------
    # Route interception (Fetch domain)
    # ------------------------------------------------------------------

    def intercept_route(
        self,
        url_pattern: str = "*",
        *,
        resource_type: str | None = None,
        handler: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        """Register a Fetch interception pattern.

        If *handler* is None, matched requests are continued unchanged.
        """
        pattern: dict[str, Any] = {"urlPattern": url_pattern}
        if resource_type:
            pattern["resourceType"] = resource_type
        self._intercept_patterns.append(pattern)

        if handler:
            self._intercept_handlers[url_pattern] = handler

        if not self._fetch_enabled:
            self.session.on("Fetch.requestPaused", self._on_fetch_paused)

        self.session.send("Fetch.enable", {
            "patterns": self._intercept_patterns,
            "handleAuthRequests": False,
        })
        self._fetch_enabled = True

    def fulfill_route(
        self,
        url_pattern: str = "*",
        *,
        status: int = 200,
        body: str = "{}",
        headers: dict[str, str] | None = None,
    ) -> None:
        """Register a route that returns a canned response."""
        response_headers = [
            {"name": k, "value": v}
            for k, v in (headers or {"Content-Type": "application/json"}).items()
        ]
        import base64 as _b64
        encoded_body = _b64.b64encode(body.encode()).decode()

        def _fulfill_handler(params: dict[str, Any]) -> None:
            self.session.send("Fetch.fulfillRequest", {
                "requestId": params["requestId"],
                "responseCode": status,
                "responseHeaders": response_headers,
                "body": encoded_body,
            })

        self.intercept_route(url_pattern, handler=_fulfill_handler)

    def abort_route(self, url_pattern: str = "*", *, reason: str = "Failed") -> None:
        """Register a route that aborts matching requests."""
        def _abort_handler(params: dict[str, Any]) -> None:
            self.session.send("Fetch.failRequest", {
                "requestId": params["requestId"],
                "errorReason": reason,
            })

        self.intercept_route(url_pattern, handler=_abort_handler)

    # ------------------------------------------------------------------
    # Captured requests (for live panel)
    # ------------------------------------------------------------------

    def get_captured_requests(self, *, clear: bool = False) -> list[CapturedRequest]:
        """Return a copy of all captured network requests."""
        with self._lock:
            snapshot = list(self._captured)
            if clear:
                self._captured.clear()
        return snapshot

    def clear_captured(self) -> None:
        with self._lock:
            self._captured.clear()

    # ------------------------------------------------------------------
    # Internal event handlers
    # ------------------------------------------------------------------

    def _on_request(self, params: dict[str, Any]) -> None:
        request = params.get("request", {})
        entry = CapturedRequest(
            request_id=params.get("requestId", ""),
            url=request.get("url", ""),
            method=request.get("method", ""),
            resource_type=params.get("type", ""),
        )
        with self._lock:
            self._captured.append(entry)

    def _on_response(self, params: dict[str, Any]) -> None:
        response = params.get("response", {})
        rid = params.get("requestId", "")
        with self._lock:
            for entry in reversed(self._captured):
                if entry.request_id == rid:
                    entry.status = response.get("status", 0)
                    entry.status_text = response.get("statusText", "")
                    entry.response_headers = {
                        h["name"]: h.get("value", "")
                        for h in response.get("headers", {}).items()
                    } if isinstance(response.get("headers"), dict) else {}
                    entry.timing_ms = response.get("timing", {}).get("receiveHeadersEnd", 0)
                    break

    def _on_failed(self, params: dict[str, Any]) -> None:
        rid = params.get("requestId", "")
        with self._lock:
            for entry in reversed(self._captured):
                if entry.request_id == rid:
                    entry.failed = True
                    entry.error_text = params.get("errorText", "")
                    break

    def _on_fetch_paused(self, params: dict[str, Any]) -> None:
        """Handle a Fetch.requestPaused event."""
        request = params.get("request", {})
        url = request.get("url", "")

        # Find the first matching handler
        for pattern, handler in self._intercept_handlers.items():
            if pattern == "*" or pattern in url:
                try:
                    handler(params)
                except Exception:
                    # On handler error, continue the request
                    self.session.send("Fetch.continueRequest", {
                        "requestId": params["requestId"],
                    })
                return

        # No handler matched — continue unchanged
        self.session.send("Fetch.continueRequest", {
            "requestId": params["requestId"],
        })