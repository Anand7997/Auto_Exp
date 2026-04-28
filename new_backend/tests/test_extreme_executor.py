from __future__ import annotations

from types import SimpleNamespace

import execution.extreme.executor as extreme_executor_module


class FakeFrameworkExecutor:
    def __init__(self) -> None:
        self.browser = None
        self.driver = None
        self.page = None
        self.launch_calls = 0
        self.close_calls = 0

    def launch_browser(self) -> bool:
        self.launch_calls += 1
        self.browser = object()
        self.page = object()
        return True

    def close_browser(self) -> None:
        self.close_calls += 1
        self.browser = None
        self.page = None


class FakeAdapter:
    def __init__(self, name: str = "playwright", mode: str = "protocol") -> None:
        self.name = name
        self.mode = mode
        self._executor_instance = None

    def build_executor(self):
        if self._executor_instance is None:
            self._executor_instance = FakeFrameworkExecutor()
        return self._executor_instance

    def capabilities(self) -> dict[str, object]:
        return {
            "name": self.name,
            "mode": self.mode,
            "display_name": "Fake Adapter",
            "feature_flags": ["test"],
        }


def test_health_check_uses_lazy_adapter_probe(monkeypatch):
    monkeypatch.setattr(extreme_executor_module, "_PERSISTENCE_AVAILABLE", False)
    monkeypatch.setattr(
        extreme_executor_module.ExtremeTestExecutor,
        "_create_adapter",
        lambda self, mode: (_ for _ in ()).throw(AssertionError("runtime adapter load should be lazy")),
    )
    monkeypatch.setattr(
        extreme_executor_module,
        "_probe_adapter_spec",
        lambda mode, spec: {
            **spec,
            "status": "ready",
            "module_available": True,
            "dependency_status": {dependency: "available" for dependency in spec.get("dependencies", [])},
            "lazy_loaded": False,
        },
    )

    executor = extreme_executor_module.ExtremeTestExecutor()
    health = executor.health_check()

    assert executor._adapters == {}
    assert sorted(health["available_modes"]) == ["grid", "in_browser", "protocol"]
    assert health["adapters"]["protocol"]["lazy_loaded"] is False
    assert "lazy adapter probing" in health["note"]


def test_execute_test_case_loads_runtime_adapters_and_reports_live_browser(monkeypatch):
    monkeypatch.setattr(extreme_executor_module, "_PERSISTENCE_AVAILABLE", False)

    def fake_create_adapter(self, mode: str):
        if mode == "protocol":
            return FakeAdapter()
        return None

    monkeypatch.setattr(
        extreme_executor_module.ExtremeTestExecutor,
        "_create_adapter",
        fake_create_adapter,
    )

    executor = extreme_executor_module.ExtremeTestExecutor()
    executor.pipeline.run_step = lambda **kwargs: {
        "status": "PASS",
        "step_no": kwargs["step_number"],
        "extreme_artifacts": [],
        "extreme_lifecycle_events": [],
        "selector_resolution": {},
        "extreme_strategy": {"adapter_used": "playwright", "selected_mode": "protocol"},
        "ai_analysis": {"confidence": 0.9},
        "duration_ms": 12,
        "error_message": "",
        "action_type": kwargs["step"].get("action_type", "OPEN_URL"),
    }

    result = executor.execute_test_case(
        "smoke",
        [{"action_type": "OPEN_URL", "values": "https://example.com"}],
    )

    assert result["status"] == "PASS"
    assert result["passed_steps"] == 1
    assert result["ai_features"]["real_adapter_dispatch"] is True
    assert result["browser_info"]["launched"] is True
    assert result["browser_info"]["adapters"]["protocol"] == "browser_open"
    assert executor._browser_launched is False
    framework_executor = executor._adapters["protocol"]._executor_instance
    assert framework_executor.launch_calls == 1
    assert framework_executor.close_calls == 1