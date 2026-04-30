"""Live Execution Panel — Cypress-like real-time step streaming for EXtreme.

This module provides a SocketIO-based streaming system that emits real-time
events as each EXtreme test step executes.  The frontend renders a left panel
(like Cypress Test Runner) showing:

  - Step number, action type, element name, selector, values
  - Live status (running / pass / fail / retrying)
  - Duration timer per step
  - API calls made (network requests captured by the native CDP engine)
  - Error details and failure screenshots
  - Confidence scores and AI triage summaries

Architecture:
  1. ``ExtremeTestExecutor.execute_test_case()`` wires up a step-event callback
     on the pipeline.
  2. The pipeline emits ``step_started`` / ``step_completed`` events.
  3. This module's ``LivePanelBroadcaster`` picks them up and emits SocketIO
     events to the correct room (keyed by execution_id).
  4. The frontend joins the room on execution start and renders events.

All of this is optional — if SocketIO is unavailable (e.g. CLI mode), the
broadcaster silently no-ops.
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable


# ---------------------------------------------------------------------------
# In-memory execution journal (for late-joiners and summary requests)
# ---------------------------------------------------------------------------

@dataclass
class StepEvent:
    """One step event stored in the journal."""

    event_type: str
    payload: dict[str, Any]
    timestamp: float = field(default_factory=time.monotonic)


class ExecutionJournal:
    """Thread-safe in-memory journal of step events per execution."""

    def __init__(self, max_executions: int = 50) -> None:
        self._store: dict[str, list[StepEvent]] = {}
        self._max = max_executions
        self._lock = threading.Lock()

    def record(self, execution_id: str, event: StepEvent) -> None:
        with self._lock:
            if execution_id not in self._store:
                # Evict oldest if at capacity
                if len(self._store) >= self._max:
                    oldest_key = next(iter(self._store))
                    del self._store[oldest_key]
                self._store[execution_id] = []
            self._store[execution_id].append(event)

    def get_events(self, execution_id: str) -> list[dict[str, Any]]:
        with self._lock:
            events = self._store.get(execution_id, [])
            return [{"event_type": e.event_type, **e.payload} for e in events]

    def get_summary(self, execution_id: str) -> dict[str, Any]:
        events = self.get_events(execution_id)
        if not events:
            return {"execution_id": execution_id, "total_steps": 0, "events": []}

        completed = [e for e in events if e.get("event_type") == "step_completed"]
        passed = sum(1 for e in completed if e.get("status") == "PASS")
        failed = sum(1 for e in completed if e.get("status") == "FAIL")
        total_duration_ms = sum(int(e.get("duration_ms", 0)) for e in completed)

        return {
            "execution_id": execution_id,
            "total_steps": len(completed),
            "passed": passed,
            "failed": failed,
            "total_duration_ms": total_duration_ms,
            "events": events,
        }

    def clear(self, execution_id: str) -> None:
        with self._lock:
            self._store.pop(execution_id, None)


# Module-level shared journal
_JOURNAL = ExecutionJournal()


def get_journal() -> ExecutionJournal:
    return _JOURNAL


# ---------------------------------------------------------------------------
# LivePanelBroadcaster — SocketIO event emitter
# ---------------------------------------------------------------------------

class LivePanelBroadcaster:
    """Bridges pipeline step events to SocketIO rooms.

    Usage::

        broadcaster = LivePanelBroadcaster(socketio_instance)
        pipeline.set_step_event_callback(broadcaster.on_step_event)
    """

    def __init__(self, socketio: Any = None, execution_id: str = "") -> None:
        self._socketio = socketio
        self.execution_id = execution_id

    def on_step_event(self, event_type: str, payload: dict[str, Any]) -> None:
        """Callback invoked by the pipeline for each step event."""
        execution_id = payload.get("execution_id", self.execution_id)

        # Record in journal (always, even without SocketIO)
        _JOURNAL.record(execution_id, StepEvent(event_type=event_type, payload=payload))

        # Emit via SocketIO if available
        if self._socketio is not None:
            room = f"extreme_live_{execution_id}"
            try:
                self._socketio.emit(
                    "extreme_step_event",
                    {"event_type": event_type, **payload},
                    room=room,
                    namespace="/",
                )
            except Exception:
                traceback.print_exc()

    def emit_run_started(self, payload: dict[str, Any]) -> None:
        execution_id = payload.get("execution_id", self.execution_id)
        _JOURNAL.record(
            execution_id,
            StepEvent(event_type="run_started", payload=payload),
        )
        if self._socketio is not None:
            room = f"extreme_live_{execution_id}"
            try:
                self._socketio.emit(
                    "extreme_run_event",
                    {"event_type": "run_started", **payload},
                    room=room,
                    namespace="/",
                )
            except Exception:
                pass

    def emit_run_completed(self, payload: dict[str, Any]) -> None:
        execution_id = payload.get("execution_id", self.execution_id)
        _JOURNAL.record(
            execution_id,
            StepEvent(event_type="run_completed", payload=payload),
        )
        if self._socketio is not None:
            room = f"extreme_live_{execution_id}"
            try:
                self._socketio.emit(
                    "extreme_run_event",
                    {"event_type": "run_completed", **payload},
                    room=room,
                    namespace="/",
                )
            except Exception:
                pass

    def emit_network_activity(self, execution_id: str, requests: list[dict[str, Any]]) -> None:
        """Emit captured network requests for the live panel's API column."""
        _JOURNAL.record(
            execution_id,
            StepEvent(
                event_type="network_activity",
                payload={"execution_id": execution_id, "requests": requests},
            ),
        )
        if self._socketio is not None:
            room = f"extreme_live_{execution_id}"
            try:
                self._socketio.emit(
                    "extreme_network_event",
                    {"event_type": "network_activity", "execution_id": execution_id, "requests": requests},
                    room=room,
                    namespace="/",
                )
            except Exception:
                pass


# ---------------------------------------------------------------------------
# REST + SocketIO route helpers (imported by routes.py)
# ---------------------------------------------------------------------------

def register_live_panel_routes(bp: Any, socketio: Any) -> None:
    """Register the live execution panel REST endpoints on the blueprint."""
    from flask import jsonify, request
    from flask_socketio import join_room, leave_room

    @bp.route("/api/extreme/live/<execution_id>/events", methods=["GET"])
    def get_extreme_live_events(execution_id: str):
        """Return all recorded step events for a running/completed execution."""
        events = _JOURNAL.get_events(execution_id)
        return jsonify({"execution_id": execution_id, "events": events}), 200

    @bp.route("/api/extreme/live/<execution_id>/summary", methods=["GET"])
    def get_extreme_live_summary(execution_id: str):
        """Return a compact summary of the execution progress."""
        summary = _JOURNAL.get_summary(execution_id)
        return jsonify(summary), 200

    # SocketIO handlers for room join/leave
    @socketio.on("join_extreme_live")
    def handle_join_extreme_live(data: dict):
        execution_id = data.get("execution_id", "")
        if execution_id:
            room = f"extreme_live_{execution_id}"
            join_room(room)
            # Send existing events to the late-joiner
            events = _JOURNAL.get_events(execution_id)
            socketio.emit(
                "extreme_live_replay",
                {"execution_id": execution_id, "events": events},
                room=request.sid,
            )

    @socketio.on("leave_extreme_live")
    def handle_leave_extreme_live(data: dict):
        execution_id = data.get("execution_id", "")
        if execution_id:
            leave_room(f"extreme_live_{execution_id}")
