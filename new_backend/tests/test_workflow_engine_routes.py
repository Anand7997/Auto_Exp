"""Tests for workflow engine route exposure and basic endpoints."""

from __future__ import annotations

from flask import Blueprint, Flask


def _make_dummy_blueprint(name: str, rule: str) -> Blueprint:
    bp = Blueprint(name, __name__)

    @bp.route(rule, methods=["GET"])
    def _ping():
        return {"ok": True}

    return bp


def test_register_domain_blueprints_includes_workflow_engine(monkeypatch):
    import runtime

    app = Flask(__name__)

    monkeypatch.setattr(runtime, "create_admin_blueprint", lambda **_: _make_dummy_blueprint("admin", "/admin/ping"))
    monkeypatch.setattr(runtime, "create_catalog_blueprint", lambda **_: _make_dummy_blueprint("catalog", "/catalog/ping"))
    monkeypatch.setattr(runtime, "create_execution_blueprint", lambda **_: _make_dummy_blueprint("execution", "/execution/ping"))
    monkeypatch.setattr(runtime, "create_reporting_blueprint", lambda **_: _make_dummy_blueprint("reporting", "/reporting/ping"))
    monkeypatch.setattr(runtime, "create_files_blueprint", lambda **_: _make_dummy_blueprint("files", "/files/ping"))
    monkeypatch.setattr(runtime, "create_ai_blueprint", lambda **_: _make_dummy_blueprint("ai", "/ai/ping"))
    monkeypatch.setattr(runtime, "create_traceability_blueprint", lambda: _make_dummy_blueprint("traceability", "/traceability/ping"))
    monkeypatch.setattr(runtime, "create_ai_authoring_blueprint", lambda: _make_dummy_blueprint("ai_authoring", "/ai-authoring/ping"))
    monkeypatch.setattr(runtime, "create_debugging_analysis_blueprint", lambda: _make_dummy_blueprint("debugging", "/debugging/ping"))
    monkeypatch.setattr(
        runtime,
        "create_workflow_engine_blueprint",
        lambda: _make_dummy_blueprint("workflow_engine", "/api/workflows/test-ping"),
    )
    monkeypatch.setattr(runtime, "setup_system_monitor_routes", lambda app: None)

    runtime.register_domain_blueprints(app)

    rules = {rule.rule for rule in app.url_map.iter_rules()}
    assert "/api/workflows/test-ping" in rules


def test_workflow_templates_endpoint_returns_templates():
    from ai.workflow_engine.routes import create_workflow_engine_blueprint

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(create_workflow_engine_blueprint())

    with app.test_client() as client:
        response = client.get("/api/workflows/templates")

    assert response.status_code == 200
    payload = response.get_json()
    assert isinstance(payload["templates"], list)
    assert any(template["id"] == "brd_to_testcases" for template in payload["templates"])


def test_route_endpoint_returns_router_decision(monkeypatch):
    from ai.workflow_engine.routes import create_workflow_engine_blueprint

    class _FakeRouter:
        def route(self, task_description: str, constraints=None):
            return {
                "provider": "openai",
                "model": "gpt-5.4",
                "temperature": 0.3,
                "max_tokens": 4000,
                "prompt_strategy": "structured",
                "domain": "qa_testing",
                "complexity": "high",
                "confidence": 0.9,
                "reasoning": f"routed for {task_description}",
                "estimated_cost": 0.12,
                "estimated_latency_ms": 1800,
            }

    monkeypatch.setattr("ai.workflow_engine.factory.get_router", lambda: _FakeRouter())

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(create_workflow_engine_blueprint())

    with app.test_client() as client:
        response = client.post(
            "/api/workflows/route",
            json={"task_description": "Build a multi-step QA workflow", "constraints": {"max_latency_ms": 2500}},
        )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["routing"]["model"] == "gpt-5.4"
    assert payload["routing"]["domain"] == "qa_testing"
