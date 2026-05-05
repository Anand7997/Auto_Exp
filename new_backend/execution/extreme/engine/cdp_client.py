"""Low-level Chrome DevTools Protocol (CDP) WebSocket client for EXtreme.

This module provides direct communication with any Chromium/Firefox browser
that exposes a CDP-compatible debugging endpoint, without depending on
Selenium, Playwright, or any third-party automation library.

Features:
  - Async-safe but synchronous API (uses a background event loop thread)
  - Automatic message ID management
  - Event subscriptions (DOM, Network, Page, Runtime, etc.)
  - Session multiplexing for frames/workers
  - Connection health monitoring
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable

import websocket  # websocket-client library (already in requirements)


_NEXT_MSG_ID = 0
_MSG_ID_LOCK = threading.Lock()


def _next_id() -> int:
    global _NEXT_MSG_ID
    with _MSG_ID_LOCK:
        _NEXT_MSG_ID += 1
        return _NEXT_MSG_ID


@dataclass
class CDPResponse:
    """Wraps a single CDP response."""

    msg_id: int
    result: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class CDPSession:
    """A CDP session bound to a specific target (page / frame / worker).

    For the browser-level connection, ``session_id`` is ``None``.
    For a target page, ``session_id`` is the value from ``Target.attachToTarget``.
    """

    def __init__(self, client: "CDPClient", session_id: str | None = None) -> None:
        self._client = client
        self.session_id = session_id

    def send(self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 30.0) -> CDPResponse:
        return self._client.send(method, params, session_id=self.session_id, timeout=timeout)

    def on(self, event: str, callback: Callable[[dict[str, Any]], None]) -> None:
        self._client.on(event, callback, session_id=self.session_id)

    def off(self, event: str, callback: Callable[[dict[str, Any]], None]) -> None:
        self._client.off(event, callback, session_id=self.session_id)


class CDPClient:
    """WebSocket-based CDP client.

    Usage::

        client = CDPClient("ws://127.0.0.1:PORT/devtools/browser/UUID")
        client.connect()

        # Get the first page target and attach
        targets = client.send("Target.getTargets").result["targetInfos"]
        page_target = next(t for t in targets if t["type"] == "page")
        session_id = client.send("Target.attachToTarget", {
            "targetId": page_target["targetId"],
            "flatten": True,
        }).result["sessionId"]

        page = CDPSession(client, session_id)
        page.send("Page.enable")
        page.send("Page.navigate", {"url": "https://example.com"})
        client.close()
    """

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._ws: websocket.WebSocket | None = None
        self._closed = False

        self._pending: dict[int, CDPResponse | None] = {}
        self._pending_events: dict[int, threading.Event] = {}
        self._event_callbacks: dict[str, dict[str | None, list[Callable]]] = defaultdict(lambda: defaultdict(list))

        self._recv_thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self, timeout: float = 15.0) -> None:
        """Open the WebSocket connection and start the receive loop."""
        if self._ws is not None:
            return

        self._ws = websocket.create_connection(
            self.ws_url,
            timeout=timeout,
            enable_multithread=True,
        )
        self._closed = False
        self._recv_thread = threading.Thread(target=self._receive_loop, daemon=True, name="cdp-recv")
        self._recv_thread.start()
        print(f"[EXTREME_CDP] Connected to {self.ws_url}")

    def close(self) -> None:
        """Close the WebSocket connection."""
        self._closed = True
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._recv_thread and self._recv_thread.is_alive():
            self._recv_thread.join(timeout=3)
        print("[EXTREME_CDP] Connection closed")

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._closed

    # ------------------------------------------------------------------
    # Send / receive
    # ------------------------------------------------------------------

    def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = 30.0,
    ) -> CDPResponse:
        """Send a CDP command and wait for the response."""
        if not self.connected:
            raise RuntimeError("[EXTREME_CDP] Not connected")

        msg_id = _next_id()
        payload: dict[str, Any] = {"id": msg_id, "method": method}
        if params:
            payload["params"] = params
        if session_id:
            payload["sessionId"] = session_id

        event = threading.Event()
        with self._lock:
            self._pending[msg_id] = None
            self._pending_events[msg_id] = event

        if self._ws is None:
            raise RuntimeError("[EXTREME_CDP] WebSocket disconnected before send")
        self._ws.send(json.dumps(payload))

        if not event.wait(timeout=timeout):
            with self._lock:
                self._pending.pop(msg_id, None)
                self._pending_events.pop(msg_id, None)
            raise TimeoutError(
                f"[EXTREME_CDP] Timeout waiting for response to {method} (id={msg_id}, {timeout}s)"
            )

        with self._lock:
            response = self._pending.pop(msg_id, None)
            self._pending_events.pop(msg_id, None)

        if response is None:
            raise RuntimeError(f"[EXTREME_CDP] No response received for {method} (id={msg_id})")
        return response

    def on(self, event: str, callback: Callable[[dict[str, Any]], None], session_id: str | None = None) -> None:
        """Subscribe to a CDP event."""
        self._event_callbacks[event][session_id].append(callback)

    def off(self, event: str, callback: Callable[[dict[str, Any]], None], session_id: str | None = None) -> None:
        """Unsubscribe from a CDP event."""
        try:
            self._event_callbacks[event][session_id].remove(callback)
        except (KeyError, ValueError):
            pass

    # ------------------------------------------------------------------
    # Receive loop
    # ------------------------------------------------------------------

    def _receive_loop(self) -> None:
        """Background thread that reads CDP messages and dispatches them."""
        while not self._closed:
            try:
                if self._ws is None:
                    break
                raw = self._ws.recv()
                if not raw:
                    continue
                msg = json.loads(raw)
                self._dispatch(msg)
            except websocket.WebSocketTimeoutException:
                # Idle socket read timeout is expected; keep the session alive.
                continue
            except websocket.WebSocketConnectionClosedException:
                break
            except Exception:
                if not self._closed:
                    traceback.print_exc()
                break

    def _dispatch(self, msg: dict[str, Any]) -> None:
        """Route an incoming CDP message."""
        msg_id = msg.get("id")

        # Response to a command
        if msg_id is not None:
            with self._lock:
                if msg_id in self._pending:
                    error = msg.get("error")
                    result = msg.get("result", {})
                    self._pending[msg_id] = CDPResponse(
                        msg_id=msg_id,
                        result=result,
                        error=error,
                    )
                    event = self._pending_events.get(msg_id)
                    if event:
                        event.set()
            return

        # Event
        method = msg.get("method", "")
        params = msg.get("params", {})
        session_id = msg.get("sessionId")

        callbacks = list(self._event_callbacks.get(method, {}).get(session_id, []))
        # Also fire callbacks registered for any session (session_id=None)
        if session_id is not None:
            callbacks += list(self._event_callbacks.get(method, {}).get(None, []))

        for cb in callbacks:
            try:
                cb(params)
            except Exception:
                traceback.print_exc()

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    def create_page_session(self, target_id: str | None = None) -> CDPSession:
        """Attach to a page target and return a CDPSession.

        If ``target_id`` is None, attaches to the first available page.
        """
        if target_id is None:
            resp = self.send("Target.getTargets")
            targets = resp.result.get("targetInfos", [])
            page_target = next((t for t in targets if t["type"] == "page"), None)
            if page_target is None:
                # Create a new page
                resp = self.send("Target.createTarget", {"url": "about:blank"})
                target_id = resp.result.get("targetId")
            else:
                target_id = page_target["targetId"]

        resp = self.send("Target.attachToTarget", {
            "targetId": target_id,
            "flatten": True,
        })
        session_id = resp.result.get("sessionId")
        if not session_id:
            raise RuntimeError(f"[EXTREME_CDP] Failed to attach to target {target_id}")

        session = CDPSession(self, session_id)
        # Enable core domains
        session.send("Page.enable")
        session.send("DOM.enable")
        session.send("Runtime.enable")
        session.send("Network.enable")
        return session

    def evaluate(self, expression: str, session: CDPSession | None = None, *, await_promise: bool = False) -> Any:
        """Evaluate a JavaScript expression and return the result value."""
        target = session or self
        params: dict[str, Any] = {
            "expression": expression,
            "returnByValue": True,
        }
        if await_promise:
            params["awaitPromise"] = True

        resp = target.send("Runtime.evaluate", params)
        if resp.error:
            raise RuntimeError(f"[EXTREME_CDP] evaluate error: {resp.error}")
        result = resp.result.get("result", {})
        if result.get("type") == "undefined":
            return None
        exception = resp.result.get("exceptionDetails")
        if exception:
            raise RuntimeError(f"[EXTREME_CDP] JS exception: {exception}")
        return result.get("value")
