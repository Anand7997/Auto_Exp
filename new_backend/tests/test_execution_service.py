"""Tests for execution service layer."""

from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock

import pytest


@pytest.fixture(autouse=True)
def _mock_db(monkeypatch):
    """Replace get_db_connection in execution.service so no real DB is needed."""
    fake_conn = MagicMock()
    monkeypatch.setattr("execution.service.get_db_connection", lambda **kw: fake_conn)
    return fake_conn


@pytest.fixture
def execution_service():
    from execution.service import (
        fetch_testcase_metadata,
        fetch_test_steps,
        fetch_excel_mapping,
        fetch_user_info,
        TestCaseMetadata,
        TestStep,
        ExcelMapping,
    )
    import types
    return types.SimpleNamespace(
        fetch_testcase_metadata=fetch_testcase_metadata,
        fetch_test_steps=fetch_test_steps,
        fetch_excel_mapping=fetch_excel_mapping,
        fetch_user_info=fetch_user_info,
        TestCaseMetadata=TestCaseMetadata,
        TestStep=TestStep,
        ExcelMapping=ExcelMapping,
    )


class TestFetchTestcaseMetadata:
    def test_returns_metadata(self, execution_service, _mock_db):
        # The service does: conn.cursor().execute(sql, name).fetchone()
        # With MagicMock, cursor() returns cursor.return_value, execute() returns execute.return_value, etc.
        cursor = _mock_db.cursor.return_value
        row = MagicMock()
        row.project_name = "MyProject"
        row.module_name = "MyModule"
        cursor.execute.return_value.fetchone.return_value = row

        result = execution_service.fetch_testcase_metadata("TC_001")
        assert result is not None
        assert result.project_name == "MyProject"
        assert result.module_name == "MyModule"

    def test_returns_none_when_not_found(self, execution_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.execute.return_value.fetchone.return_value = None

        result = execution_service.fetch_testcase_metadata("NonExistent")
        assert result is None


class TestFetchTestSteps:
    def test_returns_empty_when_table_missing(self, execution_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        # fetch_test_steps does: cur.execute(...).fetchone()[0]
        cursor.execute.return_value.fetchone.return_value = (0,)

        result = execution_service.fetch_test_steps("Proj_Mod_TC")
        assert result == []

    def test_returns_steps_when_table_exists(self, execution_service, _mock_db):
        cursor = _mock_db.cursor.return_value

        step_row = MagicMock()
        step_row.tc_id = "1"
        step_row.step_no = 1
        step_row.test_step_description = "Open browser"
        step_row.element_name = "browser"
        step_row.action_type = "open"
        step_row.xpath = ""
        step_row.values = None

        # First execute call (exists check) returns fetchone=(1,)
        # Second execute call (SELECT steps) returns fetchall=[step_row]
        exists_result = MagicMock()
        exists_result.fetchone.return_value = (1,)
        steps_result = MagicMock()
        steps_result.fetchall.return_value = [step_row]
        cursor.execute.side_effect = [exists_result, steps_result]

        result = execution_service.fetch_test_steps("Proj_Mod_TC")
        assert len(result) == 1
        assert result[0].step_no == 1


class TestFetchUserInfo:
    def test_returns_user_info(self, execution_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        row = MagicMock()
        row.username = "alice"
        row.role = "User"
        cursor.execute.return_value.fetchone.return_value = row

        result = execution_service.fetch_user_info("alice@test.com")
        assert result == {"username": "alice", "role": "User"}

    def test_returns_none_for_unknown_user(self, execution_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.execute.return_value.fetchone.return_value = None

        result = execution_service.fetch_user_info("nobody@test.com")
        assert result is None
