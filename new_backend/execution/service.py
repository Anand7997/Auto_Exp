"""Execution service – extracts repeated DB queries from execution routes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from common.db import get_db_connection


# ---------------------------------------------------------------------------
# Domain types
# ---------------------------------------------------------------------------

@dataclass
class TestCaseMetadata:
    project_name: str
    module_name: str


@dataclass
class TestStep:
    tc_id: Optional[str]
    step_no: int
    description: str
    element_name: str
    action_type: str
    xpath: str
    values: Optional[str]


@dataclass
class ExcelMapping:
    original_name: str
    sheet_name: str
    file_path: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_TABLE_CLEAN = re.compile(r"[^A-Za-z0-9_ ]")


def _safe_table_name(project: str, module: str, testcase: str) -> str:
    """Build the dynamic test-step table name from identifiers."""
    clean = lambda s: _TABLE_CLEAN.sub("", s).replace(" ", "_")
    return f"{clean(project)}_{clean(module)}_{clean(testcase)}"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def fetch_testcase_metadata(testcase_name: str) -> Optional[TestCaseMetadata]:
    """Return project + module names for a given test case, or None if missing."""
    sql = """\
        SELECT COALESCE(p1.name, p2.name, 'Unknown') AS project_name,
               COALESCE(m.module_name, 'Unknown')     AS module_name
        FROM   TestCases tc
        LEFT JOIN Modules  m  ON tc.module_id  = m.id
        LEFT JOIN Projects p1 ON tc.project_id = p1.id
        LEFT JOIN Projects p2 ON m.project_id  = p2.id
        WHERE  tc.name = ?
    """
    conn = get_db_connection()
    try:
        row = conn.cursor().execute(sql, testcase_name).fetchone()
        if not row:
            return None
        return TestCaseMetadata(project_name=row.project_name, module_name=row.module_name)
    finally:
        conn.close()


def fetch_test_steps(table_name: str) -> list[TestStep]:
    """Fetch ordered test steps from a dynamic table.  Returns [] if the table doesn't exist."""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        exists = cur.execute(
            "SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'",
            table_name,
        ).fetchone()[0]
        if not exists:
            return []

        rows = cur.execute(
            f"SELECT tc_id, step_no, test_step_description, element_name, "
            f"action_type, xpath, [values] FROM [{table_name}] ORDER BY step_no"
        ).fetchall()
        return [
            TestStep(
                tc_id=getattr(r, "tc_id", None),
                step_no=r.step_no,
                description=r.test_step_description,
                element_name=r.element_name,
                action_type=r.action_type,
                xpath=r.xpath,
                values=getattr(r, "values", None),
            )
            for r in rows
        ]
    finally:
        conn.close()


def fetch_excel_mapping(testcase_name: str) -> Optional[ExcelMapping]:
    """Resolve the Excel file + sheet mapped to a test case.

    Tries ExcelMapping table first, then legacy TestCases columns, with
    case-insensitive fallbacks at each stage.
    """
    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # --- ExcelMapping join (exact, then case-insensitive) ---
        for where in ("tc.name = ?", "LOWER(tc.name) = LOWER(?)"):
            row = cur.execute(
                f"SELECT TOP 1 v.original_name, em.sheet_name "
                f"FROM [dbo].[ExcelMapping] em "
                f"INNER JOIN [dbo].[TestCases] tc ON tc.id = em.testcase_id "
                f"LEFT JOIN [dbo].[Values] v ON v.id = em.excel_file_id "
                f"WHERE {where}",
                testcase_name,
            ).fetchone()
            if row and row.original_name:
                file_path = _resolve_file_path(cur, row.original_name)
                return ExcelMapping(
                    original_name=row.original_name,
                    sheet_name=row.sheet_name or "",
                    file_path=file_path,
                )

        # --- Legacy columns on TestCases ---
        for where in ("name = ?", "LOWER(name) = LOWER(?)"):
            row = cur.execute(
                f"SELECT mapped_excel_file_name, mapped_excel_sheet_name "
                f"FROM [dbo].[TestCases] WHERE {where}",
                testcase_name,
            ).fetchone()
            if row and row.mapped_excel_file_name:
                file_path = _resolve_file_path(cur, row.mapped_excel_file_name)
                return ExcelMapping(
                    original_name=row.mapped_excel_file_name,
                    sheet_name=row.mapped_excel_sheet_name or "",
                    file_path=file_path,
                )

        return None
    finally:
        conn.close()


def fetch_user_info(email: str) -> Optional[dict]:
    """Return {username, role} for an approved user, or None."""
    conn = get_db_connection()
    try:
        row = conn.cursor().execute(
            "SELECT username, role FROM Authentication WHERE email = ? AND status = 'Approved'",
            email,
        ).fetchone()
        if not row:
            return None
        return {"username": row.username, "role": row.role}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------

def _resolve_file_path(cur, original_name: str) -> Optional[str]:
    """Look up the physical file path for an Excel file by original_name."""
    for where in ("original_name = ?", "LOWER(original_name) = LOWER(?)"):
        row = cur.execute(
            f"SELECT TOP 1 file_path FROM [Values] WHERE {where} AND status = 'Active' ORDER BY id DESC",
            original_name,
        ).fetchone()
        if row:
            return row.file_path
    return None
