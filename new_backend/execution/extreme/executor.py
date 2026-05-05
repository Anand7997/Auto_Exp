"""Standalone EXtreme executor implementation.

EXtreme is intentionally modeled as an independent package and executor entry
point so it can be extracted into another project later. It does not hijack the
existing Selenium, Playwright, or Cypress executors - it wraps them behind
normalized adapter contracts and adds AI-oriented planning on top.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytz

from .contracts import CommandEnvelope, ExecutionContext, ExecutionMode, ExecutionSession
from .ai_features import ExtremeAIFeatures
from .pipeline import ExtremeCommandPipeline
from .runner import ExtremeCommandRunner
from .selectors import SelectorResolutionService
from .shared import normalize_action_type
from .strategy import ExecutionStrategyEngine

# Live execution panel (Cypress-like) - optional
try:
    from .live_panel import LivePanelBroadcaster
    _LIVE_PANEL_AVAILABLE = True
except Exception:
    LivePanelBroadcaster = None  # type: ignore[assignment,misc]
    _LIVE_PANEL_AVAILABLE = False

# B1 / C2: Persistence helpers - optional; import guarded so DB issues don't crash startup
try:
    from .persistence import (
        flush_selector_history,
        load_selector_history,
        persist_command_trace_batch,
    )
    _PERSISTENCE_AVAILABLE = True
except Exception as _persist_err:
    flush_selector_history = None  # type: ignore[assignment]
    load_selector_history = None   # type: ignore[assignment]
    persist_command_trace_batch = None  # type: ignore[assignment]
    _PERSISTENCE_AVAILABLE = False
    print(f"[EXTREME] Persistence layer unavailable: {_persist_err}")


# ---------------------------------------------------------------------------
# Adapter registry - populated lazily so import errors don't crash the module
# ---------------------------------------------------------------------------

_PROFILES = ["fast", "balanced", "reliable", "stealth", "distributed"]


def _build_adapter_specs() -> dict[str, dict[str, Any]]:
    """Return lightweight adapter metadata without importing runtime executors."""
    return {
        "protocol": {
            "name": "playwright",
            "mode": "protocol",
            "display_name": "Playwright Protocol Adapter",
            "feature_flags": [
                "protocol-first",
                "auto-wait",
                "network-aware",
                "ai-healing-compatible",
            ],
            "module_name": "execution.extreme.adapters.playwright",
            "dependencies": ["playwright"],
        },
        "grid": {
            "name": "selenium",
            "mode": "grid",
            "display_name": "Selenium WebDriver Adapter",
            "feature_flags": [
                "cross-browser",
                "grid-friendly",
                "remote-execution",
                "ai-healing-compatible",
            ],
            "module_name": "execution.extreme.adapters.selenium",
            "dependencies": ["selenium"],
        },
        "in_browser": {
            "name": "cypress",
            "mode": "in_browser",
            "display_name": "Cypress In-Browser Adapter",
            "feature_flags": [
                "in-browser",
                "dom-heavy",
                "time-travel-friendly",
            ],
            "module_name": "execution.extreme.adapters.cypress",
            "dependencies": ["npx"],
        },
    }


def _probe_adapter_spec(mode: str, spec: dict[str, Any]) -> dict[str, Any]:
    """Probe adapter readiness without importing heavy runtime modules."""
    module_name = str(spec.get("module_name") or "")
    module_available = importlib.util.find_spec(module_name) is not None if module_name else False

    dependency_status: dict[str, str] = {}
    for dependency in spec.get("dependencies", []):
        if dependency == "npx":
            dependency_status[dependency] = "available" if shutil.which("npx") else "missing"
        else:
            dependency_status[dependency] = (
                "available" if importlib.util.find_spec(dependency) is not None else "missing"
            )

    ready = module_available and all(status == "available" for status in dependency_status.values())
    status = "ready" if ready else "degraded"
    if not module_available:
        status = "missing_module"

    return {
        **spec,
        "status": status,
        "module_available": module_available,
        "dependency_status": dependency_status,
        "lazy_loaded": False,
    }


@dataclass
class ExtremeExecutor:
    """Internal EXtreme coordination core."""

    strategy_engine: ExecutionStrategyEngine = field(default_factory=ExecutionStrategyEngine)
    selector_service: SelectorResolutionService = field(default_factory=SelectorResolutionService)

    def plan_command(
        self,
        *,
        execution_id: str,
        testcase_name: str,
        step: dict[str, Any],
        requested_mode: ExecutionMode = ExecutionMode.AUTO,
    ) -> dict[str, Any]:
        """Build an EXtreme command plan for a single test step."""

        normalized_action = normalize_action_type(step.get("action_type"))
        selector_value = None
        if normalized_action not in {"OPEN_BROWSER", "OPEN_URL", "NAVIGATE_TO_URL"}:
            selector_value = (
                step.get("xpath")
                or step.get("selector")
                or step.get("locator")
                or step.get("css")
                or None
            )
        command = CommandEnvelope(
            operation=normalized_action or "UNKNOWN",
            selector=selector_value,
            args={
                "element_name": step.get("element_name"),
                "values": step.get("values"),
                "description": step.get("test_step_description"),
                "project_name": step.get("_project_name") or step.get("project_name"),
                "module_name": step.get("_module_name") or step.get("module_name"),
            },
            target_mode=requested_mode,
        )
        strategy = self.strategy_engine.select_mode(command)
        resolution = self.selector_service.resolve(
            selector_value,
            operation=str(step.get("action_type") or "UNKNOWN"),
        )
        # Attach resolution to command metadata so adapters can access it
        command.metadata["selector_resolution"] = resolution

        context = ExecutionContext(
            execution_id=execution_id,
            testcase_name=testcase_name,
            executor_type="extreme",
        )
        session = ExecutionSession(requested_mode=requested_mode, enable_ai_healing=True)

        return {
            "command": command,
            "strategy": strategy,
            "selector_resolution": resolution,
            "context": context,
            "session": session,
        }


class ExtremeTestExecutor:
    """Independent EXtreme executor.

    Combines AI-oriented planning, selector intelligence, execution-mode
    strategy, and normalized telemetry.  Real browser dispatch is handled by
    the mode-specific adapter (Playwright - protocol, Selenium - grid,
    Cypress - in_browser).
    """

    def __init__(
        self,
        enable_ai_healing: bool = True,
        ai_native_mode: bool = True,
        enable_binary_intelligence: bool = True,
        use_native_cdp: bool = True,
        strategy_profile: str = "balanced",
        site_plugin: str = "base",
        browser_name: str = "chromium",
        headless: bool = False,
        **_kwargs: Any,
    ) -> None:
        self.enable_ai_healing = enable_ai_healing
        self.ai_native_mode = ai_native_mode
        self.enable_binary_intelligence = enable_binary_intelligence
        # Native CDP is the default EXtreme engine (raw WebSocket CDP). Pass
        # use_native_cdp=False to fall back to the Playwright protocol adapter.
        self.use_native_cdp = bool(use_native_cdp)
        self.strategy_profile = strategy_profile
        self.site_plugin = site_plugin
        self.headless = bool(headless)
        self.browser_name = str(browser_name or "chromium").strip().lower()
        if self.browser_name not in {"chromium", "firefox", "webkit"}:
            self.browser_name = "chromium"

        self.core = ExtremeExecutor(
            strategy_engine=ExecutionStrategyEngine(profile_name=strategy_profile)
        )
        self.ai_features = ExtremeAIFeatures(
            profile=strategy_profile,
            enable_native_ai=ai_native_mode,
            enable_binary_intelligence=enable_binary_intelligence,
        )
        self.runner = ExtremeCommandRunner()
        self.pipeline = ExtremeCommandPipeline(
            core=self.core,
            ai_features=self.ai_features,
            runner=self.runner,
        )
        self.current_execution_id: str | None = None
        self._live_broadcaster: Any = None

        self._adapter_specs = _build_adapter_specs()
        self._adapters: dict[str, Any] = {}
        self.pipeline.set_adapters(self._adapters)

        # Browser lifecycle state
        self._browser_launched: bool = False

        # B1: Warm up selector history from DB on startup (best-effort)
        if _PERSISTENCE_AVAILABLE and load_selector_history is not None:
            try:
                db_history = load_selector_history()
                if db_history:
                    self.core.selector_service.load_history_snapshot(db_history)
                    print(f"[EXTREME] Warmed up {len(db_history)} selector history entries from DB")
            except Exception as _warm_err:
                print(f"[EXTREME] Selector history warm-up failed (non-fatal): {_warm_err}")

    # ------------------------------------------------------------------
    # Browser lifecycle
    # ------------------------------------------------------------------

    def launch_browser(self, mode: str | None = None) -> bool:
        """Launch the underlying browser for the preferred execution mode.

        Returns True on success, False if no adapter is available.

        For the native CDP adapter the adapter itself owns the launch
        lifecycle (``NativeExecutorAdapter.launch_browser``).  For the
        Playwright adapter we drive the sync_playwright context here.
        For Selenium the adapter's ``_ExtremeSeleniumRuntime.launch_browser``
        is called via the executor instance.
        """
        target_mode = mode or self._preferred_mode()
        adapter = self._get_or_create_adapter(target_mode)
        if adapter is None:
            print(f"[EXTREME] No adapter for mode '{target_mode}'; cannot launch browser")
            return False

        try:
            # --- Native CDP adapter (NativeExecutorAdapter) ---
            if hasattr(adapter, "launch_browser"):
                result = adapter.launch_browser()
                self._browser_launched = bool(result)
                return self._browser_launched

            # --- Generic: build executor and call launch_browser on it ---
            executor = adapter.build_executor()
            if executor is None:
                # Cypress adapter manages its own subprocess - no pre-launch needed
                self._browser_launched = True
                return True

            if hasattr(executor, "launch_browser"):
                result = executor.launch_browser()
                self._browser_launched = bool(result)
                return self._browser_launched

            # Playwright: open browser via sync_playwright context
            if hasattr(executor, "playwright") and executor.playwright is None:
                from playwright.sync_api import sync_playwright
                executor.playwright = sync_playwright().start()
                browser_launcher = getattr(
                    executor.playwright, self.browser_name, executor.playwright.chromium
                )
                executor.browser = browser_launcher.launch(headless=self.headless)
                executor.context = executor.browser.new_context()
                executor.page = executor.context.new_page()
                self._browser_launched = True
                return True

            self._browser_launched = True
            return True
        except Exception as exc:
            print(f"[EXTREME] Browser launch failed for mode '{target_mode}': {exc}")
            traceback.print_exc()
            return False

    def close_browser(self) -> None:
        """Close all open browser sessions across adapters."""
        for mode, adapter in self._adapters.items():
            try:
                # Native CDP adapter has its own close_browser
                if hasattr(adapter, "close_browser"):
                    adapter.close_browser()
                    continue

                executor = adapter._executor_instance
                if executor is None:
                    continue
                if hasattr(executor, "close_browser"):
                    executor.close_browser()
                elif hasattr(executor, "browser") and executor.browser:
                    executor.browser.close()
                    if hasattr(executor, "playwright") and executor.playwright:
                        executor.playwright.stop()
                elif hasattr(executor, "driver") and executor.driver:
                    executor.driver.quit()
            except Exception as exc:
                print(f"[EXTREME] Error closing browser for mode '{mode}': {exc}")
        self._browser_launched = False

    def get_browser_info(self) -> dict[str, Any]:
        """Return a summary of active browser sessions."""
        info: dict[str, Any] = {
            "launched": self._browser_launched,
            "selected_browser": self.browser_name,
            "headless": self.headless,
            "adapters": {},
        }
        for mode, adapter in self._adapters.items():
            executor = adapter._executor_instance
            if executor is None:
                info["adapters"][mode] = "not_initialized"
                continue
            if hasattr(executor, "browser") and executor.browser:
                info["adapters"][mode] = "browser_open"
            elif hasattr(executor, "driver") and executor.driver:
                info["adapters"][mode] = "driver_open"
            elif hasattr(executor, "is_ready") and executor.is_ready:
                info["adapters"][mode] = "browser_open"
            else:
                info["adapters"][mode] = "initialized_no_session"
        return info

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def health_check(self) -> dict[str, Any]:
        """Return a lightweight capability report for EXtreme."""
        adapter_health = {
            mode: _probe_adapter_spec(mode, spec)
            for mode, spec in self._adapter_specs.items()
        }
        if self.browser_name == "chromium" and self.use_native_cdp and "protocol" in adapter_health:
            adapter_health["protocol"] = {
                **adapter_health["protocol"],
                "name": "native-cdp",
                "display_name": "EXtreme Native Chromium Adapter",
                "feature_flags": [
                    "native-engine",
                    "cdp-direct",
                    "built-in-browser",
                    "ai-healing-compatible",
                ],
                "status": "ready",
                "module_available": True,
                "dependency_status": {"websocket": "available"},
                "lazy_loaded": False,
            }
        available_modes = [
            mode for mode, details in adapter_health.items()
            if details.get("status") in {"ready", "degraded"}
        ]
        return {
            "executor_type": "extreme",
            "status": "ready",
            "independent": True,
            "browser_launched": self._browser_launched,
            "selected_browser": self.browser_name,
            "headless": self.headless,
            "available_modes": available_modes,
            "ai_features": {
                "selector_healing": self.enable_ai_healing,
                "strategy_engine": True,
                "binary_intelligence_hooks": self.enable_binary_intelligence,
                "native_ai_mode": self.ai_native_mode,
                "step_analysis_pipeline": True,
                "failure_triage": True,
                "command_runner": True,
                "profile_aware_strategy": True,
            },
            "profiles": _PROFILES,
            "adapters": adapter_health,
            "note": (
                "EXtreme health check uses lazy adapter probing; runtime executors load only on demand. "
                f"Available modes: {available_modes}. "
                "Chromium can now use EXtreme's native CDP runtime; Firefox and WebKit remain on the "
                "Playwright-backed protocol path until their native engines are completed."
            ),
        }

    # ------------------------------------------------------------------
    # Main execution entry point
    # ------------------------------------------------------------------

    def execute_test_case(
        self,
        testcase_name: str,
        test_steps: list[dict[str, Any]],
        test_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an EXtreme-native run with real browser dispatch.

        Each step is planned by the AI pipeline, dispatched to the appropriate
        adapter (native CDP / Playwright / Selenium / Cypress), and the result
        is normalized into the unified EXtreme result shape.
        """
        execution_id = str(uuid.uuid4())
        self.current_execution_id = execution_id
        ist = pytz.timezone("Asia/Kolkata")
        start_time = datetime.now(ist)

        # Wire up live panel broadcaster for real-time step streaming
        if _LIVE_PANEL_AVAILABLE and LivePanelBroadcaster is not None:
            try:
                from extensions import socketio as _sio
                self._live_broadcaster = LivePanelBroadcaster(
                    socketio=_sio, execution_id=execution_id,
                )
                self.pipeline.set_step_event_callback(
                    self._live_broadcaster.on_step_event
                )
            except Exception:
                # No SocketIO available (CLI mode, tests, etc.) - that's fine
                self._live_broadcaster = None
                if _LIVE_PANEL_AVAILABLE:
                    self._live_broadcaster = LivePanelBroadcaster(
                        socketio=None, execution_id=execution_id,
                    )
                    self.pipeline.set_step_event_callback(
                        self._live_broadcaster.on_step_event
                    )

        result: dict[str, Any] = {
            "execution_id": execution_id,
            "testcase_name": testcase_name,
            "status": "UNKNOWN",
            "total_steps": len(test_steps),
            "passed_steps": 0,
            "failed_steps": 0,
            "skipped_steps": 0,
            "execution_time": "",
            "start_time": start_time,
            "end_time": None,
            "error_message": "",
            "step_results": [],
            "extreme_artifacts": [],
            "extreme_lifecycle_events": [],
            "extreme_confidence_trends": [],
            "browser_info": self.get_browser_info(),
            "executor_type": "extreme",
            "strategy_profile": self.strategy_profile,
            "executor": "extreme",
            "ai_features": {
                "selector_healing": self.enable_ai_healing,
                "binary_intelligence_hooks": self.enable_binary_intelligence,
                "native_ai_mode": self.ai_native_mode,
                "step_analysis_pipeline": True,
                "command_runner": True,
                "profile_aware_strategy": True,
                "real_adapter_dispatch": len(self._adapters) > 0,
            },
        }

        if test_metadata:
            result.update(test_metadata)
            # Ensure executor_type is always 'extreme' even if test_metadata has it
            result["executor_type"] = "extreme"
            result["executor"] = "extreme"

        try:
            # 1. Load runtime adapters (creates adapter objects, not browser sessions)
            self._load_runtime_adapters()
            result["ai_features"]["real_adapter_dispatch"] = bool(self._adapters)

            # 2. Determine preferred mode and launch the browser
            preferred_mode = self._preferred_mode()
            print(f"[EXTREME] Preferred execution mode: '{preferred_mode}'")

            if preferred_mode != "in_browser":
                if not self.launch_browser(preferred_mode):
                    raise RuntimeError(
                        f"EXtreme could not launch a browser session for mode '{preferred_mode}'"
                    )
                result["browser_info"] = self.get_browser_info()
                print(f"[EXTREME] Browser launched successfully for mode '{preferred_mode}'")

            # 3. Emit run-started event for live panel
            if self._live_broadcaster:
                self._live_broadcaster.emit_run_started({
                    "execution_id": execution_id,
                    "testcase_name": testcase_name,
                    "total_steps": len(test_steps),
                    "browser": self.browser_name,
                    "headless": self.headless,
                    "profile": self.strategy_profile,
                    "started_at": start_time.isoformat(),
                })

            # 4. Execute each step through the pipeline
            for index, step in enumerate(test_steps, 1):
                step = {
                    **step,
                    "_project_name": result.get("project_name") or result.get("project") or "",
                    "_module_name": result.get("module_name") or result.get("module") or "",
                }
                print(f"[EXTREME] Executing step {index}/{len(test_steps)}: "
                      f"{step.get('action_type', 'UNKNOWN')} - {step.get('test_step_description', '')}")
                try:
                    step_result = self.pipeline.run_step(
                        execution_id=execution_id,
                        testcase_name=testcase_name,
                        step=step,
                        step_number=index,
                    )
                except Exception as step_exc:
                    step_result = self._build_failed_step_result(
                        step=step,
                        step_number=index,
                        error=step_exc,
                    )
                    traceback.print_exc()
                result["step_results"].append(step_result)
                result["extreme_artifacts"].extend(step_result.get("extreme_artifacts", []))
                result["extreme_lifecycle_events"].extend(
                    step_result.get("extreme_lifecycle_events", [])
                )
                if step_result.get("confidence_trend"):
                    result["extreme_confidence_trends"].append(step_result["confidence_trend"])

                step_status = step_result["status"]
                print(f"[EXTREME] Step {index} -> {step_status}")
                if step_status == "PASS":
                    result["passed_steps"] += 1
                elif step_status == "FAIL":
                    result["failed_steps"] += 1
                    # Capture first failure message as the run-level error
                    if not result["error_message"]:
                        result["error_message"] = step_result.get("error_message", "")
                else:
                    result["skipped_steps"] += 1

            if result["failed_steps"] == 0:
                result["status"] = "PASS"
            elif result["passed_steps"] > 0:
                result["status"] = "PARTIAL_PASS"
            else:
                result["status"] = "FAIL"

        except Exception as exc:
            result["status"] = "FAIL"
            result["error_message"] = str(exc)
            traceback.print_exc()

        finally:
            end_time = datetime.now(ist)
            result["end_time"] = end_time
            result["execution_time"] = str(end_time - start_time).split(".")[0]
            result["success"] = str(result.get("status", "")).upper() in {"PASS", "PARTIAL_PASS"}
            if result["extreme_confidence_trends"]:
                result["extreme_confidence_summary"] = result["extreme_confidence_trends"][-1]
            result["execution_date"] = start_time.astimezone(ist).strftime("%d/%m/%Y, %H:%M:%S")

            # B1: Flush selector history to DB after each test case (best-effort)
            if _PERSISTENCE_AVAILABLE and flush_selector_history is not None:
                try:
                    history_snapshot = self.core.selector_service.get_history_snapshot()
                    if history_snapshot:
                        flush_selector_history(history_snapshot)
                except Exception as _flush_err:
                    print(f"[EXTREME] Selector history flush failed (non-fatal): {_flush_err}")

            # C2: Persist command trace batch to DB after each test case (best-effort)
            if _PERSISTENCE_AVAILABLE and persist_command_trace_batch is not None:
                try:
                    trace_events = [
                        {
                            **sr.get("extreme_trace", {}),
                            "step_number": sr.get("step_no", idx + 1),
                            "command_action": sr.get("action_type", ""),
                            "selector": (sr.get("selector_resolution") or {}).get("original", ""),
                            "selector_strategy": (sr.get("selector_resolution") or {}).get("strategy", ""),
                            "status": sr.get("status", ""),
                            "duration_ms": sr.get("duration_ms", 0),
                            "error_message": sr.get("error_message", ""),
                            "adapter_used": (sr.get("extreme_strategy") or {}).get("adapter_used", ""),
                            "mode_selected": (sr.get("extreme_strategy") or {}).get("selected_mode", ""),
                            "confidence": (sr.get("ai_analysis") or {}).get("confidence", 0),
                            "healing_applied": (sr.get("selector_resolution") or {}).get("healing_applied", False),
                        }
                        for idx, sr in enumerate(result.get("step_results", []))
                    ]
                    if trace_events:
                        persist_command_trace_batch(
                            execution_id=execution_id,
                            testcase_name=testcase_name,
                            trace_events=trace_events,
                        )
                except Exception as _trace_err:
                    print(f"[EXTREME] Command trace persist failed (non-fatal): {_trace_err}")

            # Emit run-completed event for live panel
            if self._live_broadcaster:
                self._live_broadcaster.emit_run_completed({
                    "execution_id": execution_id,
                    "testcase_name": testcase_name,
                    "status": result.get("status", "UNKNOWN"),
                    "passed_steps": result.get("passed_steps", 0),
                    "failed_steps": result.get("failed_steps", 0),
                    "total_steps": result.get("total_steps", 0),
                    "execution_time": result.get("execution_time", ""),
                    "error_message": result.get("error_message", ""),
                    "finished_at": end_time.isoformat(),
                })

            self.close_browser()

        return result

    def _build_failed_step_result(
        self,
        *,
        step: dict[str, Any],
        step_number: int,
        error: Exception,
    ) -> dict[str, Any]:
        message = str(error) or type(error).__name__
        timestamp = datetime.now(pytz.timezone("Asia/Kolkata")).isoformat()
        return {
            "tc_id": step.get("tc_id", ""),
            "step_no": step_number,
            "description": step.get("test_step_description", ""),
            "test_step_description": step.get("test_step_description", ""),
            "element_name": step.get("element_name", ""),
            "action_type": step.get("action_type", ""),
            "status": "FAIL",
            "error_message": message,
            "operation_result": {"message": message, "data": {}, "artifacts": []},
            "extreme_artifacts": [],
            "extreme_lifecycle_events": [],
            "extreme_trace": {
                "command_action": normalize_action_type(step.get("action_type")),
                "error_message": message,
            },
            "extreme_strategy": {
                "requested_mode": "auto",
                "selected_mode": "unknown",
                "fallback_modes": [],
                "reason": "pipeline_exception",
                "confidence": 0.0,
                "adapter_used": "none",
            },
            "selector_resolution": {
                "original": step.get("xpath") or step.get("selector") or "",
                "normalized": None,
                "strategy": None,
                "healing_applied": False,
                "candidate_count": 0,
                "stability_score": None,
                "history": {},
            },
            "confidence_trend": {},
            "ai_analysis": {"analysis_source": "pipeline_exception", "confidence": 0.0},
            "failure_triage": {"root_cause": message},
            "duration_ms": 0,
            "started_at": timestamp,
            "finished_at": timestamp,
        }

    def _load_runtime_adapters(self) -> None:
        """Load the runtime adapters only when EXtreme actually executes."""
        adapters: dict[str, Any] = {}
        for mode in self._adapter_specs:
            adapter = self._get_or_create_adapter(mode)
            if adapter is not None:
                adapters[mode] = adapter
        self._adapters = adapters
        self.pipeline.set_adapters(self._adapters)

    def _get_or_create_adapter(self, mode: str) -> Any | None:
        """Return a cached adapter, creating it lazily if possible."""
        adapter = self._adapters.get(mode)
        if adapter is not None:
            return adapter

        try:
            adapter = self._create_adapter(mode)
        except Exception as exc:
            print(f"[EXTREME] {mode} adapter unavailable: {exc}")
            return None

        if adapter is not None:
            self._adapters[mode] = adapter
        return adapter

    def _create_adapter(self, mode: str) -> Any | None:
        """Create one runtime adapter on demand."""
        if mode == "protocol":
            # Native CDP is opt-in via use_native_cdp=True. By default we use
            # Playwright which has auto-wait, network-idle detection, and built-in
            # batching that makes it significantly faster for real-world test suites.
            if self.use_native_cdp and self.browser_name == "chromium":
                from .adapters.native import NativeExecutorAdapter

                def _native_factory(**kw: Any) -> Any:
                    from .adapters.native import _ExtremeNativeRuntime
                    return _ExtremeNativeRuntime(
                        headless=kw.get("headless", self.headless),
                        browser_name=kw.get("browser_name", self.browser_name),
                    )

                return NativeExecutorAdapter(
                    factory=_native_factory,
                    browser_name=self.browser_name,
                    headless=self.headless,
                )

            from .adapters.playwright import PlaywrightExecutorAdapter

            def _pw_factory(**kw: Any) -> Any:
                from .adapters.playwright import _ExtremePlaywrightRuntime
                return _ExtremePlaywrightRuntime(
                    headless=kw.get("headless", self.headless),
                    browser_name=kw.get("browser_name", self.browser_name),
                )

            return PlaywrightExecutorAdapter(
                factory=_pw_factory,
                browser_name=self.browser_name,
                headless=self.headless,
            )

        if mode == "grid":
            from config import get_settings
            from .adapters.selenium import SeleniumExecutorAdapter

            def _sel_factory(**kw: Any) -> Any:
                from .adapters.selenium import _ExtremeSeleniumRuntime
                settings = get_settings()
                return _ExtremeSeleniumRuntime(
                    grid_url=getattr(settings, "selenium_grid_url", None),
                    headless=kw.get("headless", True),
                )

            return SeleniumExecutorAdapter(factory=_sel_factory)

        if mode == "in_browser":
            if self.use_native_cdp and self.browser_name == "chromium":
                # Native CDP handles all modes; no separate in_browser adapter needed
                return None

            from .adapters.cypress import CypressExecutorAdapter

            def _cy_factory(**kw: Any) -> Any:
                return None

            return CypressExecutorAdapter(factory=_cy_factory)

        return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _preferred_mode(self) -> str:
        """Return the preferred execution mode for this profile."""
        from .profiles import get_profile
        profile = get_profile(self.strategy_profile)
        preferred = profile.preferred_mode
        if preferred == "auto" or preferred not in self._adapter_specs:
            # Fall back to first available adapter spec (not runtime adapter)
            for mode in ("protocol", "grid", "in_browser"):
                if mode in self._adapter_specs:
                    return mode
        return preferred
