"""Internal command pipeline for the standalone EXtreme executor.

Features:
  - AI-driven step planning and analysis
  - Real adapter dispatch with automatic fallback
  - Step-level retry (configurable max_retries)
  - Screenshot-on-failure for automatic evidence capture
  - SocketIO live-stream events for the Cypress-like execution panel
"""

from __future__ import annotations

import os
import tempfile
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytz

from .ai_features import ExtremeAIFeatures
from .contracts import CommandResult, ExecutionMode
from .runner import ExtremeCommandRunner
from .telemetry import build_trace_event


@dataclass
class ExtremeCommandPipeline:
    """Owns EXtreme-native step planning, analysis, and normalized results.

    When real adapters are registered (via ``set_adapters``), each step is
    dispatched to the appropriate framework executor.  When no adapter is
    available for the selected mode, the pipeline falls back to the
    simulation runner so tests can still be planned and analysed.
    """

    core: Any
    ai_features: ExtremeAIFeatures = field(default_factory=ExtremeAIFeatures)
    runner: ExtremeCommandRunner = field(default_factory=ExtremeCommandRunner)
    max_step_retries: int = 2
    screenshot_on_failure: bool = True

    # mode → BaseExecutorAdapter; populated by ExtremeTestExecutor after init
    _adapters: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    # Callback for real-time step events (wired up by the executor)
    _step_event_callback: Any = field(default=None, init=False, repr=False)

    def set_adapters(self, adapters: dict[str, Any]) -> None:
        """Register the mode-to-adapter mapping built by ExtremeTestExecutor."""
        self._adapters = adapters or {}

    def set_step_event_callback(self, callback: Any) -> None:
        """Register a callback that receives real-time step events.

        Signature: callback(event_type: str, payload: dict) -> None
        Used by the live execution panel to stream step progress.
        """
        self._step_event_callback = callback

    # ------------------------------------------------------------------
    # Main step execution
    # ------------------------------------------------------------------

    def run_step(
        self,
        *,
        execution_id: str,
        testcase_name: str,
        step: dict[str, Any],
        step_number: int,
    ) -> dict[str, Any]:
        """Execute one EXtreme-native pipeline step."""

        requested_mode = self._infer_requested_mode(step)
        planned = self.core.plan_command(
            execution_id=execution_id,
            testcase_name=testcase_name,
            step=step,
            requested_mode=requested_mode,
        )
        command = planned["command"]
        strategy = planned["strategy"]
        selector_resolution = planned["selector_resolution"]
        context = planned["context"]
        session = planned["session"]

        ai_analysis = self.ai_features.analyze_command(
            command=command,
            selector_resolution=selector_resolution,
        )

        selected_mode = self._resolve_mode(ai_analysis.get("recommended_mode"), strategy.selected_mode)

        # --- Real adapter dispatch (Phase A2) ---
        ist = pytz.timezone("Asia/Kolkata")
        t0 = time.monotonic()
        started_at = datetime.now(ist)

        adapter = self._adapters.get(selected_mode.value)
        if adapter is None:
            # Try fallback modes in order
            for fallback in strategy.fallback_modes:
                adapter = self._adapters.get(fallback.value)
                if adapter is not None:
                    selected_mode = fallback
                    break

        if adapter is None:
            # Ultimate fallback: use the protocol (native CDP / Playwright) adapter
            # which handles all operation types.
            for fallback_key in ("protocol", "grid"):
                adapter = self._adapters.get(fallback_key)
                if adapter is not None:
                    try:
                        selected_mode = ExecutionMode(fallback_key)
                    except ValueError:
                        pass
                    print(
                        f"[EXTREME_PIPELINE] No adapter for mode '{selected_mode.value}'; "
                        f"falling back to '{fallback_key}' adapter"
                    )
                    break

        # --- Emit step-started event for live panel ---
        self._emit_step_event("step_started", {
            "execution_id": execution_id,
            "step_number": step_number,
            "action_type": step.get("action_type", ""),
            "element_name": step.get("element_name", ""),
            "description": step.get("test_step_description", ""),
            "selector": command.selector,
            "values": (command.args or {}).get("values", ""),
            "selected_mode": selected_mode.value,
            "adapter": adapter.name if adapter else "simulation",
            "started_at": started_at.isoformat(),
        })

        if adapter is not None:
            # --- Dispatch to real browser adapter with step-level retry ---
            command_result = self._dispatch_with_retry(
                adapter=adapter,
                command=command,
                context=context,
                session=session,
                strategy=strategy,
                max_retries=self.max_step_retries,
            )
            duration_ms = command_result.duration_ms
            success = command_result.success
            status = "PASS" if success else "FAIL"
            error_message = ""
            if not success and command_result.error is not None:
                err = command_result.error
                if hasattr(err, "error_message"):
                    error_message = err.error_message
                elif isinstance(err, dict):
                    error_message = err.get("message", str(err))
                else:
                    error_message = str(err)
            operation_artifacts = list(command_result.artifacts or [])
            operation_data = command_result.data or {}

            # --- Screenshot on failure ---
            if not success and self.screenshot_on_failure:
                failure_screenshot = self._capture_failure_screenshot(
                    adapter, context.execution_id, step_number,
                )
                if failure_screenshot:
                    operation_artifacts.append(failure_screenshot)
        else:
            # Simulation fallback (no adapter available for this mode)
            selector_found = bool(selector_resolution.selected or not command.selector)
            operation_result = self.runner.run(step, selector_available=selector_found)
            duration_ms = int((time.monotonic() - t0) * 1000)
            success = operation_result.success
            status = operation_result.status
            error_message = "" if status == "PASS" else operation_result.message
            operation_artifacts = operation_result.artifacts
            operation_data = operation_result.data or {}

        finished_at = datetime.now(ist)

        # Record selector outcome for stability tracking
        selector_history = self.core.selector_service.record_outcome(
            selector_resolution,
            success=success,
            confidence=float(ai_analysis.get("confidence", strategy.confidence)),
            operation=str(command.operation),
        )
        ai_analysis["selector_stability_score"] = selector_history.get("stability_score")
        ai_analysis["confidence_trend"] = selector_history.get("confidence_trend")
        ai_analysis["selector_history"] = selector_history

        # Build normalized CommandResult for telemetry
        command_result_for_trace = self._build_command_result(
            command_id=command.command_id,
            mode_used=selected_mode,
            selector_resolution=selector_resolution,
            success=success,
            error_message=error_message,
            ai_analysis=ai_analysis,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            artifacts=operation_artifacts,
            data=operation_data,
        )
        trace = build_trace_event(command, command_result_for_trace, context=context, session=session)

        # --- Emit step-completed event for live panel ---
        self._emit_step_event("step_completed", {
            "execution_id": execution_id,
            "step_number": step_number,
            "action_type": step.get("action_type", ""),
            "status": status,
            "duration_ms": duration_ms,
            "error_message": error_message,
            "adapter_used": adapter.name if adapter else "simulation",
            "selector": command.selector,
            "values": (command.args or {}).get("values", ""),
            "data": operation_data,
            "finished_at": finished_at.isoformat(),
        })

        failure_triage: dict[str, Any] = {}
        if status == "FAIL":
            failure_triage = self.ai_features.triage_failure(
                command=command,
                selector_resolution=selector_resolution,
                error_message=error_message,
                trace=trace.__dict__,
                selector_history=selector_history,
            )

        return {
            "tc_id": step.get("tc_id", ""),
            "step_no": step_number,
            "description": step.get("test_step_description", ""),
            "test_step_description": step.get("test_step_description", ""),
            "element_name": step.get("element_name", ""),
            "action_type": step.get("action_type", ""),
            "status": status,
            "error_message": error_message,
            "operation_result": {
                "message": error_message if not success else f"{command.operation} completed",
                "data": operation_data,
                "artifacts": operation_artifacts,
            },
            "extreme_artifacts": operation_artifacts,
            "extreme_lifecycle_events": self.runner.runtime_state.lifecycle_events[-5:],
            "extreme_trace": trace.__dict__,
            "extreme_strategy": {
                "requested_mode": strategy.requested_mode.value,
                "selected_mode": selected_mode.value,
                "fallback_modes": [mode.value for mode in strategy.fallback_modes],
                "reason": strategy.reason,
                "confidence": strategy.confidence,
                "adapter_used": adapter.name if adapter else "simulation",
            },
            "selector_resolution": {
                "original": selector_resolution.original,
                "normalized": selector_resolution.normalized,
                "strategy": selector_resolution.strategy,
                "healing_applied": selector_resolution.healing_applied,
                "candidate_count": len(selector_resolution.candidates),
                "stability_score": selector_history.get("stability_score"),
                "history": selector_history,
            },
            "confidence_trend": selector_history,
            "ai_analysis": ai_analysis,
            "failure_triage": failure_triage,
            "duration_ms": duration_ms,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_command_result(
        self,
        *,
        command_id: str,
        mode_used: ExecutionMode,
        selector_resolution: Any,
        success: bool,
        error_message: str,
        ai_analysis: dict[str, Any],
        started_at: datetime,
        finished_at: datetime,
        duration_ms: int,
        artifacts: list[dict[str, Any]],
        data: dict[str, Any],
    ) -> CommandResult:
        from .contracts import FailureInfo
        return CommandResult(
            command_id=command_id,
            mode_used=mode_used,
            success=success,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            data={
                "planned": True,
                **data,
                "analysis_source": ai_analysis.get("analysis_source"),
                "risk_level": ai_analysis.get("risk_level"),
            },
            error=FailureInfo(error_message=error_message) if error_message else None,
            selector_resolution=selector_resolution,
            artifacts=artifacts,
            metadata={"ai_analysis": ai_analysis},
        )

    def _resolve_mode(self, mode_name: str | None, fallback: ExecutionMode) -> ExecutionMode:
        """Resolve a mode name string to an ExecutionMode enum value.

        IN_BROWSER is remapped to PROTOCOL because the Cypress in_browser
        adapter is unavailable when the native Chromium engine is active.
        This prevents silent simulation fallback for verify/get operations.
        """
        normalized = str(mode_name or "").strip().lower()
        resolved: ExecutionMode | None = None
        for mode in ExecutionMode:
            if normalized == mode.value:
                resolved = mode
                break

        if resolved is None:
            resolved = fallback

        # Remap IN_BROWSER → PROTOCOL so native CDP handles all DOM operations
        if resolved == ExecutionMode.IN_BROWSER:
            resolved = ExecutionMode.PROTOCOL

        if resolved == ExecutionMode.AUTO:
            return ExecutionMode.PROTOCOL

        return resolved

    def _dispatch_with_retry(
        self,
        *,
        adapter: Any,
        command: Any,
        context: Any,
        session: Any,
        strategy: Any,
        max_retries: int,
    ) -> CommandResult:
        """Dispatch a command to the adapter with step-level retry.

        Only retries when the adapter indicates the error is retryable
        (transient network / timeout / stale-element errors).
        """
        last_result: CommandResult | None = None
        for attempt in range(1, max_retries + 1):
            result = adapter.execute(
                command,
                context=context,
                session=session,
                strategy=strategy,
            )
            if result.success:
                return result

            last_result = result

            # Check if the error is retryable
            is_retryable = False
            if result.error is not None:
                if hasattr(result.error, "is_retryable"):
                    is_retryable = result.error.is_retryable
                elif isinstance(result.error, dict):
                    is_retryable = result.error.get("is_retryable", False)

            if not is_retryable or attempt >= max_retries:
                return result

            backoff = 0.5 * (2 ** (attempt - 1))
            print(
                f"[EXTREME_PIPELINE] Step retry {attempt}/{max_retries} "
                f"for '{command.operation}' after {backoff:.1f}s backoff"
            )
            time.sleep(backoff)

        return last_result  # type: ignore[return-value]

    def _capture_failure_screenshot(
        self,
        adapter: Any,
        execution_id: str,
        step_number: int,
    ) -> dict[str, Any] | None:
        """Attempt to capture a screenshot from the adapter's live browser."""
        try:
            runtime = adapter._executor_instance
            if runtime is None:
                return None

            # Native CDP adapter
            if hasattr(runtime, "screenshot") and runtime.screenshot is not None:
                artifact_id = uuid.uuid4().hex[:12]
                screenshot_dir = os.path.join(
                    tempfile.gettempdir(), "extreme-failure-screenshots"
                )
                os.makedirs(screenshot_dir, exist_ok=True)
                path = os.path.join(
                    screenshot_dir,
                    f"{execution_id}_step{step_number}_fail_{artifact_id}.png",
                )
                runtime.screenshot.capture(path)
                return {
                    "artifact_id": artifact_id,
                    "kind": "screenshot",
                    "name": os.path.basename(path),
                    "path": path,
                    "source": "failure_auto_capture",
                }

            # Playwright adapter
            if hasattr(runtime, "page") and runtime.page is not None:
                artifact_id = uuid.uuid4().hex[:12]
                screenshot_dir = os.path.join(
                    tempfile.gettempdir(), "extreme-failure-screenshots"
                )
                os.makedirs(screenshot_dir, exist_ok=True)
                path = os.path.join(
                    screenshot_dir,
                    f"{execution_id}_step{step_number}_fail_{artifact_id}.png",
                )
                runtime.page.screenshot(path=path)
                return {
                    "artifact_id": artifact_id,
                    "kind": "screenshot",
                    "name": os.path.basename(path),
                    "path": path,
                    "source": "failure_auto_capture",
                }

            # Selenium adapter
            if hasattr(runtime, "driver") and runtime.driver is not None:
                artifact_id = uuid.uuid4().hex[:12]
                screenshot_dir = os.path.join(
                    tempfile.gettempdir(), "extreme-failure-screenshots"
                )
                os.makedirs(screenshot_dir, exist_ok=True)
                path = os.path.join(
                    screenshot_dir,
                    f"{execution_id}_step{step_number}_fail_{artifact_id}.png",
                )
                runtime.driver.save_screenshot(path)
                return {
                    "artifact_id": artifact_id,
                    "kind": "screenshot",
                    "name": os.path.basename(path),
                    "path": path,
                    "source": "failure_auto_capture",
                }
        except Exception as exc:
            print(f"[EXTREME_PIPELINE] Failure screenshot capture failed: {exc}")
        return None

    def _emit_step_event(self, event_type: str, payload: dict[str, Any]) -> None:
        """Emit a real-time step event for the live execution panel."""
        if self._step_event_callback is not None:
            try:
                self._step_event_callback(event_type, payload)
            except Exception:
                pass

    def _infer_requested_mode(self, step: dict[str, Any]) -> ExecutionMode:
        """Infer the best execution mode for a step.

        All operations are routed to PROTOCOL (native CDP / Playwright) by
        default so that the native-cdp adapter handles them.  Only explicit
        grid/remote operations are sent to the GRID adapter.  We no longer
        return IN_BROWSER here because the in_browser (Cypress) adapter is
        unavailable when running with the native Chromium engine, which would
        cause every verify/get step to silently fall back to simulation.
        """
        action = str(step.get("action_type") or "").upper().strip()
        if action in {"GRID_RUN", "REMOTE_RUN", "MOBILE"}:
            return ExecutionMode.GRID
        # Everything else — navigation, clicks, typing, verifications, screenshots —
        # is handled by the PROTOCOL (native CDP) adapter.
        return ExecutionMode.PROTOCOL
