"""
Debugging Analysis Service for the unified execution debugger.

Sections
--------
1. fetch_execution_raw_data    -> Execution list + normalized raw logs
2. fetch_execution_step_detail -> Single step drill-down
3. detect_flaws                -> Structured diagnostics
4. generate_solutions          -> AI / heuristic fix suggestions
5. preview_solution_fix        -> Diff preview before apply
6. implement_solution          -> Apply fix with backups
7. revert_solution             -> Restore previous state
8. rerun_failed_step           -> Re-run only the failed step
9. run_full_analysis           -> All panels in one call
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import shutil
import uuid
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from common.db import fetch_teststeps_for_testcase, get_db_connection
from common.types import ExecutionRequest
from config import get_settings
from execution.orchestrator import ExecutionOrchestrator

from ai.debugging_analysis_helpers import (
    analyze_execution_flaws,
    classify_error,
    extract_json,
    generate_code_technique_solutions,
    parse_step_data,
)

logger = logging.getLogger(__name__)

def _ai_unavailable(*_args: Any, **_kwargs: Any) -> Any:
    """Placeholder used when AI service imports are unavailable."""
    raise RuntimeError("AI service is unavailable (optional import failed)")


ai_heal_locator: Callable[..., Any] = _ai_unavailable
ai_triage_failure: Callable[..., Any] = _ai_unavailable
create_chat_completion: Callable[..., Any] = _ai_unavailable
get_available_ai_providers: Callable[..., Any] = _ai_unavailable
identify_provider_for_model: Callable[..., Any] = _ai_unavailable

try:
    from ai.ai_authoring_service import (
        ai_heal_locator,
        ai_triage_failure,
        create_chat_completion,
    )
    from ai.service import get_available_ai_providers, identify_provider_for_model

    _AI_AVAILABLE = True
except ImportError:
    ai_heal_locator = None  # type: ignore[assignment]
    ai_triage_failure = None  # type: ignore[assignment]
    create_chat_completion = None  # type: ignore[assignment]
    get_available_ai_providers = None  # type: ignore[assignment]
    identify_provider_for_model = None  # type: ignore[assignment]
    _AI_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parents[2]
DEBUG_BACKUP_ROOT = REPO_ROOT / ".debug_fix_backups"
SCAN_ROOTS = [
    REPO_ROOT / "src",
    REPO_ROOT / "new_backend",
    REPO_ROOT / "chrome-extension",
]
TEXT_FILE_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".json",
    ".md",
    ".yml",
    ".yaml",
    ".txt",
    ".feature",
}
IGNORED_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".debug_fix_backups",
}
MAX_FILE_PATCHES = 8

_PREVIEW_CACHE: dict[str, dict[str, Any]] = {}
DEBUG_AI_TIMEOUT_CAP_SECONDS = 12.0


def _debug_ai_timeout_seconds() -> float:
    try:
        configured_timeout = float(get_settings().ai.timeout_seconds)
    except Exception:
        configured_timeout = DEBUG_AI_TIMEOUT_CAP_SECONDS
    return max(5.0, min(configured_timeout, DEBUG_AI_TIMEOUT_CAP_SECONDS))


def _is_ai_timeout_error(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        name = type(current).__name__.lower()
        module = type(current).__module__.lower()
        message = str(current).lower()
        if "timeout" in name or "timeout" in module or "timed out" in message:
            return True
        current = current.__cause__ or current.__context__
    return False


def _log_ai_debug_failure(message: str, exc: BaseException, *args: Any) -> None:
    if _is_ai_timeout_error(exc):
        rendered_message = message % args if args else message
        logger.warning(
            "%s timed out after %.1fs; continuing with available fallback solutions.",
            rendered_message,
            _debug_ai_timeout_seconds(),
        )
        return
    logger.warning(message, *args, exc_info=True)


def _coerce_step_no(value: Any) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _serialize_datetime(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def _repo_relative(path: Path | str) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT.resolve())).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def _severity_for_ui(raw: str | None) -> str:
    normalized = str(raw or "").strip().lower()
    if normalized in {"critical", "high", "error"}:
        return "critical"
    if normalized in {"medium", "warning", "warn"}:
        return "warning"
    return "info"


def _confidence_label(confidence: float | int | None) -> str:
    value = float(confidence or 0)
    if value >= 0.85:
        return "high"
    if value >= 0.65:
        return "medium"
    return "low"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _make_unified_diff(label: str, before: str, after: str) -> str:
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"a/{label}",
        tofile=f"b/{label}",
        lineterm="",
    )
    return "\n".join(diff)


def _truncate(value: str | None, limit: int = 320) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1]}..."


def _stack_snippet(value: str | None, limit: int = 6) -> str:
    lines = [line for line in str(value or "").splitlines() if line.strip()]
    return "\n".join(lines[:limit])


def _extract_location_from_text(value: str | None) -> tuple[str | None, int | None]:
    text = str(value or "")
    # Python traceback: File "/path/file.py", line 42
    import re

    patterns = [
        r'File "([^"]+)", line (\d+)',
        r"\(([^()]+?\.(?:py|ts|tsx|js|jsx|json|yml|yaml|feature)):(\d+)(?::\d+)?\)",
        r"\bat\s+[^()]*?([^()]+?\.(?:py|ts|tsx|js|jsx|json|yml|yaml|feature)):(\d+)(?::\d+)?",
        r"([A-Za-z0-9_./\\-]+\.(?:py|ts|tsx|js|jsx|json|yml|yaml|feature)):(\d+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                return match.group(1), int(match.group(2))
            except Exception:
                return match.group(1), None
    return None, None


def _log_severity_from_step(step: dict[str, Any]) -> str:
    status = str(step.get("status") or "").upper()
    if status in {"FAIL", "FAILED", "ERROR", "TIMEOUT"}:
        return "error"
    if status in {"WARN", "WARNING"}:
        return "warn"
    if status in {"DEBUG"}:
        return "debug"
    return "info"


def _build_log_entry(
    *,
    result_id: str,
    execution_id: str,
    line_no: int,
    message: str,
    severity: str,
    stream: str,
    source: str,
    timestamp: str | None,
    step_no: int | None = None,
    group_id: str | None = None,
    group_title: str | None = None,
    stack_trace: str | None = None,
    raw_message: str | None = None,
) -> dict[str, Any]:
    file_path, line_number = _extract_location_from_text(stack_trace or message)
    return {
        "id": f"{result_id or execution_id or 'exec'}-line-{line_no}",
        "result_id": result_id,
        "execution_id": execution_id,
        "line_no": line_no,
        "message": message,
        "raw_message": raw_message or message,
        "severity": severity,
        "stream": stream,
        "source": source,
        "timestamp": timestamp or _now_iso(),
        "step_no": step_no,
        "group_id": group_id,
        "group_title": group_title,
        "stack_trace": stack_trace or "",
        "file_path": file_path,
        "line_number": line_number,
    }


def _build_execution_raw_logs(execution: dict[str, Any]) -> list[dict[str, Any]]:
    result_id = str(execution.get("result_id") or execution.get("id") or "")
    execution_id = str(execution.get("execution_id") or result_id or "")
    timestamp = str(execution.get("start_time") or execution.get("created_date") or _now_iso())
    logs: list[dict[str, Any]] = []
    line_no = 1

    def add(
        message: str,
        *,
        severity: str = "info",
        stream: str = "stdout",
        source: str = "runtime",
        step_no: int | None = None,
        group_id: str | None = None,
        group_title: str | None = None,
        stack_trace: str | None = None,
        raw_message: str | None = None,
        entry_timestamp: str | None = None,
    ) -> None:
        nonlocal line_no
        logs.append(
            _build_log_entry(
                result_id=result_id,
                execution_id=execution_id,
                line_no=line_no,
                message=message,
                severity=severity,
                stream=stream,
                source=source,
                timestamp=entry_timestamp or timestamp,
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
                stack_trace=stack_trace,
                raw_message=raw_message,
            )
        )
        line_no += 1

    add(
        f"Execution started for {execution.get('testcase_name') or execution.get('testcase_resolved_name') or 'Unknown testcase'}",
        severity="info",
        source="execution",
        stream="stdout",
    )
    add(
        f"Executor={execution.get('executor_type') or 'selenium'} Browser={execution.get('browser') or 'N/A'} Environment={execution.get('environment') or 'N/A'}",
        severity="debug",
        source="execution",
        stream="stdout",
    )

    for step in execution.get("step_results", []):
        step_no = _coerce_step_no(step.get("step_no") or step.get("step_number"))
        group_id = f"step-{step_no or line_no}"
        group_title = f"Step {step_no or '?'} - {step.get('test_step_description') or step.get('description') or 'Unnamed step'}"
        action = step.get("action_type") or step.get("action") or "action"
        element = step.get("element_name") or "element"
        add(
            f"Start {group_title}",
            severity="info",
            stream="stdout",
            source="step",
            step_no=step_no,
            group_id=group_id,
            group_title=group_title,
        )
        if step.get("xpath"):
            add(
                f"Locator: {step.get('xpath')}",
                severity="debug",
                stream="console",
                source="locator",
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
            )
        if step.get("values") not in (None, ""):
            add(
                f"Input values: {_truncate(str(step.get('values')), 180)}",
                severity="debug",
                stream="console",
                source="test-data",
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
            )
        add(
            f"Action {str(action).upper()} on {element}",
            severity="debug",
            stream="stdout",
            source="step",
            step_no=step_no,
            group_id=group_id,
            group_title=group_title,
        )

        status = str(step.get("status") or "").upper()
        error_message = str(step.get("error_message") or "").strip()
        stack_trace = str(step.get("error") or "").strip() or error_message
        if status in {"FAIL", "FAILED", "ERROR", "TIMEOUT"}:
            add(
                error_message or f"{group_title} failed",
                severity="error",
                stream="stderr",
                source="exception",
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
                stack_trace=stack_trace,
            )
        else:
            add(
                f"{group_title} completed with status {status or 'PASS'}",
                severity=_log_severity_from_step(step),
                stream="stdout",
                source="step",
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
            )

        if step.get("after_screenshot"):
            add(
                f"Screenshot captured: {step.get('after_screenshot')}",
                severity="debug",
                stream="console",
                source="artifact",
                step_no=step_no,
                group_id=group_id,
                group_title=group_title,
            )

    if execution.get("error_message"):
        add(
            str(execution.get("error_message")),
            severity="error" if str(execution.get("status") or "").upper() in {"FAIL", "FAILED", "ERROR"} else "warn",
            stream="stderr",
            source="execution",
            stack_trace=str(execution.get("error_message")),
        )

    add(
        f"Execution finished with status {execution.get('status') or 'UNKNOWN'}",
        severity="info",
        source="execution",
        stream="stdout",
        entry_timestamp=str(execution.get("end_time") or execution.get("start_time") or _now_iso()),
    )
    return logs


def _resolve_testcase_context(
    cursor: Any,
    *,
    testcase_identifier: str | None = None,
    testcase_public_id: str | None = None,
    testcase_name: str | None = None,
    result_id: str | None = None,
    step_no: int | None = None,
) -> dict[str, Any]:
    """Resolve a TestCases row from DB id, public testcase_id, name, or execution result."""
    candidates: list[tuple[str, list[Any]]] = []
    seen: set[tuple[str, tuple[Any, ...]]] = set()

    def add_candidate(sql: str, *params: Any) -> None:
        key = (sql, tuple(params))
        if key not in seen:
            seen.add(key)
            candidates.append((sql, list(params)))

    def first_row(sql: str, params: list[Any]) -> dict[str, Any] | None:
        cursor.execute(sql, params)
        row = cursor.fetchone()
        if not row:
            return None
        return {
            "db_id": int(row[0]),
            "public_id": str(row[1] or "").strip(),
            "name": str(row[2] or "").strip(),
        }

    testcase_identifier = str(testcase_identifier or "").strip() or None
    testcase_public_id = str(testcase_public_id or "").strip() or None
    testcase_name = str(testcase_name or "").strip() or None
    result_id = str(result_id or "").strip() or None
    step_no = _coerce_step_no(step_no)

    if testcase_identifier:
        if testcase_identifier.isdigit():
            add_candidate(
                "SELECT TOP 1 id, testcase_id, name FROM TestCases WHERE id = ?",
                int(testcase_identifier),
            )
        add_candidate(
            "SELECT TOP 1 id, testcase_id, name FROM TestCases WHERE testcase_id = ?",
            testcase_identifier,
        )

    if testcase_public_id and testcase_public_id != testcase_identifier:
        add_candidate(
            "SELECT TOP 1 id, testcase_id, name FROM TestCases WHERE testcase_id = ?",
            testcase_public_id,
        )

    if testcase_name:
        add_candidate(
            "SELECT TOP 1 id, testcase_id, name FROM TestCases WHERE name = ?",
            testcase_name,
        )

    for sql, params in candidates:
        resolved = first_row(sql, params)
        if resolved:
            return resolved

    if result_id:
        cursor.execute(
            """
            SELECT TOP 1 testcase_id, testcase_name, step_details
            FROM selenium_results
            WHERE CAST(id AS NVARCHAR(100)) = ? OR result_id = ?
            ORDER BY id DESC
            """,
            [result_id, result_id],
        )
        row = cursor.fetchone()
        if row:
            execution_public_id = str(row[0] or "").strip() or None
            execution_testcase_name = str(row[1] or "").strip() or None
            execution_steps = parse_step_data(row[2])
            step_public_id = None
            if step_no is not None:
                for step in execution_steps:
                    current_step_no = _coerce_step_no(step.get("step_no") or step.get("step_number"))
                    if current_step_no == step_no:
                        step_public_id = str(step.get("tc_id") or "").strip() or None
                        break

            nested = _resolve_testcase_context(
                cursor,
                testcase_identifier=step_public_id or execution_public_id,
                testcase_public_id=execution_public_id,
                testcase_name=execution_testcase_name,
            )
            if nested.get("db_id"):
                return nested

    return {"db_id": None, "public_id": testcase_public_id or testcase_identifier or "", "name": testcase_name or ""}


def _enrich_execution_record(cursor: Any, row: dict[str, Any]) -> dict[str, Any]:
    step_results = parse_step_data(row.get("step_results"))
    public_id = str(row.get("testcase_public_id") or "").strip() or None
    testcase_name = str(row.get("testcase_name") or "").strip() or None
    first_step_public_id = None
    for step in step_results:
        first_step_public_id = str(step.get("tc_id") or "").strip() or None
        if first_step_public_id:
            break

    resolved = _resolve_testcase_context(
        cursor,
        testcase_public_id=public_id or first_step_public_id,
        testcase_name=testcase_name,
    )

    row["step_results"] = step_results
    row["testcase_public_id"] = resolved.get("public_id") or public_id or first_step_public_id or ""
    row["testcase_db_id"] = resolved.get("db_id")
    row["testcase_resolved_name"] = resolved.get("name") or testcase_name or ""
    row["execution_id"] = str(row.get("execution_id") or "").strip()
    for key in ("start_time", "end_time"):
        row[key] = _serialize_datetime(row.get(key))
    row["raw_logs"] = _build_execution_raw_logs(row)
    row["raw_log_summary"] = {
        "total_lines": len(row["raw_logs"]),
        "error_count": sum(1 for log in row["raw_logs"] if log["severity"] == "error"),
        "warning_count": sum(1 for log in row["raw_logs"] if log["severity"] == "warn"),
    }
    return row


def fetch_execution_raw_data(
    *,
    result_id: str | None = None,
    execution_id: str | None = None,
    testcase_name: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Retrieve execution rows with normalized raw logs and testcase metadata."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        conditions: list[str] = []
        params: list[Any] = []

        if result_id:
            conditions.append("(CAST(sr.id AS NVARCHAR(100)) = ? OR sr.result_id = ?)")
            params.extend([result_id, result_id])
        if execution_id:
            conditions.append("(sr.external_execution_id = ? OR sr.testrun_id = ? OR sr.result_id = ?)")
            params.extend([execution_id, execution_id, execution_id])
        if testcase_name:
            conditions.append("sr.testcase_name = ?")
            params.append(testcase_name)

        where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        cursor.execute(
            f"""
            SELECT TOP {int(limit)}
                sr.id,
                sr.testcase_name,
                COALESCE(NULLIF(sr.external_execution_id, ''), NULLIF(sr.testrun_id, ''), NULLIF(sr.result_id, '')) AS execution_id,
                sr.result_id,
                sr.status,
                sr.executor_type,
                sr.start_time,
                sr.end_time,
                sr.execution_time,
                sr.total_steps,
                sr.passed_steps,
                sr.failed_steps,
                sr.error_message,
                sr.step_details AS step_results,
                sr.browser_info AS browser,
                sr.environment_profile AS environment,
                sr.testcase_id AS testcase_public_id
            FROM selenium_results sr
            {where_clause}
            ORDER BY sr.id DESC
            """,
            params,
        )
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, record)) for record in cursor.fetchall()]
        executions = [_enrich_execution_record(cursor, row) for row in rows]
        return {"executions": executions, "total": len(executions)}
    finally:
        conn.close()


def fetch_execution_step_detail(*, result_id: str, step_no: int) -> dict[str, Any]:
    """Return detailed data for one step inside an execution result."""
    raw = fetch_execution_raw_data(result_id=result_id, limit=1)
    execution = (raw.get("executions") or [None])[0]
    if not execution:
        return {"error": "Result not found"}

    target_step_no = _coerce_step_no(step_no)
    for step in execution.get("step_results", []):
        current_step_no = _coerce_step_no(step.get("step_no") or step.get("step_number"))
        if current_step_no == target_step_no:
            return {
                "step": step,
                "execution": {
                    "id": execution.get("id"),
                    "execution_id": execution.get("execution_id"),
                    "result_id": execution.get("result_id"),
                    "status": execution.get("status"),
                    "executor_type": execution.get("executor_type"),
                    "testcase_name": execution.get("testcase_name"),
                    "testcase_db_id": execution.get("testcase_db_id"),
                    "testcase_public_id": execution.get("testcase_public_id"),
                },
            }
    return {"error": f"Step {step_no} not found in result {result_id}"}


def _enrich_flaw_with_logs(execution: dict[str, Any], flaw: dict[str, Any]) -> dict[str, Any]:
    step_no = _coerce_step_no(flaw.get("step_no"))
    raw_logs = execution.get("raw_logs") or []
    matching_logs = [
        log
        for log in raw_logs
        if log.get("step_no") == step_no and log.get("severity") in {"error", "warn"}
    ]
    primary_log = matching_logs[0] if matching_logs else None
    stack_trace = (
        (primary_log or {}).get("stack_trace")
        or flaw.get("error_message")
        or ""
    )
    file_path = (primary_log or {}).get("file_path")
    line_number = (primary_log or {}).get("line_number")
    if not file_path and stack_trace:
        file_path, line_number = _extract_location_from_text(stack_trace)

    flaw["timestamp"] = (
        (primary_log or {}).get("timestamp")
        or execution.get("start_time")
        or _now_iso()
    )
    flaw["log_line_ids"] = [log["id"] for log in matching_logs] or []
    flaw["file_path"] = file_path
    flaw["line_number"] = line_number
    flaw["stack_trace"] = stack_trace
    flaw["stack_trace_snippet"] = _stack_snippet(stack_trace)
    flaw["display_severity"] = _severity_for_ui(flaw.get("severity"))
    flaw["step_description"] = flaw.get("test_step_description") or ""
    return flaw


def detect_flaws(
    *,
    result_id: str | None = None,
    execution_id: str | None = None,
    testcase_name: str | None = None,
) -> dict[str, Any]:
    """Scan execution results and return structured diagnostics."""
    raw = fetch_execution_raw_data(
        result_id=result_id,
        execution_id=execution_id,
        testcase_name=testcase_name,
        limit=50,
    )

    all_flaws: list[dict[str, Any]] = []
    summary: dict[str, int] = {}

    for execution in raw.get("executions", []):
        execution_result_id = str(execution.get("result_id") or execution.get("id") or "")
        steps = execution.get("step_results", [])
        flaws = analyze_execution_flaws(steps, execution_result_id)
        for flaw in flaws:
            step_number = _coerce_step_no(flaw.get("step_no"))
            matching_step = None
            for step in steps:
                current_step_no = _coerce_step_no(step.get("step_no") or step.get("step_number"))
                if current_step_no == step_number:
                    matching_step = step
                    break

            flaw["result_row_id"] = str(execution.get("id") or "")
            flaw["execution_id"] = execution.get("execution_id") or ""
            flaw["testcase_name"] = execution.get("testcase_name") or ""
            flaw["testcase_db_id"] = execution.get("testcase_db_id")
            flaw["testcase_public_id"] = execution.get("testcase_public_id") or ""
            flaw["executor_type"] = execution.get("executor_type") or ""
            flaw["test_step_description"] = (
                matching_step.get("test_step_description")
                if isinstance(matching_step, dict)
                else ""
            ) or ""
            flaw["tc_id"] = (
                matching_step.get("tc_id")
                if isinstance(matching_step, dict)
                else execution.get("testcase_public_id")
            ) or ""
            flaw = _enrich_flaw_with_logs(execution, flaw)
            category = flaw["category"]
            summary[category] = summary.get(category, 0) + 1
            all_flaws.append(flaw)

        warning_logs = [
            log for log in execution.get("raw_logs", [])
            if log.get("severity") == "warn"
        ]
        for log in warning_logs[:8]:
            if any(log["id"] in flaw.get("log_line_ids", []) for flaw in all_flaws):
                continue
            warning = {
                "flaw_id": f"{execution_result_id}_warn_{log['line_no']}",
                "result_id": execution_result_id,
                "result_row_id": str(execution.get("id") or ""),
                "execution_id": execution.get("execution_id") or "",
                "testcase_name": execution.get("testcase_name") or "",
                "testcase_db_id": execution.get("testcase_db_id"),
                "testcase_public_id": execution.get("testcase_public_id") or "",
                "executor_type": execution.get("executor_type") or "",
                "step_no": log.get("step_no") or 0,
                "status": "WARN",
                "category": "runtime_warning",
                "category_label": "Runtime Warning",
                "severity": "low",
                "display_severity": "info",
                "error_message": log.get("message") or "",
                "xpath": "",
                "element_name": "",
                "page_name": "",
                "screenshot_before": "",
                "screenshot_after": "",
                "timestamp": log.get("timestamp"),
                "log_line_ids": [log["id"]],
                "file_path": log.get("file_path"),
                "line_number": log.get("line_number"),
                "stack_trace": log.get("stack_trace") or "",
                "stack_trace_snippet": _stack_snippet(log.get("stack_trace")),
                "test_step_description": log.get("group_title") or "",
                "step_description": log.get("group_title") or "",
                "tc_id": execution.get("testcase_public_id") or "",
            }
            summary["runtime_warning"] = summary.get("runtime_warning", 0) + 1
            all_flaws.append(warning)

    return {
        "flaws": all_flaws,
        "diagnostics": all_flaws,
        "total_flaws": len(all_flaws),
        "category_summary": summary,
    }


def _estimate_side_effects(category: str | None, new_xpath: str | None) -> list[str]:
    normalized = str(category or "").strip().lower()
    effects: list[str] = []
    if normalized == "locator_broken" and new_xpath:
        effects.append("Updating a shared locator can affect other tests that reuse the same page object.")
        effects.append("If the healed locator is too broad, it may target the wrong element on similar screens.")
    elif normalized == "timing_flaky":
        effects.append("Adding waits or retries can increase overall execution time for the suite.")
    elif normalized == "assertion_failure":
        effects.append("Changing expected values can hide a genuine product regression if the assertion was correct.")
    else:
        effects.append("Apply the fix carefully and re-run the affected step before wider suite execution.")
    return effects


def _estimate_affected_targets(
    *,
    testcase_public_id: str | None,
    step_no: int | None,
    page_name: str | None,
    element_name: str | None,
) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    if testcase_public_id and step_no is not None:
        targets.append(
            {
                "path": f"db/TestCases/{testcase_public_id}/step_{step_no}.json",
                "kind": "database_step",
                "reason": "Primary test step definition",
            }
        )
    if page_name and element_name:
        targets.append(
            {
                "path": f"db/pages/{page_name}.{element_name}.json",
                "kind": "page_object",
                "reason": "Governed page object locator",
            }
        )
        targets.append(
            {
                "path": f"db/TestSteps/*/{page_name}.{element_name}",
                "kind": "linked_steps",
                "reason": "Linked test steps using the same object",
            }
        )
    return targets


def _provider_label(provider: str | None) -> str:
    normalized = str(provider or "").strip().lower()
    if normalized == "anthropic":
        return "Anthropic"
    if normalized == "consensus":
        return "AI Consensus"
    return "OpenAI"


def _humanize_recommendation_strength(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "most_recommended":
        return "Most Recommended"
    if normalized == "recommended":
        return "Recommended"
    if normalized == "review_needed":
        return "Needs Review"
    return "Recommended"


def _selected_model_for_provider(provider: str, selected_model: str | None) -> str | None:
    detected = identify_provider_for_model(selected_model) if _AI_AVAILABLE else None
    return selected_model if detected == provider else None


def _resolve_ai_runtimes(selected_model: str | None = None) -> dict[str, Any]:
    if not _AI_AVAILABLE:
        return {}
    runtimes = get_available_ai_providers(selected_model)
    preferred_provider = identify_provider_for_model(selected_model)
    ordered_names: list[str] = []
    if preferred_provider and preferred_provider in runtimes:
        ordered_names.append(preferred_provider)
    for provider_name in ("openai", "anthropic"):
        if provider_name in runtimes and provider_name not in ordered_names:
            ordered_names.append(provider_name)
    return {provider_name: runtimes[provider_name] for provider_name in ordered_names}


def _merge_unique_strings(*groups: list[str] | None) -> list[str]:
    merged: list[str] = []
    for group in groups:
        for value in group or []:
            text = str(value or "").strip()
            if text and text not in merged:
                merged.append(text)
    return merged


def _score_candidate(candidate: dict[str, Any]) -> float:
    score = float(candidate.get("confidence") or 0.0)
    if candidate.get("corrected_xpath") or candidate.get("healed_xpath"):
        score += 0.08
    if candidate.get("code_snippet"):
        score += 0.05
    if candidate.get("suggested_fix") or candidate.get("description"):
        score += 0.03
    return score


def _candidate_snapshot(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "provider": candidate.get("provider"),
        "provider_label": _provider_label(candidate.get("provider")),
        "model_used": candidate.get("model_used"),
        "root_cause": candidate.get("root_cause"),
        "suggested_fix": candidate.get("suggested_fix") or candidate.get("description"),
        "corrected_xpath": candidate.get("corrected_xpath") or candidate.get("healed_xpath"),
        "code_snippet": candidate.get("code_snippet"),
        "confidence": candidate.get("confidence"),
    }


def _clean_candidate_locator(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.lower() in {"n/a", "na", "none", "null", "not applicable", "if applicable"}:
        return None
    return text


def _generate_peer_review(
    *,
    reviewer_provider: str,
    reviewer_model: str,
    context: dict[str, Any],
    candidate_snapshots: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not _AI_AVAILABLE or len(candidate_snapshots) < 2:
        return None

    system_prompt = (
        "You are reviewing two AI-generated test-debugging fixes. Compare them fairly, "
        "choose the safer and more actionable fix, and return valid JSON only."
    )
    user_prompt = (
        f"Failure context:\n{json.dumps(context, indent=2, default=str)}\n\n"
        f"Candidate fixes:\n{json.dumps(candidate_snapshots, indent=2, default=str)}\n\n"
        "Return JSON with keys: recommended_provider, recommendation_strength, rationale, "
        "agreements (list of strings), concerns (list of strings).\n"
        "Rules:\n"
        "- recommended_provider must be openai, anthropic, or tie.\n"
        "- recommendation_strength must be most_recommended, recommended, or review_needed.\n"
        "- agreements and concerns must be arrays of short strings.\n"
    )

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=1800,
            selected_model=reviewer_model,
            provider=reviewer_provider,
            timeout_seconds=_debug_ai_timeout_seconds(),
            max_retries=0,
        )
        parsed = extract_json(raw if isinstance(raw, str) else str(raw))
        recommended_provider = str(parsed.get("recommended_provider") or "tie").strip().lower()
        if recommended_provider not in {"openai", "anthropic", "tie"}:
            recommended_provider = "tie"
        recommendation_strength = str(parsed.get("recommendation_strength") or "recommended").strip().lower()
        if recommendation_strength not in {"most_recommended", "recommended", "review_needed"}:
            recommendation_strength = "recommended"
        return {
            "reviewer_provider": reviewer_provider,
            "reviewer_label": _provider_label(reviewer_provider),
            "reviewer_model": reviewer_model,
            "recommended_provider": recommended_provider,
            "recommendation_strength": recommendation_strength,
            "rationale": str(parsed.get("rationale") or "").strip(),
            "agreements": [str(item).strip() for item in parsed.get("agreements", []) if str(item).strip()],
            "concerns": [str(item).strip() for item in parsed.get("concerns", []) if str(item).strip()],
        }
    except Exception as exc:
        _log_ai_debug_failure("AI peer review failed for %s", exc, reviewer_provider)
        return None


def _build_consensus_solution(
    *,
    candidates_by_provider: dict[str, dict[str, Any]],
    peer_reviews: list[dict[str, Any]],
    unavailable_providers: list[str],
    error_context: dict[str, Any],
) -> dict[str, Any] | None:
    if not candidates_by_provider:
        return None

    votes = [review.get("recommended_provider") for review in peer_reviews if review.get("recommended_provider") in candidates_by_provider]
    recommended_provider: str | None = None
    recommendation_strength = "recommended"

    if len(candidates_by_provider) == 1:
        recommended_provider = next(iter(candidates_by_provider.keys()))
    elif votes and len(set(votes)) == 1:
        recommended_provider = str(votes[0])
        strengths = {str(review.get("recommendation_strength") or "") for review in peer_reviews}
        recommendation_strength = "most_recommended" if "most_recommended" in strengths else "recommended"
    elif votes:
        counts = {provider: votes.count(provider) for provider in candidates_by_provider}
        ranked = sorted(
            candidates_by_provider.keys(),
            key=lambda provider: (counts.get(provider, 0), _score_candidate(candidates_by_provider[provider])),
            reverse=True,
        )
        recommended_provider = ranked[0]
        recommendation_strength = "recommended" if counts.get(ranked[0], 0) > counts.get(ranked[1], 0) else "review_needed"
    else:
        ranked = sorted(candidates_by_provider.keys(), key=lambda provider: _score_candidate(candidates_by_provider[provider]), reverse=True)
        recommended_provider = ranked[0]
        recommendation_strength = "recommended" if len(ranked) > 1 else "most_recommended"

    recommended_candidate = candidates_by_provider.get(recommended_provider or "")
    if not recommended_candidate:
        recommended_provider = next(iter(candidates_by_provider.keys()))
        recommended_candidate = candidates_by_provider[recommended_provider]

    agreement_points = _merge_unique_strings(*[review.get("agreements") for review in peer_reviews])
    difference_points = _merge_unique_strings(*[review.get("concerns") for review in peer_reviews])
    rationales = [str(review.get("rationale") or "").strip() for review in peer_reviews if str(review.get("rationale") or "").strip()]
    rationale_text = " ".join(rationales).strip()
    if not rationale_text:
        rationale_text = (
            f"{_provider_label(recommended_provider)} produced the strongest actionable fix based on "
            f"confidence, implementation detail, and cross-model review."
        )

    other_summaries = []
    for provider_name, candidate in candidates_by_provider.items():
        if provider_name == recommended_provider:
            continue
        other_summaries.append(
            f"{_provider_label(provider_name)} suggested: {candidate.get('suggested_fix') or candidate.get('description') or 'No summary available.'}"
        )
    if unavailable_providers:
        other_summaries.extend(f"{_provider_label(provider)} analysis unavailable because the provider is not configured." for provider in unavailable_providers)

    return {
        "solution_id": f"ai_consensus_{uuid.uuid4().hex[:8]}",
        "type": "ai_consensus",
        "title": "AI Comprehensive Fix",
        "description": (
            f"{_provider_label(recommended_provider)} is {_humanize_recommendation_strength(recommendation_strength).lower()} "
            f"for this failure."
        ),
        "root_cause": recommended_candidate.get("root_cause") or recommended_candidate.get("description") or "",
        "suggested_fix": recommended_candidate.get("suggested_fix") or recommended_candidate.get("description") or "",
        "corrected_xpath": _clean_candidate_locator(recommended_candidate.get("corrected_xpath")),
        "healed_xpath": _clean_candidate_locator(recommended_candidate.get("healed_xpath")),
        "code_snippet": recommended_candidate.get("code_snippet", ""),
        "confidence": min(max(float(recommended_candidate.get("confidence") or 0.0), 0.0), 1.0),
        "recommendations": _merge_unique_strings(
            recommended_candidate.get("recommendations"),
            agreement_points,
            other_summaries,
        ),
        "side_effects": _merge_unique_strings(
            recommended_candidate.get("side_effects"),
            *[candidate.get("side_effects") for candidate in candidates_by_provider.values()],
        ),
        "provider": "consensus",
        "model_used": " + ".join(
            filter(
                None,
                [str(candidate.get("model_used") or "").strip() for candidate in candidates_by_provider.values()],
            )
        ),
        "recommended_provider": recommended_provider,
        "recommendation_strength": recommendation_strength,
        "comparison": {
            "rationale": rationale_text,
            "agreement_points": agreement_points,
            "difference_points": difference_points,
            "reviews": peer_reviews,
            "unavailable_providers": unavailable_providers,
            "error_context": error_context,
        },
    }


def _decorate_solution(
    base: dict[str, Any],
    *,
    category: str | None,
    testcase_public_id: str | None,
    step_no: int | None,
    page_name: str | None,
    element_name: str | None,
    action_type: str | None,
    testcase_name: str | None,
) -> dict[str, Any]:
    new_xpath = _clean_candidate_locator(base.get("healed_xpath") or base.get("corrected_xpath"))
    new_action_type = base.get("new_action_type")
    new_value = base.get("new_value")
    new_expected_result = base.get("new_expected_result")

    # Fallback: if the AI returned a code_snippet that contains xpath-like
    # patterns and no explicit corrected_xpath, try to extract one.
    if not new_xpath and base.get("code_snippet"):
        import re as _re
        snippet = str(base["code_snippet"])
        xpath_match = _re.search(r"(//[\w@\[\]='\-\.\*/]+)", snippet)
        if xpath_match:
            candidate = xpath_match.group(1).strip()
            original = str(base.get("original_xpath") or "").strip()
            if candidate and candidate != original and len(candidate) > 3:
                new_xpath = candidate

    implementation_data = {
        "step_no": step_no,
        "new_xpath": new_xpath,
        "new_action_type": new_action_type,
        "new_value": new_value,
        "new_expected_result": new_expected_result,
        "page_name": page_name,
        "element_name": element_name,
        "testcase_public_id": testcase_public_id,
        "testcase_name": testcase_name,
        "action_type": action_type,
    }
    has_concrete_fix = bool(
        implementation_data.get("new_xpath")
        or implementation_data.get("new_action_type")
        or implementation_data.get("new_value") is not None
        or implementation_data.get("new_expected_result") is not None
    )
    # A solution is also considered implementable when it carries a meaningful
    # suggested_fix or code_snippet — the user can review and manually apply it,
    # and the frontend will show the analysis panel rather than a hard error.
    has_analysis_content = bool(
        str(base.get("suggested_fix") or "").strip()
        or str(base.get("code_snippet") or "").strip()
        or str(base.get("root_cause") or "").strip()
    )
    can_implement = has_concrete_fix or has_analysis_content
    return {
        **base,
        "root_cause": base.get("root_cause") or base.get("description") or base.get("reasoning") or "",
        "affected_files": _estimate_affected_targets(
            testcase_public_id=testcase_public_id,
            step_no=step_no,
            page_name=page_name,
            element_name=element_name,
        ),
        "side_effects": _merge_unique_strings(
            [str(item) for item in base.get("side_effects", []) if str(item).strip()],
            _estimate_side_effects(category, implementation_data.get("new_xpath")),
        ),
        "confidence_label": _confidence_label(base.get("confidence")),
        "preview_supported": has_concrete_fix,
        "can_implement": can_implement,
        "has_concrete_fix": has_concrete_fix,
        "implementation_data": implementation_data,
    }


def generate_solutions(
    *,
    flaw_id: str | None = None,
    result_id: str | None = None,
    step_no: int | None = None,
    testcase_name: str | None = None,
    error_message: str | None = None,
    xpath: str | None = None,
    element_name: str | None = None,
    page_name: str | None = None,
    action_type: str | None = None,
    category: str | None = None,
    executor_type: str | None = None,
    testcase_public_id: str | None = None,
    selected_model: str | None = None,
) -> dict[str, Any]:
    """Produce actionable solutions for a single flaw."""
    if result_id and (executor_type is None or testcase_name is None or testcase_public_id is None):
        step_detail = fetch_execution_step_detail(result_id=result_id, step_no=step_no or 0)
        execution = step_detail.get("execution") or {}
        testcase_name = testcase_name or execution.get("testcase_name")
        executor_type = executor_type or execution.get("executor_type")
        testcase_public_id = testcase_public_id or execution.get("testcase_public_id")

    if not category and error_message:
        category, _ = classify_error(error_message)

    solutions: list[dict[str, Any]] = []
    step_context = [
        {
            "step_no": step_no,
            "status": "FAIL",
            "test_step_description": f"Step {step_no}: {action_type or 'action'} on {element_name or 'element'}",
            "action_type": action_type or "",
            "page": page_name or "",
            "element_name": element_name or "",
            "xpath": xpath or "",
            "error_message": error_message or "",
        }
    ]
    ai_runtimes = _resolve_ai_runtimes(selected_model)
    unavailable_providers = [provider for provider in ("openai", "anthropic") if provider not in ai_runtimes]
    triage_by_provider: dict[str, dict[str, Any]] = {}
    comprehensive_by_provider: dict[str, dict[str, Any]] = {}

    preferred_provider = next(iter(ai_runtimes.keys()), None)
    if preferred_provider and xpath and category in ("locator_broken", None):
        preferred_runtime = ai_runtimes[preferred_provider]
        try:
            heal_result = ai_heal_locator(
                page_name=page_name or "Unknown Page",
                object_name=element_name or "Unknown Element",
                current_xpath=xpath,
                page_html_snippet="",
                error_message=error_message or "",
                selected_model=preferred_runtime.model,
                timeout_seconds=_debug_ai_timeout_seconds(),
                max_retries=0,
            )
            suggestions = heal_result.get("suggestions", []) if isinstance(heal_result, dict) else []
            best_suggestion = suggestions[0] if suggestions else None
            if best_suggestion and best_suggestion.get("xpath"):
                solutions.append(
                    {
                        "solution_id": f"ai_heal_{uuid.uuid4().hex[:8]}",
                        "type": "ai_healed_locator",
                        "title": f"{_provider_label(preferred_provider)} Locator Repair",
                        "description": "The model suggests replacing the broken locator with a healed version.",
                        "original_xpath": xpath,
                        "healed_xpath": best_suggestion["xpath"],
                        "confidence": best_suggestion.get("confidence", 0.75),
                        "reasoning": best_suggestion.get("reasoning", ""),
                        "root_cause": heal_result.get("root_cause_guess", best_suggestion.get("reasoning", "")),
                        "provider": preferred_provider,
                        "model_used": heal_result.get("model_used", preferred_runtime.model),
                    }
                )
        except Exception as exc:
            _log_ai_debug_failure("AI locator healing failed", exc)

    if _AI_AVAILABLE and error_message:
        for provider_name, runtime in ai_runtimes.items():
            try:
                triage = ai_triage_failure(
                    testcase_name=testcase_name or "",
                    error_message=error_message,
                    step_details=step_context,
                    executor_type=executor_type or "selenium",
                    selected_model=runtime.model,
                    timeout_seconds=_debug_ai_timeout_seconds(),
                    max_retries=0,
                )
                if triage and triage.get("root_cause"):
                    triage_solution = {
                        "solution_id": f"ai_triage_{provider_name}_{uuid.uuid4().hex[:8]}",
                        "type": "ai_triage",
                        "title": f"{_provider_label(provider_name)} Root-Cause Analysis",
                        "description": triage.get("root_cause", ""),
                        "suggested_fix": triage.get("suggested_fix", ""),
                        "confidence": triage.get("confidence", 0.70),
                        "category": triage.get("category", category),
                        "root_cause": triage.get("root_cause", ""),
                        "provider": provider_name,
                        "model_used": triage.get("model_used", runtime.model),
                    }
                    triage_by_provider[provider_name] = triage_solution
                    solutions.append(triage_solution)
            except Exception as exc:
                _log_ai_debug_failure("AI triage failed for %s", exc, provider_name)

        for provider_name, runtime in ai_runtimes.items():
            try:
                comp_fix = _generate_ai_comprehensive_fix(
                    error_message=error_message,
                    xpath=xpath,
                    element_name=element_name,
                    action_type=action_type,
                    page_name=page_name,
                    executor_type=executor_type,
                    selected_model=runtime.model,
                    provider=provider_name,
                )
                if comp_fix:
                    triage_root_cause = triage_by_provider.get(provider_name, {}).get("root_cause")
                    if triage_root_cause:
                        comp_fix["root_cause"] = triage_root_cause
                    comp_fix["title"] = f"{_provider_label(provider_name)} Suggested Fix"
                    comp_fix["provider"] = provider_name
                    comp_fix["model_used"] = comp_fix.get("model_used", runtime.model)
                    comprehensive_by_provider[provider_name] = comp_fix
                    solutions.append(comp_fix)
            except Exception as exc:
                _log_ai_debug_failure("AI comprehensive fix failed for %s", exc, provider_name)

    solutions.extend(
        generate_code_technique_solutions(
            category=category or "unknown",
            xpath=xpath or "",
            executor_type=executor_type or "selenium",
        )
    )

    candidate_by_provider: dict[str, dict[str, Any]] = {}
    for provider_name in ai_runtimes:
        candidate = comprehensive_by_provider.get(provider_name) or triage_by_provider.get(provider_name)
        if candidate:
            candidate_by_provider[provider_name] = candidate

    peer_reviews: list[dict[str, Any]] = []
    if len(candidate_by_provider) >= 2:
        candidate_snapshots = {
            provider_name: _candidate_snapshot(candidate)
            for provider_name, candidate in candidate_by_provider.items()
        }
        context_payload = {
            "testcase_name": testcase_name,
            "step_no": step_no,
            "error_message": error_message,
            "xpath": xpath,
            "element_name": element_name,
            "page_name": page_name,
            "action_type": action_type,
            "executor_type": executor_type,
            "category": category,
        }
        for provider_name, runtime in ai_runtimes.items():
            review = _generate_peer_review(
                reviewer_provider=provider_name,
                reviewer_model=runtime.model,
                context=context_payload,
                candidate_snapshots=candidate_snapshots,
            )
            if review:
                peer_reviews.append(review)

    consensus_solution = _build_consensus_solution(
        candidates_by_provider=candidate_by_provider,
        peer_reviews=peer_reviews,
        unavailable_providers=unavailable_providers,
        error_context={
            "testcase_name": testcase_name,
            "step_no": step_no,
            "error_message": error_message,
            "category": category,
            "xpath": xpath,
            "page_name": page_name,
            "element_name": element_name,
        },
    )
    if consensus_solution:
        solutions.insert(0, consensus_solution)

    decorated = [
        _decorate_solution(
            solution,
            category=category,
            testcase_public_id=testcase_public_id,
            step_no=step_no,
            page_name=page_name,
            element_name=element_name,
            action_type=action_type,
            testcase_name=testcase_name,
        )
        for solution in solutions
    ]
    return {
        "flaw_id": flaw_id,
        "solutions": decorated,
        "total_solutions": len(decorated),
    }


def _fetch_target_step(
    cursor: Any,
    *,
    testcase_db_id: int,
    step_no: int | None,
) -> dict[str, Any] | None:
    steps = fetch_teststeps_for_testcase(cursor, int(testcase_db_id))
    if not steps:
        return None
    if step_no is None:
        return steps[0]
    for step in steps:
        if _coerce_step_no(step.get("step_no")) == step_no:
            return step
    return None


def _fetch_page_object_rows(cursor: Any, *, page_name: str, element_name: str) -> list[dict[str, Any]]:
    cursor.execute(
        "SELECT id, page_name, object_name, xpath FROM pages WHERE page_name = ? AND object_name = ?",
        [page_name, element_name],
    )
    rows = []
    for row in cursor.fetchall():
        rows.append(
            {
                "id": int(row[0]),
                "page_name": str(row[1] or ""),
                "object_name": str(row[2] or ""),
                "xpath": str(row[3] or ""),
            }
        )
    return rows


def _fetch_linked_step_rows(cursor: Any, *, page_name: str, element_name: str, new_xpath: str) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT id, testcase_id, step_no, xpath, element_name, page
        FROM [dbo].[TestSteps]
        WHERE element_name = ?
          AND page = ?
          AND ISNULL(xpath, '') <> ?
        """,
        [element_name, page_name, new_xpath],
    )
    rows = []
    for row in cursor.fetchall():
        rows.append(
            {
                "id": int(row[0]),
                "testcase_id": int(row[1]),
                "step_no": _coerce_step_no(row[2]),
                "xpath": str(row[3] or ""),
                "element_name": str(row[4] or ""),
                "page": str(row[5] or ""),
            }
        )
    return rows


def _build_preview_operation(
    *,
    kind: str,
    path: str,
    summary: str,
    before_payload: Any,
    after_payload: Any,
    meta: dict[str, Any],
) -> dict[str, Any]:
    before_text = (
        before_payload
        if isinstance(before_payload, str)
        else json.dumps(before_payload, indent=2, sort_keys=True, default=str)
    )
    after_text = (
        after_payload
        if isinstance(after_payload, str)
        else json.dumps(after_payload, indent=2, sort_keys=True, default=str)
    )
    return {
        "operation_id": uuid.uuid4().hex[:10],
        "kind": kind,
        "path": path,
        "summary": summary,
        "before_text": before_text,
        "after_text": after_text,
        "diff": _make_unified_diff(path, before_text, after_text),
        "meta": meta,
    }


def _iter_candidate_source_files() -> list[Path]:
    files: list[Path] = []
    for root in SCAN_ROOTS:
        if not root.exists():
            continue
        for current_root, dirnames, filenames in os.walk(root):
            dirnames[:] = [name for name in dirnames if name not in IGNORED_DIRS]
            for filename in filenames:
                path = Path(current_root) / filename
                if path.suffix.lower() not in TEXT_FILE_SUFFIXES:
                    continue
                files.append(path)
    return files


def _build_file_patch_operations(*, old_text: str, new_text: str) -> list[dict[str, Any]]:
    if not old_text or not new_text or old_text == new_text:
        return []

    operations: list[dict[str, Any]] = []
    for path in _iter_candidate_source_files():
        if len(operations) >= MAX_FILE_PATCHES:
            break
        try:
            before_text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        if old_text not in before_text:
            continue
        after_text = before_text.replace(old_text, new_text)
        if after_text == before_text:
            continue
        rel = _repo_relative(path)
        operations.append(
            _build_preview_operation(
                kind="source_file_replace",
                path=rel,
                summary=f"Replace locator literal in {rel}",
                before_payload=before_text,
                after_payload=after_text,
                meta={"absolute_path": str(path.resolve()), "relative_path": rel},
            )
        )
    return operations


def preview_solution_fix(
    *,
    testcase_id: str,
    solution_id: str,
    implementation_data: dict[str, Any],
) -> dict[str, Any]:
    """Build a preview plan with diffs for DB and source-file changes."""
    step_no = _coerce_step_no(implementation_data.get("step_no"))
    new_xpath = str(implementation_data.get("new_xpath") or "").strip() or None
    new_action_type = str(implementation_data.get("new_action_type") or "").strip() or None
    new_value = implementation_data.get("new_value")
    new_expected = implementation_data.get("new_expected_result")
    page_name = str(implementation_data.get("page_name") or "").strip() or None
    element_name = str(implementation_data.get("element_name") or "").strip() or None
    testcase_name = str(implementation_data.get("testcase_name") or "").strip() or None
    result_id = str(implementation_data.get("result_id") or "").strip() or None
    testcase_public_id = str(implementation_data.get("testcase_public_id") or "").strip() or None

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        resolved = _resolve_testcase_context(
            cursor,
            testcase_identifier=testcase_id,
            testcase_public_id=testcase_public_id,
            testcase_name=testcase_name,
            result_id=result_id,
            step_no=step_no,
        )
        testcase_db_id = resolved.get("db_id")
        if not testcase_db_id:
            return {"success": False, "error": "Unable to resolve the target test case"}

        target_step = _fetch_target_step(cursor, testcase_db_id=int(testcase_db_id), step_no=step_no)
        operations: list[dict[str, Any]] = []
        changes_summary: list[str] = []
        affected_files = _estimate_affected_targets(
            testcase_public_id=resolved.get("public_id"),
            step_no=step_no,
            page_name=page_name,
            element_name=element_name,
        )

        if target_step:
            updated_step = dict(target_step)
            field_changes: list[str] = []
            if new_xpath and updated_step.get("xpath") != new_xpath:
                field_changes.append(f"xpath: '{updated_step.get('xpath') or ''}' -> '{new_xpath}'")
                updated_step["xpath"] = new_xpath
            if new_action_type and updated_step.get("action_type") != new_action_type:
                field_changes.append(
                    f"action_type: '{updated_step.get('action_type') or ''}' -> '{new_action_type}'"
                )
                updated_step["action_type"] = new_action_type
            if new_value is not None and updated_step.get("values") != new_value:
                field_changes.append("values updated")
                updated_step["values"] = new_value
            if new_expected is not None and updated_step.get("expected_result") != new_expected:
                field_changes.append("expected_result updated")
                updated_step["expected_result"] = new_expected

            if field_changes:
                changes_summary.append(f"Step {step_no}: " + ", ".join(field_changes))
                operations.append(
                    _build_preview_operation(
                        kind="db_step_update",
                        path=f"db/TestCases/{resolved.get('public_id') or testcase_db_id}/step_{step_no}.json",
                        summary=f"Update step {step_no} in the consolidated TestSteps table",
                        before_payload=target_step,
                        after_payload=updated_step,
                        meta={
                            "row_id": target_step.get("id"),
                            "testcase_db_id": int(testcase_db_id),
                            "step_no": step_no,
                            "before": deepcopy(target_step),
                            "after": deepcopy(updated_step),
                        },
                    )
                )

            if new_xpath and target_step.get("xpath"):
                operations.extend(
                    _build_file_patch_operations(
                        old_text=str(target_step.get("xpath") or ""),
                        new_text=new_xpath,
                    )
                )

        if new_xpath and page_name and element_name:
            page_rows = _fetch_page_object_rows(cursor, page_name=page_name, element_name=element_name)
            for row in page_rows:
                if row.get("xpath") == new_xpath:
                    continue
                changes_summary.append(f"Page object {page_name}.{element_name} updated")
                operations.append(
                    _build_preview_operation(
                        kind="db_page_object_update",
                        path=f"db/pages/{page_name}.{element_name}[{row['id']}].json",
                        summary=f"Update governed page object for {page_name}.{element_name}",
                        before_payload=row,
                        after_payload={**row, "xpath": new_xpath},
                        meta={
                            "row_id": row["id"],
                            "before": deepcopy(row),
                            "after": {**row, "xpath": new_xpath},
                        },
                    )
                )

            linked_rows = _fetch_linked_step_rows(
                cursor,
                page_name=page_name,
                element_name=element_name,
                new_xpath=new_xpath,
            )
            for row in linked_rows:
                if target_step and row.get("id") == target_step.get("id"):
                    continue
                changes_summary.append(
                    f"Linked step sync for testcase_id={row['testcase_id']} step={row['step_no']}"
                )
                operations.append(
                    _build_preview_operation(
                        kind="db_linked_step_xpath_sync",
                        path=f"db/TestSteps/{row['testcase_id']}/step_{row['step_no']}[{row['id']}].json",
                        summary=f"Synchronize linked step {row['step_no']} for {page_name}.{element_name}",
                        before_payload=row,
                        after_payload={**row, "xpath": new_xpath},
                        meta={
                            "row_id": row["id"],
                            "before": deepcopy(row),
                            "after": {**row, "xpath": new_xpath},
                        },
                    )
                )

        preview_id = uuid.uuid4().hex
        preview = {
            "success": True,
            "preview_id": preview_id,
            "solution_id": solution_id,
            "testcase_db_id": testcase_db_id,
            "testcase_public_id": resolved.get("public_id"),
            "testcase_name": resolved.get("name") or testcase_name or "",
            "can_apply": len(operations) > 0,
            "operation_count": len(operations),
            "changes_summary": changes_summary,
            "affected_files": affected_files + [
                {
                    "path": op["path"],
                    "kind": op["kind"],
                    "reason": op["summary"],
                }
                for op in operations
                if not any(item.get("path") == op["path"] for item in affected_files)
            ],
            "patches": [
                {
                    "operation_id": op["operation_id"],
                    "kind": op["kind"],
                    "path": op["path"],
                    "summary": op["summary"],
                    "diff": op["diff"],
                }
                for op in operations
            ],
        }
        _PREVIEW_CACHE[preview_id] = {
            "preview": preview,
            "operations": operations,
            "context": {
                "testcase_db_id": testcase_db_id,
                "testcase_public_id": resolved.get("public_id"),
                "testcase_name": resolved.get("name") or testcase_name or "",
            },
        }
        return preview
    finally:
        conn.close()


def _write_backup_manifest(backup_id: str, manifest: dict[str, Any]) -> Path:
    DEBUG_BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    backup_dir = DEBUG_BACKUP_ROOT / backup_id
    backup_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    return manifest_path


def _apply_preview_plan(preview_id: str, *, applied_by: str | None = None) -> dict[str, Any]:
    cached = _PREVIEW_CACHE.get(preview_id)
    if not cached:
        return {"success": False, "error": "Preview not found or expired"}

    operations = cached.get("operations") or []
    if not operations:
        return {"success": False, "error": "The preview does not contain any changes to apply"}

    backup_id = uuid.uuid4().hex
    backup_dir = DEBUG_BACKUP_ROOT / backup_id
    backup_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, Any] = {
        "backup_id": backup_id,
        "preview_id": preview_id,
        "created_at": _now_iso(),
        "applied_by": applied_by,
        "operations": [],
    }

    conn = get_db_connection(autocommit=False)
    try:
        cursor = conn.cursor()
        changes_applied: list[str] = []
        files_modified: list[str] = []

        for op in operations:
            kind = op["kind"]
            meta = op["meta"]
            manifest_entry = {
                "kind": kind,
                "path": op["path"],
                "summary": op["summary"],
                "before_text": op["before_text"],
                "after_text": op["after_text"],
                "meta": meta,
            }

            if kind == "db_step_update":
                after = meta["after"]
                cursor.execute(
                    """
                    UPDATE [dbo].[TestSteps]
                    SET xpath = ?, action_type = ?, [values] = ?, expected_result = ?
                    WHERE id = ?
                    """,
                    [
                        after.get("xpath"),
                        after.get("action_type"),
                        after.get("values"),
                        after.get("expected_result"),
                        meta["row_id"],
                    ],
                )
                changes_applied.append(op["summary"])
            elif kind == "db_page_object_update":
                after = meta["after"]
                cursor.execute(
                    "UPDATE pages SET xpath = ?, updated_at = GETUTCDATE() WHERE id = ?",
                    [after.get("xpath"), meta["row_id"]],
                )
                changes_applied.append(op["summary"])
            elif kind == "db_linked_step_xpath_sync":
                after = meta["after"]
                cursor.execute(
                    "UPDATE [dbo].[TestSteps] SET xpath = ? WHERE id = ?",
                    [after.get("xpath"), meta["row_id"]],
                )
                changes_applied.append(op["summary"])
            elif kind == "source_file_replace":
                absolute_path = Path(meta["absolute_path"])
                rel = meta["relative_path"]
                backup_file = backup_dir / "files" / rel
                backup_file.parent.mkdir(parents=True, exist_ok=True)
                if absolute_path.exists():
                    shutil.copy2(absolute_path, backup_file)
                absolute_path.write_text(op["after_text"], encoding="utf-8")
                manifest_entry["backup_file"] = str(backup_file)
                changes_applied.append(op["summary"])
                files_modified.append(rel)
            manifest["operations"].append(manifest_entry)

        conn.commit()
        _write_backup_manifest(backup_id, manifest)
        return {
            "success": True,
            "backup_id": backup_id,
            "preview_id": preview_id,
            "changes_applied": changes_applied,
            "files_modified": files_modified,
            "applied_by": applied_by,
            "applied_at": _now_iso(),
        }
    except Exception as exc:
        conn.rollback()
        logger.error("apply preview plan failed: %s", exc, exc_info=True)
        return {"success": False, "error": str(exc)}
    finally:
        conn.close()


def implement_solution(
    *,
    testcase_id: str,
    solution_id: str,
    implementation_data: dict[str, Any],
    preview_id: str | None = None,
    confirm: bool = False,
    applied_by: str | None = None,
) -> dict[str, Any]:
    """Apply a solution after an explicit diff-preview confirmation."""
    if preview_id:
        if not confirm:
            return {"success": False, "error": "Explicit confirmation is required before applying the preview"}
        applied = _apply_preview_plan(preview_id, applied_by=applied_by)
        if applied.get("success"):
            return applied

        preview_missing = str(applied.get("error") or "").strip().lower() == "preview not found or expired"
        if implementation_data and preview_missing:
            rebuilt_preview = preview_solution_fix(
                testcase_id=testcase_id,
                solution_id=solution_id,
                implementation_data=implementation_data,
            )
            if not rebuilt_preview.get("success"):
                return rebuilt_preview
            rebuilt_preview_id = str(rebuilt_preview.get("preview_id") or "").strip()
            if not rebuilt_preview.get("can_apply") or not rebuilt_preview_id:
                return {
                    "success": False,
                    "error": "No implementable changes were generated for this solution",
                    "preview": rebuilt_preview,
                }
            reapplied = _apply_preview_plan(rebuilt_preview_id, applied_by=applied_by)
            if not reapplied.get("success"):
                return reapplied
            return {
                **reapplied,
                "preview_id": rebuilt_preview_id,
                "preview_rebuilt": True,
            }
        return applied

    preview = preview_solution_fix(
        testcase_id=testcase_id,
        solution_id=solution_id,
        implementation_data=implementation_data,
    )
    if not preview.get("success"):
        return preview
    if not preview.get("can_apply"):
        return {"success": False, "error": "No implementable changes were generated for this solution"}
    return {
        "success": False,
        "error": "Preview confirmation required",
        "preview_required": True,
        "preview": preview,
    }


def revert_solution(*, backup_id: str) -> dict[str, Any]:
    """Restore files and DB rows from a previously created backup."""
    manifest_path = DEBUG_BACKUP_ROOT / backup_id / "manifest.json"
    if not manifest_path.exists():
        return {"success": False, "error": "Backup not found"}

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    conn = get_db_connection(autocommit=False)
    try:
        cursor = conn.cursor()
        restored: list[str] = []

        for op in manifest.get("operations", []):
            kind = op["kind"]
            meta = op["meta"]
            if kind == "db_step_update":
                before = meta["before"]
                cursor.execute(
                    """
                    UPDATE [dbo].[TestSteps]
                    SET xpath = ?, action_type = ?, [values] = ?, expected_result = ?
                    WHERE id = ?
                    """,
                    [
                        before.get("xpath"),
                        before.get("action_type"),
                        before.get("values"),
                        before.get("expected_result"),
                        meta["row_id"],
                    ],
                )
                restored.append(op["path"])
            elif kind == "db_page_object_update":
                before = meta["before"]
                cursor.execute(
                    "UPDATE pages SET xpath = ?, updated_at = GETUTCDATE() WHERE id = ?",
                    [before.get("xpath"), meta["row_id"]],
                )
                restored.append(op["path"])
            elif kind == "db_linked_step_xpath_sync":
                before = meta["before"]
                cursor.execute(
                    "UPDATE [dbo].[TestSteps] SET xpath = ? WHERE id = ?",
                    [before.get("xpath"), meta["row_id"]],
                )
                restored.append(op["path"])
            elif kind == "source_file_replace":
                backup_file = Path(op.get("backup_file") or "")
                target = REPO_ROOT / op["path"]
                if backup_file.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup_file, target)
                else:
                    target.write_text(op["before_text"], encoding="utf-8")
                restored.append(op["path"])

        conn.commit()
        return {
            "success": True,
            "backup_id": backup_id,
            "restored_targets": restored,
            "reverted_at": _now_iso(),
        }
    except Exception as exc:
        conn.rollback()
        logger.error("revert_solution failed: %s", exc, exc_info=True)
        return {"success": False, "error": str(exc)}
    finally:
        conn.close()


def _build_test_metadata_for_rerun(
    cursor: Any,
    *,
    testcase_db_id: int,
    testcase_name: str,
) -> dict[str, Any]:
    cursor.execute(
        """
        SELECT tc.testcase_id, tc.suite_type, tc.module_id, tc.project_id,
               COALESCE(m.module_name, 'Unknown Module') as module_name,
               COALESCE(p1.name, p2.name, 'Unknown Project') as project_name
        FROM TestCases tc
        LEFT JOIN Modules m ON tc.module_id = m.id
        LEFT JOIN Projects p1 ON tc.project_id = p1.id
        LEFT JOIN Projects p2 ON m.project_id = p2.id
        WHERE tc.id = ?
        """,
        [testcase_db_id],
    )
    row = cursor.fetchone()
    if not row:
        return {
            "testcase_id": testcase_name,
            "suite_type": "regression",
            "module_name": "Unknown Module",
            "project_name": "Unknown Project",
            "module_id": None,
            "project_id": None,
        }
    return {
        "testcase_id": row[0] or testcase_name,
        "suite_type": row[1] or "regression",
        "module_id": row[2],
        "project_id": row[3],
        "module_name": row[4],
        "project_name": row[5],
        "testrun_id": f"debug-rerun-{uuid.uuid4().hex[:8]}",
        "result_id": f"debug-rerun-result-{uuid.uuid4().hex[:8]}",
    }


def rerun_failed_step(
    *,
    testcase_id: str,
    step_no: int,
    executor_type: str = "selenium",
    testcase_name: str | None = None,
    testcase_public_id: str | None = None,
    result_id: str | None = None,
    user_email: str | None = None,
) -> dict[str, Any]:
    """Execute only the targeted failed step and return updated inline results."""
    resolved_step_no = _coerce_step_no(step_no)
    if resolved_step_no is None:
        return {"success": False, "error": "step_no is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        resolved = _resolve_testcase_context(
            cursor,
            testcase_identifier=testcase_id,
            testcase_public_id=testcase_public_id,
            testcase_name=testcase_name,
            result_id=result_id,
            step_no=step_no,
        )
        testcase_db_id = resolved.get("db_id")
        if not testcase_db_id:
            return {"success": False, "error": "Unable to resolve the target test case"}

        resolved_name = resolved.get("name") or testcase_name or ""
        target_step = _fetch_target_step(cursor, testcase_db_id=int(testcase_db_id), step_no=step_no)
        if not target_step:
            return {"success": False, "error": f"Unable to find step {step_no} for the target test case"}
        test_metadata = _build_test_metadata_for_rerun(
            cursor,
            testcase_db_id=int(testcase_db_id),
            testcase_name=resolved_name,
        )
    finally:
        conn.close()

    orchestrator = ExecutionOrchestrator()
    request = ExecutionRequest(
        testcase_name=resolved_name,
        executor_type=executor_type or "selenium",
        request_data={"headless": True, "enable_isolation": True, "rerun_step_no": step_no},
        user_email=user_email,
    )
    executor = orchestrator.create_executor(request, server_execution=False)
    result = executor.execute_test_case(resolved_name, [target_step], test_metadata)
    step_result = (result.get("step_results") or [{}])[0]
    step_result["step_no"] = step_no
    step_result["description"] = target_step.get("test_step_description") or step_result.get("description")
    step_result["test_step_description"] = target_step.get("test_step_description") or step_result.get("test_step_description")
    step_result["element_name"] = target_step.get("element_name") or step_result.get("element_name")
    step_result["action_type"] = target_step.get("action_type") or step_result.get("action_type")
    step_result["xpath"] = target_step.get("xpath") or step_result.get("xpath")
    step_result["values"] = target_step.get("values") or step_result.get("values")

    synthetic_execution = {
        "id": result.get("result_id") or result.get("testrun_id") or uuid.uuid4().hex[:8],
        "result_id": result.get("result_id") or uuid.uuid4().hex[:8],
        "execution_id": result.get("testrun_id") or result.get("result_id") or uuid.uuid4().hex[:8],
        "testcase_name": resolved_name,
        "status": result.get("status"),
        "executor_type": executor_type,
        "start_time": _serialize_datetime(result.get("start_time")) or _now_iso(),
        "end_time": _serialize_datetime(result.get("end_time")) or _now_iso(),
        "step_results": result.get("step_results") or [],
        "browser": result.get("browser_info"),
        "environment": "",
    }
    synthetic_execution["raw_logs"] = _build_execution_raw_logs(synthetic_execution)
    diagnostics = detect_flaws(result_id=str(synthetic_execution["result_id"])) if False else {
        "flaws": analyze_execution_flaws(synthetic_execution["step_results"], str(synthetic_execution["result_id"])),
        "diagnostics": [],
    }
    for flaw in diagnostics.get("flaws", []):
        _enrich_flaw_with_logs(synthetic_execution, flaw)
    diagnostics["diagnostics"] = diagnostics.get("flaws", [])

    return {
        "success": True,
        "step_no": step_no,
        "step_result": step_result,
        "rerun_result": result,
        "raw_logs": synthetic_execution["raw_logs"],
        "diagnostics": diagnostics.get("diagnostics", []),
    }


def run_full_analysis(
    *,
    result_id: str | None = None,
    execution_id: str | None = None,
    testcase_name: str | None = None,
    selected_model: str | None = None,
) -> dict[str, Any]:
    """Run the complete three-panel analysis pipeline."""
    raw_data = fetch_execution_raw_data(
        result_id=result_id,
        execution_id=execution_id,
        testcase_name=testcase_name,
        limit=20,
    )
    flaw_data = detect_flaws(
        result_id=result_id,
        execution_id=execution_id,
        testcase_name=testcase_name,
    )
    solutions_by_flaw: list[dict[str, Any]] = []
    for flaw in flaw_data.get("flaws", [])[:10]:
        try:
            solution_data = generate_solutions(
                flaw_id=flaw.get("flaw_id"),
                result_id=flaw.get("result_id"),
                step_no=flaw.get("step_no"),
                testcase_name=flaw.get("testcase_name"),
                testcase_public_id=flaw.get("testcase_public_id"),
                error_message=flaw.get("error_message"),
                xpath=flaw.get("xpath"),
                element_name=flaw.get("element_name"),
                page_name=flaw.get("page_name"),
                action_type=flaw.get("action_type"),
                category=flaw.get("category"),
                executor_type=flaw.get("executor_type"),
                selected_model=selected_model,
            )
            solutions_by_flaw.append(
                {
                    "flaw": flaw,
                    "solutions": solution_data.get("solutions", []),
                }
            )
        except Exception:
            logger.warning("Solution generation failed for flaw %s", flaw.get("flaw_id"), exc_info=True)

    return {
        "left_panel": raw_data,
        "right_panel": flaw_data,
        "bottom_terminal": {
            "flaw_solutions": solutions_by_flaw,
            "total_solutions": sum(len(item.get("solutions", [])) for item in solutions_by_flaw),
        },
    }


def _generate_ai_comprehensive_fix(
    *,
    error_message: str,
    xpath: str | None,
    element_name: str | None,
    action_type: str | None,
    page_name: str | None,
    executor_type: str | None,
    selected_model: str | None,
    provider: str | None = None,
) -> dict[str, Any] | None:
    """Use the generic chat-completion endpoint for a comprehensive fix."""
    if not _AI_AVAILABLE:
        return None

    prompt = (
        "You are a test-automation debugging expert. Analyze the following failure "
        "and provide a comprehensive fix.\n\n"
        f"Error: {error_message}\n"
        f"XPath: {xpath or 'N/A'}\n"
        f"Element: {element_name or 'N/A'}\n"
        f"Action: {action_type or 'N/A'}\n"
        f"Page: {page_name or 'N/A'}\n"
        f"Executor: {executor_type or 'selenium'}\n\n"
        "Respond ONLY with a valid JSON object containing these keys:\n"
        "  root_cause          — string: concise explanation of why the test failed\n"
        "  fix_description     — string: human-readable description of the recommended fix\n"
        "  corrected_xpath     — string or null: a corrected XPath locator if the locator is broken or missing; "
        "null if the failure is not locator-related\n"
        "  corrected_action_type — string or null: a corrected action type (e.g. 'click', 'type', 'assert_text') "
        "if the action itself is wrong; null otherwise\n"
        "  corrected_value     — string or null: a corrected input value or test-data value if the current value "
        "is wrong or missing; null otherwise\n"
        "  corrected_expected_result — string or null: a corrected expected result string if the assertion "
        "baseline is wrong; null otherwise\n"
        "  code_snippet        — string: a ready-to-use code snippet that demonstrates the fix (always provide this)\n"
        "  confidence          — number between 0 and 1\n"
        "  side_effects        — array of strings listing potential side effects of applying this fix\n"
        "  additional_recommendations — array of strings with extra advice\n\n"
        "IMPORTANT RULES:\n"
        "1. Always provide a non-empty code_snippet showing how to apply the fix.\n"
        "2. Provide at least one corrected_* field with a concrete non-null value whenever the failure "
        "has a clear automated fix (broken locator → corrected_xpath, wrong action → corrected_action_type, "
        "wrong value → corrected_value, wrong assertion → corrected_expected_result).\n"
        "3. If the failure is environmental or requires manual intervention, set all corrected_* fields to null "
        "but still provide a detailed root_cause, fix_description, and code_snippet.\n"
        "4. Never return 'N/A', 'n/a', 'none', or 'null' as a string — use JSON null instead."
    )

    try:
        raw = create_chat_completion(
            "You are a test-automation debugging expert who returns valid JSON only.",
            prompt,
            max_tokens=2200,
            selected_model=selected_model,
            provider=provider,
            timeout_seconds=_debug_ai_timeout_seconds(),
            max_retries=0,
        )
        text = raw if isinstance(raw, str) else str(raw)
        parsed = extract_json(text)
        if not parsed:
            return None
        corrected_xpath = _clean_candidate_locator(parsed.get("corrected_xpath"))
        corrected_action = str(parsed.get("corrected_action_type") or "").strip() or None
        if corrected_action and corrected_action.lower() in {"n/a", "na", "none", "null", "not applicable"}:
            corrected_action = None
        corrected_value = parsed.get("corrected_value")
        if isinstance(corrected_value, str) and corrected_value.strip().lower() in {"", "n/a", "na", "none", "null", "not applicable"}:
            corrected_value = None
        corrected_expected = parsed.get("corrected_expected_result")
        if isinstance(corrected_expected, str) and corrected_expected.strip().lower() in {"", "n/a", "na", "none", "null", "not applicable"}:
            corrected_expected = None

        result_dict: dict[str, Any] = {
            "solution_id": f"ai_comp_{uuid.uuid4().hex[:8]}",
            "type": "ai_comprehensive",
            "title": "AI Comprehensive Fix",
            "description": parsed.get("fix_description", "AI-generated fix"),
            "suggested_fix": parsed.get("fix_description", "AI-generated fix"),
            "root_cause": parsed.get("root_cause", parsed.get("fix_description", "")),
            "corrected_xpath": corrected_xpath,
            "code_snippet": parsed.get("code_snippet", ""),
            "confidence": min(float(parsed.get("confidence", 0.65)), 1.0),
            "recommendations": parsed.get("additional_recommendations", []),
            "side_effects": parsed.get("side_effects", []),
            "model_used": selected_model,
        }
        if corrected_action:
            result_dict["new_action_type"] = corrected_action
        if corrected_value is not None:
            result_dict["new_value"] = corrected_value
        if corrected_expected is not None:
            result_dict["new_expected_result"] = corrected_expected
        return result_dict
    except Exception as exc:
        _log_ai_debug_failure("AI comprehensive fix generation failed", exc)
        return None
