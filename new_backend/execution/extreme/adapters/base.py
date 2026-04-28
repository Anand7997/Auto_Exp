"""Base classes for EXtreme compatibility adapters."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import pytz

from ..contracts import (
    CommandEnvelope,
    CommandResult,
    ExecutionContext,
    ExecutionMode,
    ExecutionSession,
    ExecutionStrategy,
    FailureInfo,
    SelectorResolution,
)


@dataclass
class BaseExecutorAdapter:
    """Shared adapter behavior for wrapping existing executor implementations."""

    name: str
    mode: str
    display_name: str
    factory: Callable[..., Any]
    default_kwargs: dict[str, Any] = field(default_factory=dict)
    feature_flags: tuple[str, ...] = field(default_factory=tuple)

    # Lazily created underlying executor instance
    _executor_instance: Any = field(default=None, init=False, repr=False)

    def build_executor(self) -> Any:
        """Instantiate the underlying framework executor (cached)."""
        if self._executor_instance is None:
            self._executor_instance = self.factory(**self.default_kwargs)
        return self._executor_instance

    def reset_executor(self) -> None:
        """Discard the cached executor instance (e.g. after a browser crash)."""
        self._executor_instance = None

    def capabilities(self) -> dict[str, Any]:
        """Return a compact description of what this adapter wraps."""
        return {
            "name": self.name,
            "mode": self.mode,
            "display_name": self.display_name,
            "feature_flags": list(self.feature_flags),
        }

    # ------------------------------------------------------------------
    # Core dispatch — subclasses must override _dispatch_command
    # ------------------------------------------------------------------

    def execute(
        self,
        command: CommandEnvelope,
        *,
        context: ExecutionContext,
        session: ExecutionSession,
        strategy: ExecutionStrategy,
    ) -> CommandResult:
        """Dispatch a normalized EXtreme command to the underlying executor.

        Subclasses implement ``_dispatch_command`` to translate the
        ``CommandEnvelope`` into framework-specific calls and return a
        ``CommandResult``.  This wrapper handles timing, error normalization,
        and result construction so subclasses stay thin.
        """
        ist = pytz.timezone("Asia/Kolkata")
        started_at = datetime.now(ist)
        t0 = time.monotonic()

        try:
            data, artifacts = self._dispatch_command(command, context=context, session=session)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            finished_at = datetime.now(ist)
            return CommandResult(
                command_id=command.command_id,
                mode_used=ExecutionMode(self.mode) if self.mode in {m.value for m in ExecutionMode} else ExecutionMode.AUTO,
                success=True,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=elapsed_ms,
                data=data or {},
                error=None,
                selector_resolution=command.metadata.get("selector_resolution"),
                artifacts=artifacts or [],
                metadata={"adapter": self.name},
            )
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            finished_at = datetime.now(ist)
            failure = FailureInfo(
                error_type=type(exc).__name__,
                error_message=str(exc),
                is_retryable=self._is_retryable(exc),
            )
            return CommandResult(
                command_id=command.command_id,
                mode_used=ExecutionMode(self.mode) if self.mode in {m.value for m in ExecutionMode} else ExecutionMode.AUTO,
                success=False,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=elapsed_ms,
                data={},
                error=failure,
                selector_resolution=command.metadata.get("selector_resolution"),
                artifacts=[],
                metadata={"adapter": self.name, "exception": type(exc).__name__},
            )

    def _dispatch_command(
        self,
        command: CommandEnvelope,
        *,
        context: ExecutionContext,
        session: ExecutionSession,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Translate a ``CommandEnvelope`` into a framework-specific call.

        Returns:
            (data_dict, artifacts_list) — both may be empty but not None.

        Subclasses must override this method.
        """
        raise NotImplementedError(
            f"{self.display_name} adapter has not implemented _dispatch_command "
            f"for operation '{command.operation}'"
        )

    # ------------------------------------------------------------------
    # Helpers available to all subclasses
    # ------------------------------------------------------------------

    def _selector_value(self, command: CommandEnvelope) -> str | None:
        """Extract the best selector string from a command."""
        resolution: SelectorResolution | None = command.metadata.get("selector_resolution")
        if resolution and resolution.selected:
            return resolution.selected.value
        return command.selector

    def _require_executor_fields(self, executor: Any, *field_names: str) -> None:
        """Ensure the wrapped executor has an active runtime session."""
        if executor is None:
            raise RuntimeError(f"{self.display_name} executor is not initialized")

        if any(getattr(executor, field_name, None) is not None for field_name in field_names):
            return

        fields = ", ".join(field_names)
        raise RuntimeError(
            f"{self.display_name} has no active session ({fields}). "
            "Launch the browser before dispatching commands."
        )

    def _is_retryable(self, exc: Exception) -> bool:
        """Heuristic: classify transient errors as retryable."""
        msg = str(exc).lower()
        transient_keywords = ("timeout", "connection", "network", "stale", "detached", "navigation")
        return any(kw in msg for kw in transient_keywords)
