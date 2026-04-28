"""Telemetry helpers for EXtreme command execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytz

from .contracts import CommandEnvelope, CommandResult, ExecutionContext, ExecutionSession


@dataclass
class CommandTraceEvent:
    """Minimal normalized trace event for EXtreme foundation work."""

    command_id: str
    execution_id: str
    session_id: str
    operation: str
    mode_used: str
    success: bool
    duration_ms: int


@dataclass(frozen=True)
class ExtremeArtifact:
    """Normalized EXtreme-native artifact model."""

    artifact_id: str
    kind: str
    name: str
    path: str
    created_at: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtremeLifecycleEvent:
    """Normalized lifecycle event emitted during EXtreme command execution."""

    event_id: str
    command_action: str
    phase: str
    timestamp: str
    status: str = "INFO"
    details: dict[str, Any] = field(default_factory=dict)


def build_trace_event(
    command: CommandEnvelope,
    result: CommandResult,
    *,
    context: ExecutionContext,
    session: ExecutionSession,
) -> CommandTraceEvent:
    """Convert a normalized command/result pair into a trace event."""

    return CommandTraceEvent(
        command_id=command.command_id,
        execution_id=context.execution_id,
        session_id=session.session_id,
        operation=command.operation,
        mode_used=result.mode_used.value,
        success=result.success,
        duration_ms=result.duration_ms,
    )


def make_artifact(
    *,
    artifact_id: str,
    kind: str,
    name: str,
    path: str,
    metadata: dict[str, Any] | None = None,
) -> ExtremeArtifact:
    """Create a normalized EXtreme artifact."""

    return ExtremeArtifact(
        artifact_id=artifact_id,
        kind=kind,
        name=name,
        path=path,
        created_at=datetime.now(pytz.timezone("Asia/Kolkata")).isoformat(),
        metadata=metadata or {},
    )


def make_lifecycle_event(
    *,
    event_id: str,
    command_action: str,
    phase: str,
    status: str = "INFO",
    details: dict[str, Any] | None = None,
) -> ExtremeLifecycleEvent:
    """Create a normalized lifecycle event."""

    return ExtremeLifecycleEvent(
        event_id=event_id,
        command_action=command_action,
        phase=phase,
        timestamp=datetime.now(pytz.timezone("Asia/Kolkata")).isoformat(),
        status=status,
        details=details or {},
    )
