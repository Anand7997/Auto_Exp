"""Regression tests for ai.debugging_analysis_service."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest


class ScriptedCursor:
    def __init__(self, script):
        self.script = list(script)
        self.description = []
        self.rowcount = 0
        self._fetchone = None
        self._fetchall = []
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if not self.script:
            raise AssertionError(f"Unexpected SQL execution: {sql}")

        entry = self.script.pop(0)
        assert entry["contains"] in sql
        if "params" in entry:
            assert params == entry["params"]

        self.description = entry.get("description", [])
        self.rowcount = entry.get("rowcount", 0)
        self._fetchone = entry.get("fetchone")
        self._fetchall = entry.get("fetchall", [])
        return self

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return self._fetchall


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def test_fetch_execution_raw_data_resolves_testcase_metadata(monkeypatch):
    from ai import debugging_analysis_service as service

    cursor = ScriptedCursor(
        [
            {
                "contains": "FROM selenium_results sr",
                "params": [],
                "description": [
                    ("id",),
                    ("testcase_name",),
                    ("execution_id",),
                    ("result_id",),
                    ("status",),
                    ("executor_type",),
                    ("start_time",),
                    ("end_time",),
                    ("execution_time",),
                    ("total_steps",),
                    ("passed_steps",),
                    ("failed_steps",),
                    ("error_message",),
                    ("step_results",),
                    ("browser",),
                    ("environment",),
                    ("testcase_public_id",),
                ],
                "fetchall": [
                    (
                        1,
                        "Login smoke",
                        "server-exec-1",
                        "result-1",
                        "FAIL",
                        "selenium",
                        datetime(2026, 4, 24, 10, 0, 0),
                        None,
                        "00:00:12",
                        2,
                        1,
                        1,
                        "NoSuchElementException",
                        json.dumps([{"step_no": 2, "status": "FAIL", "tc_id": "TC_LOGIN_001"}]),
                        "Chrome",
                        "qa",
                        "TC_LOGIN_001",
                    )
                ],
            },
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["TC_LOGIN_001"],
                "fetchone": (101, "TC_LOGIN_001", "Login smoke"),
            },
        ]
    )
    conn = FakeConnection(cursor)
    monkeypatch.setattr(service, "get_db_connection", lambda **kwargs: conn)

    result = service.fetch_execution_raw_data(limit=5)

    assert result["total"] == 1
    execution = result["executions"][0]
    assert execution["execution_id"] == "server-exec-1"
    assert execution["result_id"] == "result-1"
    assert execution["testcase_public_id"] == "TC_LOGIN_001"
    assert execution["testcase_db_id"] == 101
    assert execution["step_results"][0]["tc_id"] == "TC_LOGIN_001"
    assert execution["start_time"] == "2026-04-24T10:00:00"
    assert conn.closed is True


def test_preview_solution_fix_collects_step_and_linked_updates(monkeypatch):
    from ai import debugging_analysis_service as service

    cursor = ScriptedCursor(
        [
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["TC_LOGIN_001"],
                "fetchone": (101, "TC_LOGIN_001", "Login smoke"),
            },
            {
                "contains": "FROM pages WHERE page_name = ? AND object_name = ?",
                "params": ["LoginPage", "email_input"],
                "fetchall": [(88, "LoginPage", "email_input", "//old-email")],
            },
            {
                "contains": "FROM [dbo].[TestSteps]",
                "params": ["email_input", "LoginPage", "//input[@name='email']"],
                "fetchall": [(990, 202, 5, "//legacy-email", "email_input", "LoginPage")],
            },
        ]
    )
    conn = FakeConnection(cursor)

    monkeypatch.setattr(service, "get_db_connection", lambda **kwargs: conn)
    monkeypatch.setattr(
        service,
        "fetch_teststeps_for_testcase",
        lambda cur, testcase_id: [
            {
                "id": 12,
                "step_no": 2,
                "xpath": "//old-email",
                "action_type": "input",
                "values": "",
                "expected_result": "",
                "page": "LoginPage",
                "element_name": "email_input",
            },
        ],
    )
    monkeypatch.setattr(service, "_build_file_patch_operations", lambda **kwargs: [])
    service._PREVIEW_CACHE.clear()

    result = service.preview_solution_fix(
        testcase_id="TC_LOGIN_001",
        solution_id="ai_heal_123",
        implementation_data={
            "step_no": 2,
            "new_xpath": "//input[@name='email']",
            "page_name": "LoginPage",
            "element_name": "email_input",
        },
    )

    assert result["success"] is True
    assert result["can_apply"] is True
    assert result["testcase_db_id"] == 101
    assert result["operation_count"] == 3
    assert any("Step 2:" in change for change in result["changes_summary"])
    assert {patch["kind"] for patch in result["patches"]} == {
        "db_step_update",
        "db_page_object_update",
        "db_linked_step_xpath_sync",
    }
    assert conn.closed is True


def test_implement_solution_applies_confirmed_preview_and_creates_backup(monkeypatch):
    from ai import debugging_analysis_service as service

    preview_cursor = ScriptedCursor(
        [
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["TC_LOGIN_001"],
                "fetchone": (101, "TC_LOGIN_001", "Login smoke"),
            },
            {
                "contains": "FROM pages WHERE page_name = ? AND object_name = ?",
                "params": ["LoginPage", "email_input"],
                "fetchall": [(88, "LoginPage", "email_input", "//old-email")],
            },
            {
                "contains": "FROM [dbo].[TestSteps]",
                "params": ["email_input", "LoginPage", "//input[@name='email']"],
                "fetchall": [(990, 202, 5, "//legacy-email", "email_input", "LoginPage")],
            },
        ]
    )
    apply_cursor = ScriptedCursor(
        [
            {
                "contains": "UPDATE [dbo].[TestSteps]",
                "params": ["//input[@name='email']", "input", "", "", 12],
                "rowcount": 1,
            },
            {
                "contains": "UPDATE pages SET xpath = ?, updated_at = GETUTCDATE() WHERE id = ?",
                "params": ["//input[@name='email']", 88],
                "rowcount": 1,
            },
            {
                "contains": "UPDATE [dbo].[TestSteps] SET xpath = ? WHERE id = ?",
                "params": ["//input[@name='email']", 990],
                "rowcount": 1,
            },
        ]
    )
    preview_conn = FakeConnection(preview_cursor)
    apply_conn = FakeConnection(apply_cursor)
    connections = [preview_conn, apply_conn]
    backup_root = Path.cwd() / ".pytest_debug_backups_case" / ".debug_fix_backups"
    backup_root.parent.mkdir(parents=True, exist_ok=True)

    try:
        monkeypatch.setattr(service, "DEBUG_BACKUP_ROOT", backup_root)
        monkeypatch.setattr(service, "get_db_connection", lambda **kwargs: connections.pop(0))
        monkeypatch.setattr(
            service,
            "fetch_teststeps_for_testcase",
            lambda cur, testcase_id: [
                {
                    "id": 12,
                    "step_no": 2,
                    "xpath": "//old-email",
                    "action_type": "input",
                    "values": "",
                    "expected_result": "",
                    "page": "LoginPage",
                    "element_name": "email_input",
                }
            ],
        )
        monkeypatch.setattr(service, "_build_file_patch_operations", lambda **kwargs: [])
        service._PREVIEW_CACHE.clear()

        preview = service.preview_solution_fix(
            testcase_id="TC_LOGIN_001",
            solution_id="ai_heal_123",
            implementation_data={
                "step_no": 2,
                "new_xpath": "//input[@name='email']",
                "page_name": "LoginPage",
                "element_name": "email_input",
            },
        )

        result = service.implement_solution(
            testcase_id="TC_LOGIN_001",
            solution_id="ai_heal_123",
            implementation_data={
                "step_no": 2,
                "new_xpath": "//input[@name='email']",
                "page_name": "LoginPage",
                "element_name": "email_input",
            },
            preview_id=preview["preview_id"],
            confirm=True,
            applied_by="tester@example.com",
        )

        assert result["success"] is True
        assert len(result["changes_applied"]) == 3
        assert apply_conn.committed is True
        manifest_path = service.DEBUG_BACKUP_ROOT / result["backup_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert len(manifest["operations"]) == 3
        assert preview_conn.closed is True
        assert apply_conn.closed is True
    finally:
        shutil.rmtree(backup_root.parent, ignore_errors=True)


def test_implement_solution_rebuilds_preview_when_cached_preview_is_missing(monkeypatch):
    from ai import debugging_analysis_service as service

    preview_cursor = ScriptedCursor(
        [
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["TC_LOGIN_001"],
                "fetchone": (101, "TC_LOGIN_001", "Login smoke"),
            },
            {
                "contains": "FROM pages WHERE page_name = ? AND object_name = ?",
                "params": ["LoginPage", "email_input"],
                "fetchall": [(88, "LoginPage", "email_input", "//old-email")],
            },
            {
                "contains": "FROM [dbo].[TestSteps]",
                "params": ["email_input", "LoginPage", "//input[@name='email']"],
                "fetchall": [(990, 202, 5, "//legacy-email", "email_input", "LoginPage")],
            },
        ]
    )
    apply_cursor = ScriptedCursor(
        [
            {
                "contains": "UPDATE [dbo].[TestSteps]",
                "params": ["//input[@name='email']", "input", "", "", 12],
                "rowcount": 1,
            },
            {
                "contains": "UPDATE pages SET xpath = ?, updated_at = GETUTCDATE() WHERE id = ?",
                "params": ["//input[@name='email']", 88],
                "rowcount": 1,
            },
            {
                "contains": "UPDATE [dbo].[TestSteps] SET xpath = ? WHERE id = ?",
                "params": ["//input[@name='email']", 990],
                "rowcount": 1,
            },
        ]
    )
    preview_conn = FakeConnection(preview_cursor)
    apply_conn = FakeConnection(apply_cursor)
    connections = [preview_conn, apply_conn]
    backup_root = Path.cwd() / ".pytest_debug_backups_case_rebuild" / ".debug_fix_backups"
    backup_root.parent.mkdir(parents=True, exist_ok=True)

    try:
        monkeypatch.setattr(service, "DEBUG_BACKUP_ROOT", backup_root)
        monkeypatch.setattr(service, "get_db_connection", lambda **kwargs: connections.pop(0))
        monkeypatch.setattr(
            service,
            "fetch_teststeps_for_testcase",
            lambda cur, testcase_id: [
                {
                    "id": 12,
                    "step_no": 2,
                    "xpath": "//old-email",
                    "action_type": "input",
                    "values": "",
                    "expected_result": "",
                    "page": "LoginPage",
                    "element_name": "email_input",
                }
            ],
        )
        monkeypatch.setattr(service, "_build_file_patch_operations", lambda **kwargs: [])
        service._PREVIEW_CACHE.clear()

        result = service.implement_solution(
            testcase_id="TC_LOGIN_001",
            solution_id="ai_heal_123",
            implementation_data={
                "step_no": 2,
                "new_xpath": "//input[@name='email']",
                "new_action_type": "input",
                "new_value": "",
                "new_expected_result": "",
                "page_name": "LoginPage",
                "element_name": "email_input",
            },
            preview_id="missing-preview-id",
            confirm=True,
            applied_by="tester@example.com",
        )

        assert result["success"] is True
        assert result["preview_rebuilt"] is True
        assert result["preview_id"] != "missing-preview-id"
        assert len(result["changes_applied"]) == 3
        assert apply_conn.committed is True
        assert preview_conn.closed is True
        assert apply_conn.closed is True
    finally:
        shutil.rmtree(backup_root.parent, ignore_errors=True)


def test_implement_solution_falls_back_to_result_context_when_testcase_identifier_is_wrong(monkeypatch):
    from ai import debugging_analysis_service as service

    cursor = ScriptedCursor(
        [
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["wrong-testcase-id"],
                "fetchone": None,
            },
            {
                "contains": "FROM selenium_results",
                "params": ["result-42", "result-42"],
                "fetchone": ("", "Checkout smoke", json.dumps([{"step_no": 4, "tc_id": "TC_CHECKOUT_004"}])),
            },
            {
                "contains": "FROM TestCases WHERE testcase_id = ?",
                "params": ["TC_CHECKOUT_004"],
                "fetchone": (404, "TC_CHECKOUT_004", "Checkout smoke"),
            },
        ]
    )
    conn = FakeConnection(cursor)

    monkeypatch.setattr(service, "get_db_connection", lambda **kwargs: conn)
    monkeypatch.setattr(
        service,
        "fetch_teststeps_for_testcase",
        lambda cur, testcase_id: [
            {
                "id": 44,
                "step_no": 4,
                "xpath": "//stale-xpath",
                "action_type": "click",
                "values": "",
                "expected_result": "",
            }
        ],
    )
    monkeypatch.setattr(service, "_build_file_patch_operations", lambda **kwargs: [])
    service._PREVIEW_CACHE.clear()

    result = service.implement_solution(
        testcase_id="wrong-testcase-id",
        solution_id="ai_heal_456",
        implementation_data={
            "step_no": 4,
            "new_xpath": "//button[@data-testid='checkout']",
            "result_id": "result-42",
        },
    )

    assert result["success"] is False
    assert result["preview_required"] is True
    assert result["preview"]["testcase_db_id"] == 404
    assert result["preview"]["can_apply"] is True
    assert conn.closed is True


def test_generate_solutions_builds_dual_provider_consensus(monkeypatch):
    from ai import debugging_analysis_service as service

    monkeypatch.setattr(service, "_AI_AVAILABLE", True)
    monkeypatch.setattr(
        service,
        "get_available_ai_providers",
        lambda selected_model=None: {
            "openai": SimpleNamespace(provider="openai", model="gpt-5.4"),
            "anthropic": SimpleNamespace(provider="anthropic", model="claude-sonnet-4-20250514"),
        },
    )
    monkeypatch.setattr(service, "generate_code_technique_solutions", lambda **kwargs: [])

    def fake_triage(**kwargs):
        model = kwargs.get("selected_model")
        provider = "anthropic" if "claude" in str(model) else "openai"
        return {
            "category": "locator_broken",
            "confidence": 0.81 if provider == "openai" else 0.9,
            "root_cause": f"{provider} traced the issue to a brittle locator",
            "suggested_fix": f"{provider} recommends updating the selector",
            "model_used": model,
        }

    def fake_comprehensive_fix(**kwargs):
        provider = kwargs.get("provider") or ("anthropic" if "claude" in str(kwargs.get("selected_model")) else "openai")
        return {
            "solution_id": f"{provider}-comp",
            "type": "ai_comprehensive",
            "title": "AI Comprehensive Fix",
            "description": f"{provider} detailed fix",
            "suggested_fix": f"{provider} detailed fix",
            "root_cause": f"{provider} root cause",
            "corrected_xpath": f"//button[@data-provider='{provider}']",
            "code_snippet": f"# {provider} patch",
            "confidence": 0.72 if provider == "openai" else 0.94,
            "recommendations": [f"{provider} recommendation"],
            "side_effects": [f"{provider} side effect"],
            "model_used": kwargs.get("selected_model"),
        }

    def fake_peer_review(**kwargs):
        return {
            "reviewer_provider": kwargs["reviewer_provider"],
            "reviewer_label": kwargs["reviewer_provider"].title(),
            "reviewer_model": kwargs["reviewer_model"],
            "recommended_provider": "anthropic",
            "recommendation_strength": "most_recommended",
            "rationale": "Anthropic fix is more precise and safer to apply.",
            "agreements": ["Both models agree the locator is brittle."],
            "concerns": ["The OpenAI fix is broader than necessary."],
        }

    monkeypatch.setattr(service, "ai_triage_failure", fake_triage)
    monkeypatch.setattr(service, "_generate_ai_comprehensive_fix", fake_comprehensive_fix)
    monkeypatch.setattr(service, "_generate_peer_review", fake_peer_review)

    result = service.generate_solutions(
        flaw_id="flaw-1",
        result_id="result-1",
        step_no=3,
        testcase_name="Checkout",
        testcase_public_id="TC_CHECKOUT_003",
        error_message="NoSuchElementException: unable to locate element",
        xpath="//button[@id='checkout']",
        element_name="checkout_button",
        page_name="CheckoutPage",
        action_type="click",
        category="locator_broken",
        executor_type="selenium",
    )

    solutions = result["solutions"]
    assert result["total_solutions"] == len(solutions)
    assert solutions[0]["type"] == "ai_consensus"
    assert solutions[0]["recommended_provider"] == "anthropic"
    assert solutions[0]["recommendation_strength"] == "most_recommended"
    assert solutions[0]["comparison"]["reviews"][0]["recommended_provider"] == "anthropic"
    assert solutions[0]["can_implement"] is True
    assert any(solution["title"] == "OpenAI Root-Cause Analysis" for solution in solutions)
    assert any(solution["title"] == "Anthropic Root-Cause Analysis" for solution in solutions)
    assert any(solution["title"] == "OpenAI Suggested Fix" for solution in solutions)
    assert any(solution["title"] == "Anthropic Suggested Fix" for solution in solutions)
