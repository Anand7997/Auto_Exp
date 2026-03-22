"""Tests for admin service layer."""

from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Fixture: import the module with mocked DB dependency
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _mock_db(monkeypatch):
    """Replace get_db_connection in admin.service so no real DB is needed."""
    fake_conn = MagicMock()
    monkeypatch.setattr("admin.service.get_db_connection", lambda **kw: fake_conn)
    return fake_conn


@pytest.fixture
def admin_service():
    from admin.service import (
        AdminServiceError,
        list_users,
        approve_user,
        reject_user,
        create_user,
        update_user,
        delete_user,
        list_functions,
        assign_function,
        get_function_assignments,
        remove_function_assignment,
        list_unassigned_workspace_assets,
        assign_workspace_ownership,
    )
    return types.SimpleNamespace(
        AdminServiceError=AdminServiceError,
        list_users=list_users,
        approve_user=approve_user,
        reject_user=reject_user,
        create_user=create_user,
        update_user=update_user,
        delete_user=delete_user,
        list_functions=list_functions,
        assign_function=assign_function,
        get_function_assignments=get_function_assignments,
        remove_function_assignment=remove_function_assignment,
        list_unassigned_workspace_assets=list_unassigned_workspace_assets,
        assign_workspace_ownership=assign_workspace_ownership,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestListUsers:
    def test_returns_users(self, admin_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.fetchall.return_value = [
            (1, "alice", "alice@test.com", "Approved", "Admin", None, None),
        ]
        result = admin_service.list_users()
        assert len(result) == 1
        assert result[0]["username"] == "alice"


class TestApproveUser:
    def test_raises_on_missing_user(self, admin_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.rowcount = 0
        with pytest.raises(admin_service.AdminServiceError, match="not found"):
            admin_service.approve_user(user_id=999, role="User")


class TestRejectUser:
    def test_raises_on_missing_user(self, admin_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.rowcount = 0
        with pytest.raises(admin_service.AdminServiceError, match="not found"):
            admin_service.reject_user(user_id=999)


class TestCreateUser:
    def test_raises_on_duplicate_email(self, admin_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.fetchone.return_value = MagicMock(id=1)  # existing user
        with pytest.raises(admin_service.AdminServiceError, match="already exists"):
            admin_service.create_user(username="bob", email="bob@test.com", password="pass123", role="User")


class TestWorkspaceOwnershipInventory:
    def test_returns_unassigned_assets(self, admin_service, _mock_db):
        cursor = _mock_db.cursor.return_value
        cursor.fetchone.side_effect = [(1,), (1,), (1,)]
        cursor.fetchall.side_effect = [
            [(1, "alice", "alice@test.com", "Admin")],
            [(10, "Legacy Project", "Needs owner", None, 2, 5)],
            [(20, "Legacy Module", "Needs owner", None, 10, "Legacy Project", 1, 3)],
            [(30, "TC-001", "Legacy Test", "Needs owner", "smoke", None, 10, "Legacy Project", 20, "Legacy Module", 1, 1)],
        ]

        result = admin_service.list_unassigned_workspace_assets()

        assert result["summary"] == {"projects": 1, "modules": 1, "testcases": 1}
        assert result["users"][0]["email"] == "alice@test.com"
        assert result["projects"][0]["unassigned_module_count"] == 2
        assert result["modules"][0]["requires_project_assignment"] is True
        assert result["testcases"][0]["requires_module_assignment"] is True


class TestAssignWorkspaceOwnership:
    def test_rejects_empty_selection(self, admin_service):
        with pytest.raises(admin_service.AdminServiceError, match="At least one asset"):
            admin_service.assign_workspace_ownership("project", [], "owner@test.com")

    def test_assigns_module_with_cascading_counts(self, admin_service, _mock_db, monkeypatch):
        import admin.service as service_module

        cursor = _mock_db.cursor.return_value
        cursor.fetchone.return_value = (99,)

        monkeypatch.setattr(service_module, "_table_exists", lambda *_args, **_kwargs: True)

        def execute_side_effect(query, params=None):
            if "UPDATE Projects" in query:
                cursor.rowcount = 1
            elif "UPDATE Modules" in query:
                cursor.rowcount = 2
            elif "UPDATE TestSuites" in query:
                cursor.rowcount = 3
            elif "UPDATE TestCases" in query:
                cursor.rowcount = 4
            else:
                cursor.rowcount = 0
            return None

        cursor.execute.side_effect = execute_side_effect

        result = admin_service.assign_workspace_ownership("module", [5, 5], "owner@test.com")

        assert result["asset_type"] == "module"
        assert result["assigned_to"] == "owner@test.com"
        assert result["selected_count"] == 1
        assert result["projects_assigned"] == 1
        assert result["modules_assigned"] == 2
        assert result["test_suites_assigned"] == 3
        assert result["testcases_assigned"] == 4
        _mock_db.commit.assert_called_once()
