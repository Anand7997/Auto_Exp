"""
Phase 4 – Requirement-to-Test-to-Run traceability, flaky-test detection,
failure clustering, coverage dashboard, and stability scoring.

All queries target the existing SQL Server tables (selenium_results,
TestCases, BRD, Modules, Projects, ReusableBusinessModules, etc.).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from common.db import get_db_connection
from common.runtime_helpers import format_timestamp


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_int(val: Any, fallback: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return fallback


def _safe_float(val: Any, fallback: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return fallback


def _json_load(raw: Any) -> Any:
    if raw in (None, ""):
        return []
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(str(raw))
    except Exception:
        return []


def _clean_text(value: Any, max_length: int | None = None) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if max_length and len(text) > max_length:
        return text[: max_length - 1].rstrip()
    return text


def _coerce_int_or_none(value: Any) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _clamp_confidence(value: Any, fallback: float = 1.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = fallback
    return round(max(0.0, min(1.0, parsed)), 3)


def ensure_requirement_traceability_schema(conn=None) -> None:
    """Create/upgrade persistent requirement-test-run traceability storage."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            IF OBJECT_ID('RequirementTraceability', 'U') IS NULL
            CREATE TABLE RequirementTraceability (
                id INT IDENTITY(1,1) PRIMARY KEY,
                brd_id INT NULL,
                requirement_ref NVARCHAR(255) NOT NULL,
                requirement_title NVARCHAR(500) NULL,
                requirement_text NVARCHAR(MAX) NULL,
                project_id INT NULL,
                module_id INT NULL,
                testcase_db_id INT NULL,
                testcase_id NVARCHAR(MAX) NULL,
                testcase_name NVARCHAR(MAX) NULL,
                source_type NVARCHAR(50) NOT NULL DEFAULT 'brd_generation',
                source_confidence FLOAT NULL,
                created_by NVARCHAR(255) NULL,
                created_at DATETIME DEFAULT GETUTCDATE(),
                generation_mode NVARCHAR(50) NULL,
                model_used NVARCHAR(255) NULL
            )
            """
        )
        cursor.execute(
            """
            IF OBJECT_ID('RequirementTraceability', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'RequirementTraceability' AND COLUMN_NAME = 'model_used'
            )
            ALTER TABLE RequirementTraceability ADD model_used NVARCHAR(255) NULL
            """
        )
        cursor.execute(
            """
            IF OBJECT_ID('RequirementTraceability', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_RequirementTraceability_Brd'
                  AND object_id = OBJECT_ID('RequirementTraceability')
            )
            CREATE INDEX IX_RequirementTraceability_Brd ON RequirementTraceability(brd_id)
            """
        )
        cursor.execute(
            """
            IF OBJECT_ID('RequirementTraceability', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_RequirementTraceability_Testcase'
                  AND object_id = OBJECT_ID('RequirementTraceability')
            )
            CREATE INDEX IX_RequirementTraceability_Testcase ON RequirementTraceability(testcase_db_id)
            """
        )
        cursor.execute(
            """
            IF OBJECT_ID('RequirementTraceability', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_RequirementTraceability_ProjectModule'
                  AND object_id = OBJECT_ID('RequirementTraceability')
            )
            CREATE INDEX IX_RequirementTraceability_ProjectModule ON RequirementTraceability(project_id, module_id)
            """
        )

        for column_name, column_type in (
            ("source_brd_ids", "NVARCHAR(MAX) NULL"),
            ("source_requirement_refs", "NVARCHAR(MAX) NULL"),
            ("source_generation_mode", "NVARCHAR(50) NULL"),
            ("source_model", "NVARCHAR(255) NULL"),
        ):
            cursor.execute(
                f"""
                IF OBJECT_ID('TestCases', 'U') IS NOT NULL
                AND NOT EXISTS (
                    SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = '{column_name}'
                )
                ALTER TABLE [dbo].[TestCases] ADD {column_name} {column_type}
                """
            )

        if owns_conn:
            conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()


def normalize_requirement_sources(
    testcase_data: dict[str, Any],
    source_brd_files: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Return normalized requirement references for a generated/imported testcase.

    AI-generated cases can provide source_requirements. Direct imports fall back
    to a BRD-level requirement row for every selected source file.
    """
    source_lookup: dict[int, dict[str, Any]] = {}
    normalized_sources: list[dict[str, Any]] = []
    for source in source_brd_files or []:
        source_id = _coerce_int_or_none(source.get("id") or source.get("brd_id"))
        normalized = {
            "id": source_id,
            "original_name": _clean_text(source.get("original_name") or source.get("file_name"), 500),
            "file_type": _clean_text(source.get("file_type"), 50),
            "upload_mode": _clean_text(source.get("upload_mode"), 100),
        }
        normalized_sources.append(normalized)
        if source_id is not None:
            source_lookup[source_id] = normalized

    raw_requirements = (
        testcase_data.get("source_requirements")
        or testcase_data.get("requirement_refs")
        or testcase_data.get("requirements")
        or []
    )
    if isinstance(raw_requirements, str):
        raw_requirements = [
            item.strip()
            for item in re.split(r"[\n,;]+", raw_requirements)
            if item and item.strip()
        ]
    if isinstance(raw_requirements, dict):
        raw_requirements = [raw_requirements]
    if not isinstance(raw_requirements, list):
        raw_requirements = []

    requirements: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_requirements, start=1):
        if isinstance(raw, dict):
            brd_id = _coerce_int_or_none(raw.get("brd_id") or raw.get("source_brd_id"))
            source = source_lookup.get(brd_id) if brd_id is not None else None
            if source is None and len(normalized_sources) == 1:
                source = normalized_sources[0]
                brd_id = source.get("id")
            ref = _clean_text(
                raw.get("requirement_ref")
                or raw.get("id")
                or raw.get("ref")
                or raw.get("requirement_id"),
                255,
            )
            title = _clean_text(
                raw.get("requirement_title") or raw.get("title") or raw.get("name"),
                500,
            )
            text = _clean_text(raw.get("requirement_text") or raw.get("text") or raw.get("description"))
            confidence = _clamp_confidence(raw.get("confidence"), fallback=0.8)
        else:
            source = normalized_sources[0] if len(normalized_sources) == 1 else None
            brd_id = source.get("id") if source else None
            ref = _clean_text(raw, 255)
            title = ""
            text = _clean_text(raw)
            confidence = 0.75

        if not ref:
            ref = f"BRD-{brd_id}-REQ-{index:03d}" if brd_id is not None else f"REQ-{index:03d}"
        if not title:
            title = text[:120] if text else ref
        requirements.append({
            "brd_id": brd_id,
            "requirement_ref": ref,
            "requirement_title": title,
            "requirement_text": text,
            "source_confidence": confidence,
        })

    if not requirements:
        for index, source in enumerate(normalized_sources, start=1):
            source_id = source.get("id")
            ref = f"BRD-{source_id}" if source_id is not None else f"SOURCE-{index}"
            title = source.get("original_name") or ref
            requirements.append({
                "brd_id": source_id,
                "requirement_ref": ref,
                "requirement_title": title,
                "requirement_text": title,
                "source_confidence": 1.0,
            })

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[int | None, str]] = set()
    for requirement in requirements:
        key = (requirement.get("brd_id"), requirement["requirement_ref"].lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(requirement)
    return deduped


def record_requirement_traceability_links(
    conn,
    *,
    testcase_db_id: int,
    testcase_public_id: str,
    testcase_name: str,
    testcase_data: dict[str, Any],
    source_brd_files: list[dict[str, Any]],
    project_id: int | None,
    module_id: int | None,
    actor_email: str | None,
    generation_mode: str | None,
    model_used: str | None,
) -> list[dict[str, Any]]:
    """Persist source requirement links for a generated testcase."""
    ensure_requirement_traceability_schema(conn)
    requirements = normalize_requirement_sources(testcase_data, source_brd_files)
    cursor = conn.cursor()
    source_brd_ids = sorted({
        req["brd_id"]
        for req in requirements
        if req.get("brd_id") is not None
    })
    source_refs = [req["requirement_ref"] for req in requirements]
    cursor.execute(
        """
        UPDATE [dbo].[TestCases]
        SET source_brd_ids = ?,
            source_requirement_refs = ?,
            source_generation_mode = ?,
            source_model = ?
        WHERE id = ?
        """,
        (
            json.dumps(source_brd_ids),
            json.dumps(source_refs),
            generation_mode,
            model_used,
            testcase_db_id,
        ),
    )
    cursor.execute("DELETE FROM RequirementTraceability WHERE testcase_db_id = ?", (testcase_db_id,))
    for requirement in requirements:
        cursor.execute(
            """
            INSERT INTO RequirementTraceability (
                brd_id, requirement_ref, requirement_title, requirement_text,
                project_id, module_id, testcase_db_id, testcase_id, testcase_name,
                source_type, source_confidence, created_by, generation_mode, model_used
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                requirement.get("brd_id"),
                requirement["requirement_ref"],
                requirement.get("requirement_title"),
                requirement.get("requirement_text"),
                project_id,
                module_id,
                testcase_db_id,
                testcase_public_id,
                testcase_name,
                "brd_generation",
                requirement.get("source_confidence"),
                actor_email,
                generation_mode,
                model_used,
            ),
        )
    return requirements


# ---------------------------------------------------------------------------
# 1. Requirement ↔ Test ↔ Run  traceability
# ---------------------------------------------------------------------------

def build_traceability_matrix(
    *,
    actor_email: str | None = None,
    is_admin: bool = True,
    project_id: int | None = None,
) -> dict[str, Any]:
    """
    Returns a traceability matrix:
      persisted source requirement -> generated/imported test case -> execution runs.
    """
    ensure_requirement_traceability_schema()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # -- BRD files --
        brd_query = """
            SELECT id, original_name, file_type, upload_mode, uploaded_by, uploaded_at
            FROM BRD
            WHERE status = 'Active'
        """
        brd_params: list[Any] = []
        if not is_admin and actor_email:
            brd_query += " AND uploaded_by = ?"
            brd_params.append(actor_email)
        cursor.execute(brd_query, brd_params)
        brd_rows = cursor.fetchall()

        brd_lookup: dict[int, dict[str, Any]] = {}
        for row in brd_rows:
            brd_lookup[row[0]] = {
                "id": row[0],
                "original_name": row[1],
                "file_type": row[2],
                "upload_mode": row[3],
                "uploaded_by": row[4],
                "uploaded_at": format_timestamp(row[5]),
            }

        # -- Test cases --
        tc_query = """
            SELECT
                tc.id,
                tc.name,
                tc.testcase_id,
                tc.project_id,
                tc.module_id,
                COALESCE(p1.name, p2.name, 'Unknown') AS project_name,
                COALESCE(m.module_name, 'Unknown') AS module_name,
                tc.suite_type,
                tc.created_date,
                tc.source_brd_ids,
                tc.source_requirement_refs,
                tc.source_generation_mode,
                tc.source_model
            FROM TestCases tc
            LEFT JOIN Modules m ON m.id = tc.module_id
            LEFT JOIN Projects p1 ON p1.id = tc.project_id
            LEFT JOIN Projects p2 ON p2.id = m.project_id
            WHERE 1 = 1
        """
        tc_params: list[Any] = []
        if not is_admin and actor_email:
            tc_query += " AND tc.owner_email = ?"
            tc_params.append(actor_email)
        if project_id is not None:
            tc_query += " AND (tc.project_id = ? OR m.project_id = ?)"
            tc_params.extend([project_id, project_id])
        tc_query += " ORDER BY tc.created_date DESC"
        cursor.execute(tc_query, tc_params)
        tc_rows = cursor.fetchall()

        testcases: list[dict[str, Any]] = []
        for row in tc_rows:
            testcases.append({
                "id": row[0],
                "name": row[1],
                "testcase_id": row[2],
                "project_id": row[3],
                "module_id": row[4],
                "project_name": row[5],
                "module_name": row[6],
                "suite_type": row[7],
                "created_date": format_timestamp(row[8]),
                "source_brd_ids": _json_load(row[9]),
                "source_requirement_refs": _json_load(row[10]),
                "source_generation_mode": row[11],
                "source_model": row[12],
            })

        # -- Recent execution runs (last 500) --
        run_query = """
            SELECT TOP 500
                sr.id,
                sr.testcase_name,
                sr.testcase_id,
                sr.status,
                sr.total_steps,
                sr.passed_steps,
                sr.failed_steps,
                sr.execution_time,
                sr.created_date,
                sr.executor_type,
                sr.testsuitename,
                sr.external_execution_id,
                sr.error_message
            FROM selenium_results sr
        """
        run_params: list[Any] = []
        if not is_admin and actor_email:
            run_query += " WHERE sr.user_email = ?"
            run_params.append(actor_email)
        run_query += " ORDER BY sr.created_date DESC"
        cursor.execute(run_query, run_params)
        run_rows = cursor.fetchall()

        runs_by_tc_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
        runs_by_tc_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in run_rows:
            run = {
                "id": row[0],
                "testcase_name": row[1],
                "testcase_id": row[2],
                "status": row[3],
                "total_steps": _safe_int(row[4]),
                "passed_steps": _safe_int(row[5]),
                "failed_steps": _safe_int(row[6]),
                "execution_time": row[7],
                "created_date": format_timestamp(row[8]),
                "executor_type": row[9],
                "suite_name": row[10],
                "external_execution_id": row[11],
                "error_message": str(row[12] or "")[:300],
            }
            tc_name_key = str(row[1] or "").strip().lower()
            tc_id_key = str(row[2] or "").strip().lower()
            if tc_name_key:
                runs_by_tc_name[tc_name_key].append(run)
            if tc_id_key:
                runs_by_tc_id[tc_id_key].append(run)

        tc_by_db_id = {tc["id"]: tc for tc in testcases}
        tc_by_public_id = {
            str(tc.get("testcase_id") or "").strip().lower(): tc
            for tc in testcases
            if str(tc.get("testcase_id") or "").strip()
        }
        tc_by_name = {
            str(tc.get("name") or "").strip().lower(): tc
            for tc in testcases
            if str(tc.get("name") or "").strip()
        }

        def _runs_for_testcase(tc: dict[str, Any] | None) -> list[dict[str, Any]]:
            if not tc:
                return []
            public_key = str(tc.get("testcase_id") or "").strip().lower()
            name_key = str(tc.get("name") or "").strip().lower()
            if public_key and public_key in runs_by_tc_id:
                return runs_by_tc_id[public_key]
            if name_key and name_key in runs_by_tc_name:
                return runs_by_tc_name[name_key]
            return []

        def _matrix_row(
            *,
            requirement: dict[str, Any] | None,
            testcase: dict[str, Any] | None,
            traceability_status: str,
            link_id: int | None = None,
        ) -> dict[str, Any]:
            tc_runs = _runs_for_testcase(testcase)
            last_run = tc_runs[0] if tc_runs else None
            last_status = (last_run or {}).get("status", "never_run")
            pass_count = sum(1 for r in tc_runs if str(r["status"]).upper() == "PASS")
            fail_count = sum(1 for r in tc_runs if str(r["status"]).upper() == "FAIL")
            return {
                "id": link_id,
                "requirement": requirement,
                "testcase": testcase,
                "traceability_status": traceability_status,
                "total_runs": len(tc_runs),
                "pass_count": pass_count,
                "fail_count": fail_count,
                "last_status": last_status,
                "last_run": last_run,
                "recent_runs": tc_runs[:5],
                "stability_score": _stability_score(tc_runs),
            }

        link_query = """
            SELECT
                rt.id,
                rt.brd_id,
                b.original_name,
                rt.requirement_ref,
                rt.requirement_title,
                rt.requirement_text,
                rt.project_id,
                rt.module_id,
                rt.testcase_db_id,
                rt.testcase_id,
                rt.testcase_name,
                rt.source_type,
                rt.source_confidence,
                rt.created_by,
                rt.created_at,
                rt.generation_mode,
                rt.model_used
            FROM RequirementTraceability rt
            LEFT JOIN BRD b ON b.id = rt.brd_id
            LEFT JOIN TestCases tc ON tc.id = rt.testcase_db_id
            LEFT JOIN Modules m ON m.id = COALESCE(rt.module_id, tc.module_id)
            WHERE 1 = 1
        """
        link_params: list[Any] = []
        if not is_admin and actor_email:
            link_query += " AND (rt.created_by = ? OR tc.owner_email = ? OR b.uploaded_by = ?)"
            link_params.extend([actor_email, actor_email, actor_email])
        if project_id is not None:
            link_query += " AND (rt.project_id = ? OR tc.project_id = ? OR m.project_id = ?)"
            link_params.extend([project_id, project_id, project_id])
        link_query += " ORDER BY rt.created_at DESC, rt.id DESC"
        cursor.execute(link_query, link_params)
        link_rows = cursor.fetchall()

        matrix: list[dict[str, Any]] = []
        requirements_by_key: dict[tuple[int | None, str], dict[str, Any]] = {}
        linked_testcase_ids: set[int] = set()
        covered_requirement_keys: set[tuple[int | None, str]] = set()

        for row in link_rows:
            requirement = {
                "brd_id": row[1],
                "brd_name": row[2],
                "requirement_ref": row[3],
                "requirement_title": row[4] or row[3],
                "requirement_text": row[5],
                "project_id": row[6],
                "module_id": row[7],
                "source_type": row[11],
                "source_confidence": _safe_float(row[12], 0.0),
                "created_by": row[13],
                "created_at": format_timestamp(row[14]),
                "generation_mode": row[15],
                "model_used": row[16],
            }
            testcase = (
                tc_by_db_id.get(row[8])
                or tc_by_public_id.get(str(row[9] or "").strip().lower())
                or tc_by_name.get(str(row[10] or "").strip().lower())
            )
            if testcase:
                linked_testcase_ids.add(testcase["id"])
            req_key = (requirement["brd_id"], str(requirement["requirement_ref"] or "").lower())
            req_bucket = requirements_by_key.setdefault(
                req_key,
                {**requirement, "testcase_count": 0, "run_count": 0, "latest_status": "never_run"},
            )
            req_bucket["testcase_count"] += 1 if testcase else 0
            row_payload = _matrix_row(
                requirement=requirement,
                testcase=testcase,
                traceability_status="linked" if testcase else "missing_testcase",
                link_id=row[0],
            )
            req_bucket["run_count"] += row_payload["total_runs"]
            if row_payload["total_runs"]:
                covered_requirement_keys.add(req_key)
                req_bucket["latest_status"] = row_payload["last_status"]
            matrix.append(row_payload)

        # Surface unlinked tests so audit gaps are visible instead of hidden.
        for tc in testcases:
            if tc["id"] in linked_testcase_ids:
                continue
            matrix.append(_matrix_row(
                requirement=None,
                testcase=tc,
                traceability_status="unlinked_testcase",
            ))

        # -- Summaries --
        total_tc = len(testcases)
        covered_tc = sum(1 for tc in testcases if _runs_for_testcase(tc))
        never_run = total_tc - covered_tc
        brds_with_links = {
            req[0]
            for req in requirements_by_key
            if req[0] is not None
        }
        brds_without_links = [
            brd for brd_id, brd in brd_lookup.items()
            if brd_id not in brds_with_links
        ]

        return {
            "matrix": matrix,
            "summary": {
                "total_requirements": len(requirements_by_key) if requirements_by_key else len(brd_lookup),
                "total_brd_files": len(brd_lookup),
                "traceability_links": len(link_rows),
                "linked_testcases": len(linked_testcase_ids),
                "unlinked_testcases": max(total_tc - len(linked_testcase_ids), 0),
                "covered_requirements": len(covered_requirement_keys),
                "requirements_without_tests": len(brds_without_links),
                "total_testcases": total_tc,
                "covered_testcases": covered_tc,
                "never_run_testcases": never_run,
                "total_runs": len(run_rows),
                "coverage_percentage": round((covered_tc / total_tc * 100) if total_tc else 0, 1),
                "traceability_percentage": round((len(linked_testcase_ids) / total_tc * 100) if total_tc else 0, 1),
            },
            "requirements": list(requirements_by_key.values()) or list(brd_lookup.values()),
            "unlinked_requirements": brds_without_links,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 2. Flaky test detection
# ---------------------------------------------------------------------------

def detect_flaky_tests(
    *,
    window_size: int = 20,
    flaky_threshold: float = 0.25,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> dict[str, Any]:
    """
    A test is *flaky* when its recent pass/fail pattern oscillates.
    We compute a *toggle rate*: how often consecutive runs change status.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT
                testcase_name,
                status,
                created_date
            FROM selenium_results
        """
        params: list[Any] = []
        if not is_admin and actor_email:
            query += " WHERE user_email = ?"
            params.append(actor_email)
        query += " ORDER BY testcase_name, created_date DESC"
        cursor.execute(query, params)

        grouped: dict[str, list[str]] = defaultdict(list)
        for row in cursor.fetchall():
            tc_name = str(row[0] or "").strip()
            status = str(row[1] or "").upper()
            if tc_name and status in ("PASS", "FAIL"):
                grouped[tc_name].append(status)

        flaky_tests: list[dict[str, Any]] = []
        stable_tests: list[dict[str, Any]] = []

        for tc_name, statuses in grouped.items():
            recent = statuses[:window_size]
            if len(recent) < 3:
                continue

            toggles = sum(1 for a, b in zip(recent, recent[1:]) if a != b)
            toggle_rate = toggles / (len(recent) - 1)
            pass_rate = recent.count("PASS") / len(recent)
            is_flaky = toggle_rate >= flaky_threshold

            record = {
                "testcase_name": tc_name,
                "toggle_rate": round(toggle_rate, 3),
                "pass_rate": round(pass_rate, 3),
                "recent_window": len(recent),
                "total_toggles": toggles,
                "is_flaky": is_flaky,
                "recent_statuses": recent[:10],
            }
            (flaky_tests if is_flaky else stable_tests).append(record)

        flaky_tests.sort(key=lambda r: r["toggle_rate"], reverse=True)

        return {
            "flaky_tests": flaky_tests,
            "stable_tests_count": len(stable_tests),
            "flaky_count": len(flaky_tests),
            "total_analyzed": len(flaky_tests) + len(stable_tests),
            "threshold_used": flaky_threshold,
            "window_size": window_size,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Failure clustering
# ---------------------------------------------------------------------------

_GENERIC_TOKENS = re.compile(
    r"(at line \d+|0x[0-9a-fA-F]+|\d{10,}|[a-f0-9\-]{36}|"
    r"session [a-f0-9]+|element [\w\-]+|timeout \d+)"
)


def _error_signature(error_message: str) -> str:
    """Normalize an error message into a cluster key."""
    if not error_message:
        return "unknown_error"
    normalized = _GENERIC_TOKENS.sub("*", error_message.strip()[:500]).lower()
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


def cluster_failures(
    *,
    limit: int = 500,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> dict[str, Any]:
    """Group recent failures by normalized error signature."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = f"""
            SELECT TOP ({max(limit, 1)})
                testcase_name,
                error_message,
                executor_type,
                created_date,
                testsuitename
            FROM selenium_results
            WHERE status = 'FAIL'
        """
        params: list[Any] = []
        if not is_admin and actor_email:
            query += " AND user_email = ?"
            params.append(actor_email)
        query += " ORDER BY created_date DESC"
        cursor.execute(query, params)

        clusters: dict[str, dict[str, Any]] = {}
        for row in cursor.fetchall():
            tc_name = str(row[0] or "")
            error_msg = str(row[1] or "")
            executor = str(row[2] or "")
            created = row[3]
            suite = str(row[4] or "")

            sig = _error_signature(error_msg)
            if sig not in clusters:
                clusters[sig] = {
                    "signature": sig,
                    "representative_error": error_msg[:400],
                    "count": 0,
                    "testcases": set(),
                    "executors": set(),
                    "suites": set(),
                    "first_seen": created,
                    "last_seen": created,
                }
            c = clusters[sig]
            c["count"] += 1
            c["testcases"].add(tc_name)
            c["executors"].add(executor)
            c["suites"].add(suite)
            if created and (c["first_seen"] is None or created < c["first_seen"]):
                c["first_seen"] = created
            if created and (c["last_seen"] is None or created > c["last_seen"]):
                c["last_seen"] = created

        result_clusters = sorted(clusters.values(), key=lambda c: c["count"], reverse=True)
        for c in result_clusters:
            c["testcases"] = sorted(c["testcases"])
            c["executors"] = sorted(c["executors"])
            c["suites"] = sorted(c["suites"])
            c["first_seen"] = format_timestamp(c["first_seen"])
            c["last_seen"] = format_timestamp(c["last_seen"])
            c["affected_testcase_count"] = len(c["testcases"])

        return {
            "clusters": result_clusters[:50],
            "total_failures_analyzed": sum(c["count"] for c in result_clusters),
            "unique_clusters": len(result_clusters),
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. Coverage dashboard & stability scoring
# ---------------------------------------------------------------------------

def _stability_score(runs: list[dict[str, Any]], window: int = 15) -> float:
    """
    0.0 = constantly failing, 1.0 = always passing.
    Formula: weighted recent-pass-rate penalized by toggle rate.
    """
    recent = runs[:window]
    if not recent:
        return 0.0

    statuses = [str(r.get("status", "")).upper() for r in recent]
    valid = [s for s in statuses if s in ("PASS", "FAIL")]
    if not valid:
        return 0.0

    pass_rate = valid.count("PASS") / len(valid)
    toggles = sum(1 for a, b in zip(valid, valid[1:]) if a != b)
    toggle_penalty = toggles / max(len(valid) - 1, 1)
    score = pass_rate * (1.0 - 0.4 * toggle_penalty)
    return round(max(0.0, min(1.0, score)), 3)


def get_coverage_dashboard(
    *,
    actor_email: str | None = None,
    is_admin: bool = True,
    project_id: int | None = None,
) -> dict[str, Any]:
    """
    Aggregate coverage metrics used by the frontend Coverage Dashboard widget.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # Total test cases
        tc_query = "SELECT COUNT(*) FROM TestCases WHERE 1=1"
        tc_params: list[Any] = []
        if not is_admin and actor_email:
            tc_query += " AND owner_email = ?"
            tc_params.append(actor_email)
        if project_id is not None:
            tc_query += " AND project_id = ?"
            tc_params.append(project_id)
        cursor.execute(tc_query, tc_params)
        total_tc = _safe_int(cursor.fetchone()[0])

        # Test cases with at least one run
        executed_query = """
            SELECT COUNT(DISTINCT testcase_name)
            FROM selenium_results
            WHERE testcase_name IS NOT NULL AND LTRIM(RTRIM(testcase_name)) <> ''
        """
        ex_params: list[Any] = []
        if not is_admin and actor_email:
            executed_query += " AND user_email = ?"
            ex_params.append(actor_email)
        cursor.execute(executed_query, ex_params)
        executed_tc = _safe_int(cursor.fetchone()[0])

        # Executions over time (last 30 days, per-day)
        trend_query = """
            SELECT
                CAST(created_date AS DATE) AS run_date,
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'PASS' THEN 1 ELSE 0 END) AS passed,
                SUM(CASE WHEN status = 'FAIL' THEN 1 ELSE 0 END) AS failed
            FROM selenium_results
            WHERE created_date >= DATEADD(DAY, -30, GETUTCDATE())
        """
        trend_params: list[Any] = []
        if not is_admin and actor_email:
            trend_query += " AND user_email = ?"
            trend_params.append(actor_email)
        trend_query += " GROUP BY CAST(created_date AS DATE) ORDER BY run_date"
        cursor.execute(trend_query, trend_params)
        daily_trend = [
            {
                "date": str(row[0]),
                "total": _safe_int(row[1]),
                "passed": _safe_int(row[2]),
                "failed": _safe_int(row[3]),
                "pass_rate": round(_safe_int(row[2]) / max(_safe_int(row[1]), 1) * 100, 1),
            }
            for row in cursor.fetchall()
        ]

        # Suite breakdown
        suite_query = """
            SELECT
                COALESCE(NULLIF(LTRIM(RTRIM(testsuitename)), ''), 'general') AS suite,
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'PASS' THEN 1 ELSE 0 END) AS passed,
                SUM(CASE WHEN status = 'FAIL' THEN 1 ELSE 0 END) AS failed
            FROM selenium_results
            WHERE 1=1
        """
        suite_params: list[Any] = []
        if not is_admin and actor_email:
            suite_query += " AND user_email = ?"
            suite_params.append(actor_email)
        suite_query += " GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(testsuitename)), ''), 'general')"
        cursor.execute(suite_query, suite_params)
        suite_breakdown = [
            {
                "suite": row[0],
                "total": _safe_int(row[1]),
                "passed": _safe_int(row[2]),
                "failed": _safe_int(row[3]),
                "pass_rate": round(_safe_int(row[2]) / max(_safe_int(row[1]), 1) * 100, 1),
            }
            for row in cursor.fetchall()
        ]

        # Executor breakdown
        executor_query = """
            SELECT
                COALESCE(NULLIF(LTRIM(RTRIM(executor_type)), ''), 'selenium') AS executor,
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'PASS' THEN 1 ELSE 0 END) AS passed
            FROM selenium_results
            WHERE 1=1
        """
        ex_br_params: list[Any] = []
        if not is_admin and actor_email:
            executor_query += " AND user_email = ?"
            ex_br_params.append(actor_email)
        executor_query += " GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(executor_type)), ''), 'selenium')"
        cursor.execute(executor_query, ex_br_params)
        executor_breakdown = [
            {
                "executor": row[0],
                "total": _safe_int(row[1]),
                "passed": _safe_int(row[2]),
                "pass_rate": round(_safe_int(row[2]) / max(_safe_int(row[1]), 1) * 100, 1),
            }
            for row in cursor.fetchall()
        ]

        # Overall stability score (mean of per-TC stability)
        per_tc_stability = _compute_per_tc_stability(cursor, actor_email, is_admin)
        overall_stability = (
            round(sum(s["stability_score"] for s in per_tc_stability) / len(per_tc_stability), 3)
            if per_tc_stability
            else 0.0
        )

        return {
            "total_testcases": total_tc,
            "executed_testcases": executed_tc,
            "never_executed": max(total_tc - executed_tc, 0),
            "coverage_percentage": round(executed_tc / max(total_tc, 1) * 100, 1),
            "overall_stability_score": overall_stability,
            "daily_trend": daily_trend,
            "suite_breakdown": suite_breakdown,
            "executor_breakdown": executor_breakdown,
            "top_unstable": sorted(per_tc_stability, key=lambda s: s["stability_score"])[:10],
            "top_stable": sorted(per_tc_stability, key=lambda s: s["stability_score"], reverse=True)[:10],
        }
    finally:
        conn.close()


def _compute_per_tc_stability(
    cursor,
    actor_email: str | None,
    is_admin: bool,
    window: int = 15,
) -> list[dict[str, Any]]:
    query = """
        SELECT testcase_name, status
        FROM selenium_results
        WHERE status IN ('PASS', 'FAIL')
    """
    params: list[Any] = []
    if not is_admin and actor_email:
        query += " AND user_email = ?"
        params.append(actor_email)
    query += " ORDER BY testcase_name, created_date DESC"
    cursor.execute(query, params)

    grouped: dict[str, list[str]] = defaultdict(list)
    for row in cursor.fetchall():
        tc = str(row[0] or "").strip()
        status = str(row[1] or "").upper()
        if tc and status in ("PASS", "FAIL"):
            grouped[tc].append(status)

    results: list[dict[str, Any]] = []
    for tc_name, statuses in grouped.items():
        recent = statuses[:window]
        if len(recent) < 2:
            continue
        pass_rate = recent.count("PASS") / len(recent)
        toggles = sum(1 for a, b in zip(recent, recent[1:]) if a != b)
        toggle_rate = toggles / max(len(recent) - 1, 1)
        score = pass_rate * (1.0 - 0.4 * toggle_rate)
        results.append({
            "testcase_name": tc_name,
            "stability_score": round(max(0.0, min(1.0, score)), 3),
            "pass_rate": round(pass_rate, 3),
            "toggle_rate": round(toggle_rate, 3),
            "run_count": len(recent),
        })
    return results
