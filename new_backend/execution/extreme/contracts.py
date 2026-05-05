"""Core contracts for the standalone EXtreme executor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
import uuid


class ExecutionMode(Enum):
    """Execution mode selection for EXtreme commands."""

    PROTOCOL = "protocol"
    IN_BROWSER = "in_browser"
    GRID = "grid"
    AUTO = "auto"


@dataclass
class SelectorCandidate:
    """One normalized selector option considered by EXtreme."""

    strategy: str
    value: str
    score: float
    source: str


@dataclass
class SelectorResolution:
    """Resolved selector payload used throughout EXtreme."""

    original: str | None = None
    normalized: str | None = None
    strategy: str | None = None
    selected: SelectorCandidate | None = None
    candidates: list[SelectorCandidate] = field(default_factory=list)
    healing_applied: bool = False


@dataclass
class SelectorInfo:
    """Compatibility selector info shape for package exports."""

    selector: str
    selector_type: str = "custom"
    original_selector: str | None = None
    healed_selector: str | None = None
    healing_confidence: float | None = None
    resolution_time_ms: float | None = None
    attempts: int = 1
    success: bool = True
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FailureInfo:
    """Compatibility failure payload for normalized command results."""

    error_type: str = "runtime_error"
    error_message: str = ""
    error_code: str | None = None
    stack_trace: str | None = None
    is_retryable: bool = False
    is_flaky: bool = False
    root_cause: str | None = None
    suggested_fix: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionContext:
    """Shared context for one EXtreme execution."""

    execution_id: str
    testcase_name: str
    executor_type: str = "extreme"
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionSession:
    """Session-level execution flags and telemetry tags."""

    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    requested_mode: ExecutionMode = ExecutionMode.AUTO
    fallback_modes: tuple[ExecutionMode, ...] = field(default_factory=tuple)
    enable_ai_healing: bool = True
    artifact_policy: dict[str, str] = field(default_factory=dict)
    telemetry_tags: dict[str, str] = field(default_factory=dict)


@dataclass
class CommandEnvelope:
    """Normalized representation of an EXtreme command."""

    operation: Any
    selector: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    target_mode: ExecutionMode = ExecutionMode.AUTO
    command_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "operation": str(self.operation),
            "selector": self.selector,
            "args": self.args,
            "target_mode": self.target_mode.value,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class ExecutionStrategy:
    """Execution mode decision for one command."""

    requested_mode: ExecutionMode
    selected_mode: ExecutionMode
    fallback_modes: tuple[ExecutionMode, ...] = field(default_factory=tuple)
    reason: str = ""
    confidence: float = 0.5
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CommandResult:
    """Unified EXtreme result for one command execution."""

    command_id: str
    mode_used: ExecutionMode
    success: bool
    started_at: Any
    finished_at: Any
    duration_ms: int
    data: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | FailureInfo | None = None
    selector_resolution: SelectorResolution | None = None
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "command_id": self.command_id,
            "mode_used": self.mode_used.value,
            "success": self.success,
            "started_at": self._serialize_timestamp(self.started_at),
            "finished_at": self._serialize_timestamp(self.finished_at),
            "duration_ms": self.duration_ms,
            "data": self.data,
            "artifacts": self.artifacts,
            "metadata": self.metadata,
        }
        if self.error is not None:
            from dataclasses import fields as _dc_fields
            try:
                _dc_fields(self.error)  # type: ignore[arg-type]
                payload["error"] = asdict(self.error)  # type: ignore[arg-type]
            except TypeError:
                payload["error"] = self.error
        if self.selector_resolution is not None:
            payload["selector_resolution"] = self._serialize_selector_resolution(self.selector_resolution)
        return payload

    def _serialize_timestamp(self, value: Any) -> Any:
        return value.isoformat() if hasattr(value, "isoformat") else value

    def _serialize_selector_resolution(self, resolution: SelectorResolution) -> dict[str, Any]:
        payload = {
            "original": resolution.original,
            "normalized": resolution.normalized,
            "strategy": resolution.strategy,
            "healing_applied": resolution.healing_applied,
            "selected": asdict(resolution.selected) if resolution.selected else None,
            "candidates": [asdict(candidate) for candidate in resolution.candidates],
        }
        for extra_name in ("stability_score", "history", "confidence_trend", "selector_key", "operation"):
            extra_value = getattr(resolution, extra_name, None)
            if extra_value is not None:
                payload[extra_name] = extra_value
        return payload
