from __future__ import annotations

from dataclasses import dataclass
from flask import Blueprint, Response, jsonify, request, send_from_directory
from flask_socketio import emit, join_room, leave_room
from typing import Any, Callable
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
import zipfile
from datetime import datetime, timezone
from urllib.parse import unquote

import pytz
import requests
from werkzeug.security import check_password_hash, generate_password_hash

from common.db import (
    fetch_legacy_teststeps_table,
    fetch_teststeps_for_testcase,
    get_db_connection,
)
from common.auth_context import (
    get_current_user,
    get_current_user_email,
    is_preflight_request,
    require_capability,
)
from common.runtime_helpers import (
    format_timestamp,
    generate_result_id,
    generate_testrun_id,
    generate_unique_table_name,
    sanitize_table_name,
)
from common.types import ExecutionRequest
from catalog import design_service
from config import get_settings
from execution.orchestrator import ExecutionOrchestrator
from extensions import socketio


def _missing_dependency(name: str) -> Callable[..., Any]:
    """Return a placeholder callable until runtime injects the real dependency."""

    def _raiser(*_args, **_kwargs):
        raise RuntimeError(f"Execution route dependency '{name}' was not injected")

    return _raiser


settings = get_settings()
execution_orchestrator = ExecutionOrchestrator()
execution_results: dict[str, Any] = {}
active_server_managers: dict[str, Any] = {}
remote_viewing_sessions: dict[str, Any] = {}
active_test_sessions: dict[str, Any] = {}

try:
    from vnc_session_manager import vnc_manager as _vnc_manager
except Exception:
    _vnc_manager = None
vnc_manager: Any = _vnc_manager

try:
    from server_execution_manager import ServerExecutionManager as _ServerExecutionManager
except Exception:
    _ServerExecutionManager = None
ServerExecutionManager: Any = _ServerExecutionManager

RemoteViewingSession: Any = None
store_selenium_results: Callable[..., Any] = _missing_dependency("store_selenium_results")
auto_generate_allure_report: Callable[..., Any] = _missing_dependency("auto_generate_allure_report")
create_queued_testcases_table: Callable[..., Any] = _missing_dependency("create_queued_testcases_table")


def _coerce_non_empty_str(value: Any, default: str) -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_selected_suites(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _get_actor_email(actor: Any = None) -> str | None:
    resolved_actor = actor or get_current_user()
    email = getattr(resolved_actor, "email", None)
    return email if isinstance(email, str) and email else None


def _normalize_scalar(value: Any) -> Any:
    item_method = getattr(value, "item", None)
    if callable(item_method):
        try:
            return item_method()
        except Exception:
            return value
    return value


def _stringify_cell_value(value: Any) -> str:
    if value is None:
        return ""
    normalized = _normalize_scalar(value)
    isoformat_method = getattr(normalized, "isoformat", None)
    if callable(isoformat_method):
        try:
            return str(isoformat_method())
        except TypeError:
            pass
    return str(normalized)


def _get_request_sid() -> str | None:
    sid = getattr(request, "sid", None)
    return sid if isinstance(sid, str) and sid else None


@dataclass
class ServerExecutionContext:
    execution_id: str
    user_email: str
    test_cases: list[dict[str, Any]]
    selected_suites: list[dict[str, Any]]
    executor_type: str
    browser_name: str
    headless: bool
    enable_isolation: bool
    enable_parallel: bool
    max_concurrent: int
    enable_streaming: bool
    vnc_session_info: dict[str, Any] | None
    server_manager: Any
    execution_metadata: dict[str, Any]


def _enrich_server_test_cases(test_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched_test_cases = []
    for tc in test_cases:
        enriched_tc = dict(tc)
        testcase_name = _coerce_non_empty_str(enriched_tc.get("name"), "unnamed_testcase")
        if "value_set_index" not in enriched_tc and "valueSetIndex" in enriched_tc:
            enriched_tc["value_set_index"] = enriched_tc.get("valueSetIndex")
        if "dataset_row_index" not in enriched_tc and "datasetRowIndex" in enriched_tc:
            enriched_tc["dataset_row_index"] = enriched_tc.get("datasetRowIndex")
        if "dataset_name" not in enriched_tc and "datasetName" in enriched_tc:
            enriched_tc["dataset_name"] = enriched_tc.get("datasetName")
        if "value_source" not in enriched_tc and "valueSource" in enriched_tc:
            enriched_tc["value_source"] = enriched_tc.get("valueSource")
        if "with_values" not in enriched_tc:
            execution_mode = str(enriched_tc.get("executionMode", "") or "").lower()
            enriched_tc["with_values"] = execution_mode == "with_value"

        suite_type = enriched_tc.get("suite_type") or enriched_tc.get("testsuitename")
        if not suite_type:
            suite_type = "regression"
            print(f"[SERVER_EXEC] No suite_type provided for {testcase_name}, defaulting to 'regression'")
        else:
            print(f"[SERVER_EXEC] Using suite_type from test case: '{suite_type}' for {testcase_name}")

        if not enriched_tc.get("testcase_id"):
            enriched_tc["testcase_id"] = f"TC_{testcase_name}_001"

        if not enriched_tc.get("testrun_id"):
            try:
                enriched_tc["testrun_id"] = generate_testrun_id(suite_type, testcase_name)
            except Exception as e:
                print(f"[SERVER_EXECUTE] Error generating testrun_id: {e}")
                enriched_tc["testrun_id"] = f"{suite_type}_{testcase_name}_TR001"

        if not enriched_tc.get("result_id") and enriched_tc.get("testrun_id"):
            try:
                enriched_tc["result_id"] = generate_result_id(enriched_tc["testcase_id"], enriched_tc["testrun_id"])
            except Exception as e:
                print(f"[SERVER_EXECUTE] Error generating result_id: {e}")
                enriched_tc["result_id"] = "TC001_TR001"

        enriched_test_cases.append(enriched_tc)
        print(
            f"[SERVER_EXECUTE] - {testcase_name}: "
            f"TC_ID={enriched_tc['testcase_id']}, "
            f"TR_ID={enriched_tc.get('testrun_id')}, "
            f"Result_ID={enriched_tc.get('result_id')}"
        )
    return enriched_test_cases


def _prepare_server_execution_context(
    data: dict[str, Any],
    user_email: str,
    *,
    execution_id: str | None = None,
) -> ServerExecutionContext:
    test_cases = data.get("test_cases", [])
    if not test_cases:
        raise ValueError("No test cases provided")

    selected_suites = data.get("selected_suites", [])
    executor_type = data.get("executor_type", "selenium")
    browser_name = str(data.get("browser_type") or data.get("browser_name") or "chromium").strip().lower()
    headless = bool(data.get("headless", False))
    enable_isolation = data.get("enable_isolation", True)
    enable_parallel = data.get("enable_parallel", False)
    max_concurrent = data.get("max_concurrent", 3)
    enable_streaming = data.get("enable_streaming", True)
    retry_policy = data.get("retry_policy") or {}
    artifact_policy = data.get("artifact_policy") or {}

    execution_id = execution_id or f"server_exec_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
    print(f"[SERVER_EXECUTE] Params:")
    print(f"  execution_id={execution_id}")
    print(f"  executor={executor_type}")
    print(f"  streaming={enable_streaming}")
    print(f"  user={user_email}")

    test_cases = _enrich_server_test_cases(test_cases)
    vnc_session_info = None

    if enable_streaming and user_email and vnc_manager:
        print(f"[VNC] Creating VNC session for user: {user_email}")
        try:
            max_attempts = 3
            for attempt in range(max_attempts):
                print(f"[VNC] Attempt {attempt + 1}/{max_attempts} to create VNC session")
                vnc_session_info = vnc_manager.start_streaming_session(user_email, execution_id)
                if vnc_session_info:
                    print(f"[VNC] Session created on attempt {attempt + 1}: {vnc_session_info.get('novnc_url')}")
                    break
                if attempt < max_attempts - 1:
                    retry_delay = 2 ** attempt
                    print(f"[VNC] Retrying in {retry_delay}s...")
                    time.sleep(retry_delay)
        except Exception as vnc_error:
            print(f"[VNC] Error creating VNC session: {str(vnc_error)}")
            vnc_session_info = None

    server_manager = ServerExecutionManager(
        execution_id=execution_id,
        test_cases=test_cases,
        selected_suites=selected_suites,
        executor_type=executor_type,
        browser_name=browser_name,
        headless=headless,
        enable_isolation=enable_isolation,
        enable_parallel=enable_parallel,
        max_concurrent=max_concurrent,
        enable_streaming=enable_streaming,
        user_email=user_email,
        vnc_session_info=vnc_session_info,
    )

    allure_base_url = (settings.allure_public_url or "").rstrip("/")
    if allure_base_url.endswith("/allure-report/index.html"):
        allure_report_url = allure_base_url
    elif allure_base_url.endswith("/allure-report"):
        allure_report_url = f"{allure_base_url}/index.html"
    elif allure_base_url:
        allure_report_url = f"{allure_base_url}/allure-report/index.html"
    else:
        allure_report_url = "/allure-report/index.html"

    execution_metadata = {
        "execution_lab_run_id": str(data.get("run_id") or data.get("execution_lab_run_id") or "").strip(),
        "agent_pool": str(data.get("agent_pool") or "").strip(),
        "environment_profile": str(data.get("environment_profile") or "").strip(),
        "priority": str(data.get("priority") or "").strip(),
        "scheduled_at": data.get("scheduled_at"),
        "attempt_number": _coerce_int(data.get("attempt_number"), 0),
        "max_attempts": _coerce_int(data.get("max_attempts") or retry_policy.get("max_attempts"), 1),
        "retry_of": str(data.get("retry_of") or "").strip(),
        "retry_backoff_seconds": _coerce_int(
            data.get("retry_backoff_seconds") or retry_policy.get("backoff_seconds"), 0
        ),
        "artifact_retention_days": (
            _coerce_int(data.get("artifact_retention_days"), 0)
            if data.get("artifact_retention_days") not in (None, "")
            else _coerce_int(artifact_policy.get("retention_days"), 0)
        ),
        "artifact_expires_at": data.get("artifact_expires_at"),
        "auto_cleanup_artifacts": (
            bool(data.get("auto_cleanup_artifacts"))
            if data.get("auto_cleanup_artifacts") is not None
            else bool(artifact_policy.get("auto_cleanup", True))
        ),
        "allure_report_url": allure_report_url,
        "external_execution_id": execution_id,
    }

    return ServerExecutionContext(
        execution_id=execution_id,
        user_email=user_email,
        test_cases=test_cases,
        selected_suites=selected_suites,
        executor_type=executor_type,
        browser_name=browser_name,
        headless=headless,
        enable_isolation=enable_isolation,
        enable_parallel=enable_parallel,
        max_concurrent=max_concurrent,
        enable_streaming=enable_streaming,
        vnc_session_info=vnc_session_info,
        server_manager=server_manager,
        execution_metadata=execution_metadata,
    )


def _build_server_execution_response(context: ServerExecutionContext) -> dict[str, Any]:
    status = context.server_manager.get_status()
    response = {
        "success": True,
        "execution_id": context.execution_id,
        "execution_mode": "server",
        "executor_type": context.executor_type,
        "test_cases_count": len(context.test_cases),
        "parallel_execution": context.enable_parallel,
        "max_concurrent": context.max_concurrent if context.enable_parallel else 1,
        "streaming_active": context.enable_streaming,
        "vnc_status": status.get("vnc_status", {
            "vnc_failed": False,
            "running_headless": False,
            "execution_mode": "vnc",
        }),
    }

    if context.vnc_session_info:
        novnc_url = context.vnc_session_info.get("novnc_url", "")
        session_id = context.vnc_session_info.get("session_id", "")
        if novnc_url:
            response["novnc_url"] = novnc_url
        if session_id:
            response["session_id"] = session_id

    return response


def _run_server_execution_context(context: ServerExecutionContext) -> dict[str, Any]:
    execution_results[context.execution_id] = {
        "status": "running",
        "execution_id": context.execution_id,
        "user_email": context.user_email,
        "started_at": format_timestamp(datetime.now(pytz.timezone("Asia/Kolkata"))),
        "executor_type": context.executor_type,
        "test_cases_count": len(context.test_cases),
        "results": [],
    }
    active_server_managers[context.execution_id] = context.server_manager

    try:
        print(f"[SERVER_EXECUTE] Background execution started: {context.execution_id}")
        results = context.server_manager.execute() or []
        print(f"[SERVER_EXECUTE] Background execution completed: {context.execution_id}")

        pass_count = 0
        fail_count = 0
        cancelled_count = 0
        for result in results:
            final_status = str(result.get("overall_status") or result.get("status") or "").upper()
            if final_status == "PASS":
                pass_count += 1
            elif final_status == "CANCELLED":
                cancelled_count += 1
            else:
                fail_count += 1

        execution_status = "completed"
        if context.server_manager.cancel_requested:
            execution_status = "cancelled"
        elif fail_count and not pass_count and not cancelled_count:
            execution_status = "failed"

        if results:
            for result in results:
                try:
                    result_with_metadata = dict(result)
                    result_with_metadata.setdefault("executor_type", context.executor_type)
                    for key, value in (context.execution_metadata or {}).items():
                        if value in (None, ""):
                            continue
                        result_with_metadata.setdefault(key, value)
                    result_with_metadata["external_execution_id"] = context.execution_id
                    result_with_metadata["execution_lab_status"] = execution_status
                    store_selenium_results(
                        result.get("testcase_name", "Unknown"),
                        result_with_metadata,
                        context.user_email,
                    )
                except Exception as store_err:
                    print(f"[SERVER_STORE] Error storing result: {store_err}")

        try:
            auto_generate_allure_report()
        except Exception as report_err:
            print(f"[ALLURE] Report generation failed: {report_err}")

        execution_results[context.execution_id] = {
            "status": execution_status,
            "execution_id": context.execution_id,
            "user_email": context.user_email,
            "started_at": execution_results.get(context.execution_id, {}).get("started_at"),
            "completed_at": format_timestamp(datetime.now(pytz.timezone("Asia/Kolkata"))),
            "executor_type": context.executor_type,
            "test_cases_count": len(context.test_cases),
            "results": results,
            "summary": {
                "total": len(results),
                "passed": pass_count,
                "failed": fail_count,
                "cancelled": cancelled_count,
            },
            "cancel_requested": context.server_manager.cancel_requested,
            "cancel_reason": context.server_manager.cancel_reason,
        }
    except Exception as e:
        print(f"[SERVER_EXECUTE] Execution failed: {e}")
        traceback.print_exc()
        execution_results[context.execution_id] = {
            "status": "failed",
            "execution_id": context.execution_id,
            "user_email": context.user_email,
            "started_at": execution_results.get(context.execution_id, {}).get("started_at"),
            "completed_at": format_timestamp(datetime.now(pytz.timezone("Asia/Kolkata"))),
            "executor_type": context.executor_type,
            "test_cases_count": len(context.test_cases),
            "error": str(e),
            "results": [],
            "cancel_requested": context.server_manager.cancel_requested,
            "cancel_reason": context.server_manager.cancel_reason,
        }
    finally:
        active_server_managers.pop(context.execution_id, None)

    return execution_results[context.execution_id]


def _cancel_server_execution(execution_id: str, reason: str | None = None) -> bool:
    manager = active_server_managers.get(execution_id)
    if not manager:
        return False

    if hasattr(manager, "request_cancel"):
        manager.request_cancel(reason)

    record = execution_results.get(execution_id)
    if record:
        record["status"] = "cancelling"
        record["cancel_requested"] = True
        record["cancel_reason"] = reason or "Execution cancelled"
        record["cancellation_requested_at"] = format_timestamp(datetime.now(pytz.timezone("Asia/Kolkata")))
    return True




def create_execution_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('execution', __name__)

    # --- Register EXtreme Live Execution Panel routes & SocketIO handlers ---
    try:
        from execution.extreme.live_panel import register_live_panel_routes
        register_live_panel_routes(bp, socketio)
        print("[EXTREME] Live execution panel routes registered")
    except Exception as _live_err:
        print(f"[EXTREME] Live panel routes unavailable (non-fatal): {_live_err}")

    def _dispatch_execution_lab_run(run_payload: dict[str, Any]) -> dict[str, Any]:
        user_email = (
            run_payload.get("submitted_by")
            or run_payload.get("user_email")
            or run_payload.get("requested_by")
            or ""
        ).strip()
        if not user_email:
            raise ValueError("Execution lab run is missing a user email")

        context = _prepare_server_execution_context(run_payload, user_email)
        final_record = _run_server_execution_context(context)
        status = str(final_record.get("status") or "failed").lower()
        dispatch = _build_server_execution_response(context)

        artifacts = [
            {
                "kind": "report",
                "name": "Allure Report",
                "url": settings.allure_public_url,
            }
        ]
        if dispatch.get("novnc_url"):
            artifacts.append(
                {
                    "kind": "stream",
                    "name": "Live Stream",
                    "url": dispatch["novnc_url"],
                }
            )

        return {
            "success": status == "completed",
            "status": status,
            "external_execution_id": context.execution_id,
            "dispatch": dispatch,
            "summary": final_record.get("summary", {}),
            "results": final_record.get("results", []),
            "error": final_record.get("error"),
            "cancelled": status == "cancelled",
            "artifacts": artifacts,
            "message": final_record.get("error") or f"Execution finished with status '{status}'",
        }

    def _normalize_queue_datetime(value: Any):
        if not value:
            return None
        try:
            parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed

    def _serialize_queue_payload(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=True, default=str)
        except Exception:
            return json.dumps({"serialization_error": True}, ensure_ascii=True)

    def _derive_assigned_agent(run_record: dict[str, Any]) -> str:
        dispatch = run_record.get("dispatch") or {}
        return (
            dispatch.get("agent_id")
            or dispatch.get("session_id")
            or dispatch.get("execution_host")
            or run_record.get("external_execution_id")
            or "Pending assignment"
        )

    def _build_queued_testcase_rows(run_record: dict[str, Any]) -> list[dict[str, Any]]:
        payload = run_record.get("payload") or {}
        test_cases = payload.get("test_cases") or []
        rows: list[dict[str, Any]] = []
        for index, test_case in enumerate(test_cases):
            if not isinstance(test_case, dict):
                continue

            testcase_name = str(
                test_case.get("name")
                or test_case.get("testcase_name")
                or f"Test Case {index + 1}"
            ).strip()
            testcase_id = str(test_case.get("testcase_id") or testcase_name).strip()
            iteration_token = test_case.get("dataset_row_index")
            if iteration_token is None:
                iteration_token = test_case.get("value_set_index")
            iteration_source = test_case.get("value_source") or test_case.get("executionMode") or "default"
            queue_item_key = (
                f"{run_record.get('run_id')}::{testcase_id}::"
                f"{iteration_source}:{iteration_token if iteration_token is not None else index}"
            )

            rows.append({
                "queue_item_key": queue_item_key,
                "run_id": run_record.get("run_id"),
                "testcase_name": testcase_name,
                "testcase_id": testcase_id,
                "suite_name": str(test_case.get("suite_type") or test_case.get("testsuitename") or "").strip() or None,
                "project_name": str(test_case.get("project_name") or test_case.get("projectname") or "").strip() or None,
                "module_name": str(test_case.get("module_name") or test_case.get("modulename") or "").strip() or None,
                "executor_type": str(payload.get("executor_type") or "").strip() or None,
                "agent_pool": str(run_record.get("agent_pool") or payload.get("agent_pool") or "").strip() or None,
                "assigned_agent": _derive_assigned_agent(run_record),
                "environment_profile": str(run_record.get("environment_profile") or payload.get("environment_profile") or "").strip() or None,
                "scheduled_for": _normalize_queue_datetime(run_record.get("scheduled_at")),
                "queued_at": _normalize_queue_datetime(run_record.get("queued_at") or run_record.get("submitted_at")),
                "started_at": _normalize_queue_datetime(run_record.get("started_at")),
                "completed_at": _normalize_queue_datetime(run_record.get("completed_at")),
                "queue_status": str(run_record.get("status") or "queued").strip() or "queued",
                "priority": str(run_record.get("priority") or "").strip() or None,
                "attempt_number": int(run_record.get("attempts") or 0),
                "max_attempts": int(run_record.get("max_attempts") or 1),
                "external_execution_id": run_record.get("external_execution_id"),
                "submitted_by": run_record.get("submitted_by"),
                "testrun_id": test_case.get("testrun_id"),
                "result_id": test_case.get("result_id"),
                "artifact_retention_days": int(run_record.get("artifact_retention_days") or 0) or None,
                "last_error": run_record.get("error"),
                "payload_json": _serialize_queue_payload({
                    "test_case": test_case,
                    "selected_suites": payload.get("selected_suites") or [],
                }),
            })
        return rows

    def _sync_queued_testcases(run_record: dict[str, Any]) -> None:
        run_id = str(run_record.get("run_id") or "").strip()
        if not run_id:
            return

        try:
            create_queued_testcases_table()
            rows = _build_queued_testcase_rows(run_record)
            if not rows:
                return

            conn = get_db_connection()
            cursor = conn.cursor()
            for row in rows:
                cursor.execute(
                    "SELECT COUNT(1) FROM [Queued testcases] WHERE queue_item_key = ?",
                    (row["queue_item_key"],),
                )
                exists = int((cursor.fetchone() or [0])[0] or 0) > 0

                if exists:
                    cursor.execute("""
                        UPDATE [Queued testcases]
                        SET run_id = ?,
                            testcase_name = ?,
                            testcase_id = ?,
                            suite_name = ?,
                            project_name = ?,
                            module_name = ?,
                            executor_type = ?,
                            agent_pool = ?,
                            assigned_agent = ?,
                            environment_profile = ?,
                            scheduled_for = ?,
                            queued_at = ?,
                            started_at = ?,
                            completed_at = ?,
                            queue_status = ?,
                            priority = ?,
                            attempt_number = ?,
                            max_attempts = ?,
                            external_execution_id = ?,
                            submitted_by = ?,
                            testrun_id = ?,
                            result_id = ?,
                            artifact_retention_days = ?,
                            last_error = ?,
                            payload_json = ?,
                            updated_at = GETUTCDATE()
                        WHERE queue_item_key = ?
                    """, (
                        row["run_id"],
                        row["testcase_name"],
                        row["testcase_id"],
                        row["suite_name"],
                        row["project_name"],
                        row["module_name"],
                        row["executor_type"],
                        row["agent_pool"],
                        row["assigned_agent"],
                        row["environment_profile"],
                        row["scheduled_for"],
                        row["queued_at"],
                        row["started_at"],
                        row["completed_at"],
                        row["queue_status"],
                        row["priority"],
                        row["attempt_number"],
                        row["max_attempts"],
                        row["external_execution_id"],
                        row["submitted_by"],
                        row["testrun_id"],
                        row["result_id"],
                        row["artifact_retention_days"],
                        row["last_error"],
                        row["payload_json"],
                        row["queue_item_key"],
                    ))
                else:
                    cursor.execute("""
                        INSERT INTO [Queued testcases] (
                            queue_item_key,
                            run_id,
                            testcase_name,
                            testcase_id,
                            suite_name,
                            project_name,
                            module_name,
                            executor_type,
                            agent_pool,
                            assigned_agent,
                            environment_profile,
                            scheduled_for,
                            queued_at,
                            started_at,
                            completed_at,
                            queue_status,
                            priority,
                            attempt_number,
                            max_attempts,
                            external_execution_id,
                            submitted_by,
                            testrun_id,
                            result_id,
                            artifact_retention_days,
                            last_error,
                            payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        row["queue_item_key"],
                        row["run_id"],
                        row["testcase_name"],
                        row["testcase_id"],
                        row["suite_name"],
                        row["project_name"],
                        row["module_name"],
                        row["executor_type"],
                        row["agent_pool"],
                        row["assigned_agent"],
                        row["environment_profile"],
                        row["scheduled_for"],
                        row["queued_at"],
                        row["started_at"],
                        row["completed_at"],
                        row["queue_status"],
                        row["priority"],
                        row["attempt_number"],
                        row["max_attempts"],
                        row["external_execution_id"],
                        row["submitted_by"],
                        row["testrun_id"],
                        row["result_id"],
                        row["artifact_retention_days"],
                        row["last_error"],
                        row["payload_json"],
                    ))

            conn.commit()
            conn.close()
            # Push run status update to all connected clients
            try:
                socketio.emit("execution_lab_update", {
                    "run_id": run_id,
                    "status": str(run_record.get("status") or ""),
                    "testcase_name": str(run_record.get("test_case_name") or run_record.get("testcase_name") or ""),
                })
            except Exception:
                pass
        except Exception as exc:
            print(f"[EXECUTION_LAB] Failed to sync queued testcases for {run_id}: {exc}")

    def _merge_selected_suites(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
        merged = list(existing)
        seen = {
            json.dumps(item, sort_keys=True, default=str)
            for item in merged
            if isinstance(item, dict)
        }
        for item in incoming or []:
            if not isinstance(item, dict):
                continue
            token = json.dumps(item, sort_keys=True, default=str)
            if token in seen:
                continue
            seen.add(token)
            merged.append(item)
        return merged

    def _parse_queued_payload(raw_payload: Any) -> dict[str, Any]:
        if not raw_payload:
            return {}
        if isinstance(raw_payload, dict):
            return raw_payload
        try:
            return json.loads(raw_payload)
        except Exception:
            return {}

    def _load_selected_queued_rows(queue_item_keys: list[str], actor) -> list[dict[str, Any]]:
        if not queue_item_keys:
            return []

        create_queued_testcases_table()
        placeholders = ", ".join("?" for _ in queue_item_keys)
        query = f"""
            SELECT
                id,
                queue_item_key,
                run_id,
                testcase_name,
                testcase_id,
                suite_name,
                project_name,
                module_name,
                executor_type,
                agent_pool,
                assigned_agent,
                environment_profile,
                scheduled_for,
                queued_at,
                started_at,
                completed_at,
                queue_status,
                priority,
                attempt_number,
                max_attempts,
                external_execution_id,
                submitted_by,
                testrun_id,
                result_id,
                artifact_retention_days,
                last_error,
                payload_json
            FROM [Queued testcases]
            WHERE queue_item_key IN ({placeholders})
        """
        params: list[Any] = list(queue_item_keys)
        if actor and not _is_admin(actor):
            query += " AND submitted_by = ?"
            params.append(actor.email)

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()

        records = []
        for row in rows:
            records.append({
                "id": row[0],
                "queue_item_key": row[1],
                "run_id": row[2],
                "testcase_name": row[3],
                "testcase_id": row[4],
                "suite_name": row[5],
                "project_name": row[6],
                "module_name": row[7],
                "executor_type": row[8] or "selenium",
                "agent_pool": row[9],
                "assigned_agent": row[10],
                "environment_profile": row[11],
                "scheduled_for": row[12],
                "queued_at": row[13],
                "started_at": row[14],
                "completed_at": row[15],
                "queue_status": row[16] or "queued",
                "priority": row[17] or "normal",
                "attempt_number": row[18] or 0,
                "max_attempts": row[19] or 1,
                "external_execution_id": row[20],
                "submitted_by": row[21],
                "testrun_id": row[22],
                "result_id": row[23],
                "artifact_retention_days": row[24] or 0,
                "last_error": row[25],
                "payload_json": row[26],
            })
        return records

    def _delete_queued_rows(queue_item_keys: list[str], actor) -> int:
        if not queue_item_keys:
            return 0

        create_queued_testcases_table()
        placeholders = ", ".join("?" for _ in queue_item_keys)
        query = f"DELETE FROM [Queued testcases] WHERE queue_item_key IN ({placeholders})"
        params: list[Any] = list(queue_item_keys)
        if actor and not _is_admin(actor):
            query += " AND submitted_by = ?"
            params.append(actor.email)

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        deleted_count = max(int(cursor.rowcount or 0), 0)
        conn.commit()
        conn.close()
        return deleted_count

    def _mark_selected_rows_started(queue_item_keys: list[str], execution_id: str) -> None:
        if not queue_item_keys:
            return
        placeholders = ", ".join("?" for _ in queue_item_keys)
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f"""
            UPDATE [Queued testcases]
            SET queue_status = 'running',
                external_execution_id = ?,
                assigned_agent = ?,
                started_at = COALESCE(started_at, GETUTCDATE()),
                completed_at = NULL,
                last_error = NULL,
                attempt_number = attempt_number + 1,
                updated_at = GETUTCDATE()
            WHERE queue_item_key IN ({placeholders})
        """, [execution_id, execution_id, *queue_item_keys])
        conn.commit()
        conn.close()

    def _finalize_selected_rows(
        queue_rows: list[dict[str, Any]],
        execution_id: str,
        final_record: dict[str, Any],
    ) -> None:
        if not queue_rows:
            return

        result_lookup: dict[tuple[str, str], dict[str, Any]] = {}
        for result in final_record.get("results", []) or []:
            if not isinstance(result, dict):
                continue
            testcase_id = str(result.get("testcase_id") or "").strip()
            testcase_name = str(result.get("testcase_name") or "").strip()
            if testcase_id or testcase_name:
                result_lookup[(testcase_id, testcase_name)] = result

        final_status = str(final_record.get("status") or "failed").strip().lower()
        conn = get_db_connection()
        cursor = conn.cursor()
        for row in queue_rows:
            matched = result_lookup.get((str(row.get("testcase_id") or "").strip(), str(row.get("testcase_name") or "").strip()), {})
            cursor.execute("""
                UPDATE [Queued testcases]
                SET queue_status = ?,
                    external_execution_id = ?,
                    assigned_agent = ?,
                    completed_at = GETUTCDATE(),
                    last_error = ?,
                    testrun_id = COALESCE(?, testrun_id),
                    result_id = COALESCE(?, result_id),
                    updated_at = GETUTCDATE()
                WHERE queue_item_key = ?
            """, (
                final_status,
                execution_id,
                execution_id,
                final_record.get("error"),
                matched.get("testrun_id"),
                matched.get("result_id"),
                row["queue_item_key"],
            ))
        conn.commit()
        conn.close()

    def _run_immediate_queue_execution(context: ServerExecutionContext, queue_rows: list[dict[str, Any]]) -> None:
        final_record = _run_server_execution_context(context)
        try:
            _finalize_selected_rows(queue_rows, context.execution_id, final_record)
        except Exception as exc:
            print(f"[EXECUTION_LAB] Failed to finalize immediate queued execution {context.execution_id}: {exc}")

    execution_orchestrator.configure_execution_lab(
        dispatcher=_dispatch_execution_lab_run,
        cancel_callback=_cancel_server_execution,
        sync_callback=_sync_queued_testcases,
    )

    def _is_admin(actor=None) -> bool:
        actor = actor or get_current_user()
        return bool(actor and actor.role == "Admin")

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route('/api/execution/lab/overview', methods=['GET'])
    @require_capability('test_lab')
    def execution_lab_overview():
        recent_limit = request.args.get('recent_limit', default=8, type=int)
        return jsonify(execution_orchestrator.overview(recent_limit=recent_limit)), 200

    @bp.route('/api/execution/lab/queued-testcases', methods=['GET'])
    @require_capability('test_lab')
    def list_execution_lab_queued_testcases():
        create_queued_testcases_table()
        actor = get_current_user()
        statuses = request.args.getlist('status')
        if not statuses:
            raw_statuses = request.args.get('status')
            if raw_statuses:
                statuses = [status.strip() for status in raw_statuses.split(',') if status.strip()]

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            query = """
                SELECT
                    id,
                    queue_item_key,
                    run_id,
                    testcase_name,
                    testcase_id,
                    suite_name,
                    project_name,
                    module_name,
                    executor_type,
                    agent_pool,
                    assigned_agent,
                    environment_profile,
                    scheduled_for,
                    queued_at,
                    started_at,
                    completed_at,
                    queue_status,
                    priority,
                    attempt_number,
                    max_attempts,
                    external_execution_id,
                    submitted_by,
                    testrun_id,
                    result_id,
                    artifact_retention_days,
                    last_error,
                    created_at,
                    updated_at
                FROM [Queued testcases]
            """
            params: list[Any] = []
            clauses: list[str] = []
            if actor and not _is_admin(actor):
                clauses.append("submitted_by = ?")
                params.append(actor.email)
            if statuses:
                placeholders = ", ".join("?" for _ in statuses)
                clauses.append(f"queue_status IN ({placeholders})")
                params.extend(statuses)
            if clauses:
                query += " WHERE " + " AND ".join(clauses)
            query += " ORDER BY COALESCE(scheduled_for, queued_at, created_at) DESC, testcase_name ASC"

            cursor.execute(query, params)
            rows = cursor.fetchall()
            conn.close()

            items = []
            counts: dict[str, int] = {}
            for row in rows:
                status = row[16] or 'queued'
                counts[status] = counts.get(status, 0) + 1
                items.append({
                    'id': row[0],
                    'queue_item_key': row[1],
                    'run_id': row[2],
                    'testcase_name': row[3],
                    'testcase_id': row[4] or '',
                    'suite_name': row[5] or '',
                    'project_name': row[6] or '',
                    'module_name': row[7] or '',
                    'executor_type': row[8] or 'selenium',
                    'agent_pool': row[9] or '',
                    'assigned_agent': row[10] or 'Pending assignment',
                    'environment_profile': row[11] or 'default',
                    'scheduled_for': format_timestamp(row[12]) if row[12] else '',
                    'queued_at': format_timestamp(row[13]) if row[13] else '',
                    'started_at': format_timestamp(row[14]) if row[14] else '',
                    'completed_at': format_timestamp(row[15]) if row[15] else '',
                    'queue_status': status,
                    'priority': row[17] or 'normal',
                    'attempt_number': row[18] or 0,
                    'max_attempts': row[19] or 1,
                    'external_execution_id': row[20] or '',
                    'submitted_by': row[21] or '',
                    'testrun_id': row[22] or '',
                    'result_id': row[23] or '',
                    'artifact_retention_days': row[24] or 0,
                    'last_error': row[25] or '',
                    'created_at': format_timestamp(row[26]) if row[26] else '',
                    'updated_at': format_timestamp(row[27]) if row[27] else '',
                })

            return jsonify({
                'items': items,
                'summary': {
                    'total': len(items),
                    'counts': counts,
                }
            }), 200
        except Exception as exc:
            return jsonify({'error': str(exc)}), 500

    @bp.route('/api/execution/lab/queued-testcases/execute-immediately', methods=['POST'])
    @require_capability('test_lab')
    def execute_queued_testcases_immediately():
        data = request.get_json() or {}
        queue_item_keys = [
            str(item).strip()
            for item in (data.get('queue_item_keys') or [])
            if str(item).strip()
        ]
        execution_mode = str(data.get('execution_mode') or 'sequential').strip().lower()
        if execution_mode not in {'sequential', 'parallel'}:
            return jsonify({'error': 'execution_mode must be sequential or parallel'}), 400

        actor = get_current_user()
        user_email = get_current_user_email()
        if not user_email:
            return jsonify({'error': 'Authentication required'}), 401
        if not queue_item_keys:
            return jsonify({'error': 'At least one queued testcase must be selected'}), 400

        try:
            selected_rows = _load_selected_queued_rows(queue_item_keys, actor)
            if not selected_rows:
                return jsonify({'error': 'No queued testcases found for execution'}), 404

            disallowed = {'running', 'dispatching', 'cancellation_requested'}
            active_conflicts = [row['queue_item_key'] for row in selected_rows if str(row.get('queue_status') or '').lower() in disallowed]
            if active_conflicts:
                return jsonify({'error': 'Some selected testcases are already running or being dispatched'}), 400

            pending_by_run: dict[str, list[dict[str, Any]]] = {}
            for row in selected_rows:
                run_status = str(row.get('queue_status') or '').lower()
                if run_status in {'scheduled', 'queued', 'retry_pending'} and row.get('run_id'):
                    pending_by_run.setdefault(str(row['run_id']), []).append({
                        'testcase_id': row.get('testcase_id'),
                        'testcase_name': row.get('testcase_name'),
                        'testrun_id': row.get('testrun_id'),
                        'result_id': row.get('result_id'),
                    })

            for run_id, references in pending_by_run.items():
                try:
                    execution_orchestrator.dequeue_testcases(
                        run_id,
                        references,
                        requested_by=user_email,
                        reason='Dequeued for immediate execution from Queued Lab',
                    )
                except KeyError:
                    print(f"[EXECUTION_LAB] Pending run {run_id} not found during immediate execution; continuing")

            grouped_rows: dict[str, dict[str, Any]] = {}
            for row in selected_rows:
                payload = _parse_queued_payload(row.get('payload_json'))
                test_case = payload.get('test_case') if isinstance(payload, dict) else None
                if not isinstance(test_case, dict):
                    test_case = {
                        'name': row.get('testcase_name'),
                        'testcase_id': row.get('testcase_id'),
                        'suite_type': row.get('suite_name'),
                        'testrun_id': row.get('testrun_id'),
                        'result_id': row.get('result_id'),
                        'project_name': row.get('project_name'),
                        'module_name': row.get('module_name'),
                        'environment_profile': row.get('environment_profile'),
                    }

                executor_type = str(row.get('executor_type') or 'selenium').strip().lower() or 'selenium'
                metadata = {
                    'execution_lab_run_id': str(row.get('run_id') or '').strip(),
                    'agent_pool': str(row.get('agent_pool') or '').strip(),
                    'environment_profile': str(row.get('environment_profile') or '').strip(),
                    'priority': str(row.get('priority') or '').strip(),
                    'scheduled_at': row.get('scheduled_for'),
                    'attempt_number': max(int(row.get('attempt_number') or 0), 0) + 1,
                    'max_attempts': max(int(row.get('max_attempts') or 1), 1),
                    'retry_of': (
                        str(row.get('run_id') or '').strip()
                        if str(row.get('queue_status') or '').lower() == 'retry_pending'
                        else ''
                    ),
                    'artifact_retention_days': int(row.get('artifact_retention_days') or 0),
                    'auto_cleanup_artifacts': True,
                }
                group_key = json.dumps({
                    'executor_type': executor_type,
                    **metadata,
                }, sort_keys=True, default=str)
                group = grouped_rows.setdefault(group_key, {
                    'executor_type': executor_type,
                    'metadata': metadata,
                    'queue_rows': [],
                    'queue_item_keys': [],
                    'test_cases': [],
                    'selected_suites': [],
                })
                group['queue_rows'].append(row)
                group['queue_item_keys'].append(row['queue_item_key'])
                group['test_cases'].append(test_case)
                group['selected_suites'] = _merge_selected_suites(
                    group['selected_suites'],
                    _coerce_selected_suites(payload.get('selected_suites') if isinstance(payload, dict) else []),
                )

            batches = []
            for group in grouped_rows.values():
                executor_type = group['executor_type']
                metadata = group['metadata']
                test_cases = _enrich_server_test_cases(group['test_cases'])
                payload = {
                    'test_cases': test_cases,
                    'selected_suites': group['selected_suites'],
                    'executor_type': executor_type,
                    'enable_isolation': True,
                    'enable_parallel': execution_mode == 'parallel',
                    'max_concurrent': len(test_cases) if execution_mode == 'parallel' else 1,
                    'enable_streaming': False,
                    'server_execution': True,
                    'total_iterations': len(test_cases),
                    'run_id': metadata['execution_lab_run_id'],
                    'agent_pool': metadata['agent_pool'],
                    'environment_profile': metadata['environment_profile'],
                    'priority': metadata['priority'],
                    'scheduled_at': metadata['scheduled_at'],
                    'attempt_number': metadata['attempt_number'],
                    'max_attempts': metadata['max_attempts'],
                    'retry_of': metadata['retry_of'],
                    'artifact_retention_days': metadata['artifact_retention_days'],
                    'auto_cleanup_artifacts': metadata['auto_cleanup_artifacts'],
                }
                context = _prepare_server_execution_context(payload, user_email)
                _mark_selected_rows_started(group['queue_item_keys'], context.execution_id)
                execution_thread = threading.Thread(
                    target=_run_immediate_queue_execution,
                    args=(context, group['queue_rows']),
                    daemon=True,
                )
                execution_thread.start()

                batch_response = _build_server_execution_response(context)
                batch_response['queue_item_keys'] = group['queue_item_keys']
                batch_response['execution_mode'] = execution_mode
                batches.append(batch_response)

            return jsonify({
                'success': True,
                'execution_mode': execution_mode,
                'batches': batches,
            }), 200
        except (KeyError, ValueError) as exc:
            return jsonify({'error': str(exc)}), 400
        except Exception as exc:
            print(f"[EXECUTION_LAB] Immediate execution failed: {exc}")
            return jsonify({'error': str(exc)}), 500

    @bp.route('/api/execution/lab/queued-testcases/<path:queue_item_key>', methods=['DELETE'])
    @require_capability('test_lab')
    def delete_execution_lab_queued_testcase(queue_item_key: str):
        actor = get_current_user()
        user_email = get_current_user_email()
        if not user_email:
            return jsonify({'error': 'Authentication required'}), 401

        normalized_key = unquote(queue_item_key or '').strip()
        if not normalized_key:
            return jsonify({'error': 'queue_item_key is required'}), 400

        try:
            selected_rows = _load_selected_queued_rows([normalized_key], actor)
            if not selected_rows:
                return jsonify({'error': 'Queued testcase not found'}), 404

            row = selected_rows[0]
            current_status = str(row.get('queue_status') or '').lower()
            if current_status in {'running', 'dispatching', 'cancellation_requested'}:
                return jsonify({'error': 'Queued testcase cannot be deleted while it is active'}), 400

            removed_from_run = False
            if current_status in {'scheduled', 'queued', 'retry_pending'} and row.get('run_id'):
                try:
                    execution_orchestrator.dequeue_testcases(
                        str(row['run_id']),
                        [{
                            'testcase_id': row.get('testcase_id'),
                            'testcase_name': row.get('testcase_name'),
                            'testrun_id': row.get('testrun_id'),
                            'result_id': row.get('result_id'),
                        }],
                        requested_by=user_email,
                        reason='Deleted from Queued Lab',
                    )
                    removed_from_run = True
                except KeyError:
                    print(
                        f"[EXECUTION_LAB] Pending run {row.get('run_id')} not found during queued delete; deleting DB row only"
                    )

            deleted_count = _delete_queued_rows([normalized_key], actor)
            if deleted_count <= 0:
                return jsonify({'error': 'Queued testcase could not be deleted'}), 404

            return jsonify({
                'success': True,
                'queue_item_key': normalized_key,
                'deleted_count': deleted_count,
                'run_id': row.get('run_id'),
                'removed_from_run': removed_from_run,
            }), 200
        except ValueError as exc:
            return jsonify({'error': str(exc)}), 400

    @bp.route('/api/execution/lab/runs', methods=['GET'])
    @require_capability('test_lab')
    def execution_lab_runs():
        limit = request.args.get('limit', default=25, type=int)
        statuses = request.args.getlist('status')
        if not statuses:
            raw_statuses = request.args.get('status')
            if raw_statuses:
                statuses = [status.strip() for status in raw_statuses.split(',') if status.strip()]
        return jsonify({
            'runs': execution_orchestrator.list(limit=limit, statuses=statuses or None)
        }), 200

    @bp.route('/api/execution/lab/runs', methods=['POST'])
    @require_capability('test_lab')
    def submit_execution_lab_run():
        data = request.get_json() or {}
        payload = dict(data)
        if payload.get('test_cases'):
            payload['test_cases'] = _enrich_server_test_cases(payload.get('test_cases') or [])
        user_email = get_current_user_email()
        if not user_email:
            return jsonify({'error': 'Authentication required'}), 401

        try:
            run = execution_orchestrator.start(
                payload=payload,
                user_email=user_email,
                priority=payload.get('priority', 'normal'),
                schedule_at=payload.get('scheduled_at'),
                agent_pool=payload.get('agent_pool'),
                environment_profile=payload.get('environment_profile'),
                retry_policy=payload.get('retry_policy') or {},
                artifact_policy=payload.get('artifact_policy') or {},
            )
            return jsonify({'success': True, 'run': run}), 201
        except ValueError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 400

    @bp.route('/api/execution/lab/runs/<run_id>', methods=['GET'])
    @require_capability('test_lab')
    def execution_lab_run_status(run_id):
        run = execution_orchestrator.status(run_id)
        if not run:
            return jsonify({'error': 'Execution lab run not found'}), 404
        return jsonify(run), 200

    @bp.route('/api/execution/lab/runs/<run_id>/cancel', methods=['POST'])
    @require_capability('test_lab')
    def cancel_execution_lab_run(run_id):
        user_email = get_current_user_email()
        reason = (request.get_json() or {}).get('reason')
        try:
            run = execution_orchestrator.cancel(run_id, requested_by=user_email, reason=reason)
            return jsonify({'success': True, 'run': run}), 200
        except KeyError:
            return jsonify({'success': False, 'error': 'Execution lab run not found'}), 404

    @bp.route('/api/execution/lab/runs/<run_id>/retry', methods=['POST'])
    @require_capability('test_lab')
    def retry_execution_lab_run(run_id):
        user_email = get_current_user_email()
        try:
            run = execution_orchestrator.retry(run_id, requested_by=user_email or 'system')
            return jsonify({'success': True, 'run': run}), 201
        except KeyError:
            return jsonify({'success': False, 'error': 'Execution lab run not found'}), 404

    @bp.route('/api/execution/lab/agent-pools', methods=['GET'])
    @require_capability('test_lab')
    def list_execution_lab_agent_pools():
        return jsonify({'agent_pools': execution_orchestrator.list_agent_pools()}), 200

    @bp.route('/api/execution/lab/agent-pools', methods=['POST'])
    @require_capability('test_lab')
    def upsert_execution_lab_agent_pool():
        try:
            pool = execution_orchestrator.upsert_agent_pool(request.get_json() or {})
            return jsonify({'success': True, 'agent_pool': pool}), 200
        except ValueError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 400

    @bp.route('/api/execution/lab/environment-profiles', methods=['GET'])
    @require_capability('test_lab')
    def list_execution_lab_environment_profiles():
        return jsonify({'environment_profiles': execution_orchestrator.list_environment_profiles()}), 200

    @bp.route('/api/execution/lab/environment-profiles', methods=['POST'])
    @require_capability('test_lab')
    def upsert_execution_lab_environment_profile():
        try:
            profile = execution_orchestrator.upsert_environment_profile(request.get_json() or {})
            return jsonify({'success': True, 'environment_profile': profile}), 200
        except ValueError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 400

    @bp.route('/api/execution/lab/artifacts/prune', methods=['POST'])
    @require_capability('test_lab')
    def prune_execution_lab_artifacts():
        return jsonify({'success': True, 'result': execution_orchestrator.prune_artifacts()}), 200

    @bp.route('/api/debug/vnc-counts', methods=['GET'])
    def debug_vnc_counts():
        """Debug endpoint to check current VNC execution counts"""
        try:
            counts = vnc_manager.get_user_execution_counts()
            return jsonify({
                'user_execution_counts': counts,
                'max_parallel_executions': 10
            }), 200
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/debug/reset-vnc-count/<email>', methods=['POST'])
    def debug_reset_vnc_count(email):
        """Debug endpoint to reset VNC execution count for a user"""
        try:
            success = vnc_manager.reset_user_execution_count(email)
            return jsonify({
                'success': success,
                'message': f'Reset execution count for {email}' if success else f'No count found for {email}'
            }), 200
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/vnc/autoconnect/<session_id>', methods=['GET'])
    def serve_vnc_autoconnect(session_id):
        """Serve VNC auto-connect HTML files via HTTP"""
        try:
            # Find the auto-connect file for this session
            autoconnect_file = f"/tmp/vnc_autoconnect_{session_id}.html"
            
            if not os.path.exists(autoconnect_file):
                # Try to find by partial session ID
                import glob
                pattern = f"/tmp/vnc_autoconnect_*{session_id}*.html"
                matches = glob.glob(pattern)
                if matches:
                    autoconnect_file = matches[0]
                else:
                    return jsonify({'error': 'VNC auto-connect file not found'}), 404
            
            # Read the HTML file content
            with open(autoconnect_file, 'r') as f:
                html_content = f.read()
            
            return Response(html_content, mimetype='text/html')
            
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/vnc/custom/<session_id>', methods=['GET'])
    def serve_vnc_custom(session_id):
        """Serve custom VNC HTML files that prevent DOM errors via HTTP"""
        try:
            # Find the custom VNC file for this session
            custom_file = f"/tmp/vnc_custom_{session_id}.html"
            
            if not os.path.exists(custom_file):
                # Try to find by partial session ID
                import glob
                pattern = f"/tmp/vnc_custom_*{session_id}*.html"
                matches = glob.glob(pattern)
                if matches:
                    custom_file = matches[0]
                else:
                    return jsonify({'error': 'VNC custom file not found'}), 404
            
            # Read the HTML file content
            with open(custom_file, 'r') as f:
                html_content = f.read()
            
            return Response(html_content, mimetype='text/html')
            
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/vnc/helper/<session_id>', methods=['GET'])
    def serve_vnc_helper(session_id):
        """Serve VNC helper HTML files via HTTP"""
        try:
            # Find the helper file for this session
            helper_file = f"/tmp/vnc_helper_{session_id}.html"
            
            if not os.path.exists(helper_file):
                # Try to find by partial session ID
                import glob
                pattern = f"/tmp/vnc_helper_*{session_id}*.html"
                matches = glob.glob(pattern)
                if matches:
                    helper_file = matches[0]
                else:
                    return jsonify({'error': 'VNC helper file not found'}), 404
            
            # Read the HTML file content
            with open(helper_file, 'r') as f:
                html_content = f.read()
            
            return Response(html_content, mimetype='text/html')
            
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/vnc/viewer/<novnc_port>', methods=['GET'])
    def serve_vnc_viewer(novnc_port):
        """Serve noVNC viewer with explicit WebSocket configuration to avoid port mismatch"""
        try:
            novnc_port = int(novnc_port)
            
            vnc_html = f'''<!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>noVNC</title>
        <style>
            body {{ margin:0; padding:0; background:#1a1a1a; overflow:hidden; }}
            #canvas {{ display:block; width:100%; height:100vh; }}
            #status {{ position:fixed; top:10px; left:10px; background:rgba(0,0,0,0.8); color:#0f0; padding:10px; border-radius:5px; font-family:monospace; z-index:1000; }}
        </style>
    </head>
    <body>
        <canvas id="canvas"></canvas>
        <div id="status">Loading noVNC libraries...</div>
        
        <script>
            // Dynamically load noVNC scripts from the same host/port
            (function() {{
                var browserHost = window.location.hostname;
                var vncPort = {novnc_port};
                var scriptBase = 'http://' + browserHost + ':' + vncPort;
                
                // Load scripts sequentially
                var scripts = [
                    '/vendor/reconnect.js',
                    '/vendor/eventtarget.js',
                    '/vendor/base64.js',
                    '/core/util.js',
                    '/core/websock.js',
                    '/core/des.js',
                    '/core/rfb.js'
                ];
                
                var loadedCount = 0;
                var status = document.getElementById('status');
                
                function loadNextScript() {{
                    if (loadedCount >= scripts.length) {{
                        initializeVNC();
                        return;
                    }}
                    
                    var script = document.createElement('script');
                    script.src = scriptBase + scripts[loadedCount];
                    script.onload = function() {{
                        loadedCount++;
                        loadNextScript();
                    }};
                    script.onerror = function() {{
                        status.textContent = '? Failed to load ' + scripts[loadedCount];
                        status.style.color = '#ff0000';
                        console.error('[VNC] Failed to load:', scripts[loadedCount]);
                    }};
                    document.head.appendChild(script);
                }}
                
                function initializeVNC() {{
                    status.textContent = 'Connecting to VNC...';
                    status.style.color = '#0f0';
                    
                    var wsProtocol = (window.location.protocol === 'https:') ? 'wss' : 'ws';
                    var wsHost = window.location.hostname;
                    var wsPort = {novnc_port};
                    var wsPath = '/websockify';
                    var wsUrl = wsProtocol + '://' + wsHost + ':' + wsPort + wsPath;
                    
                    console.log('[VNC] WebSocket Configuration:');
                    console.log('[VNC]   URL: ' + wsUrl);
                    console.log('[VNC]   Host: ' + wsHost + ':' + wsPort);
                    console.log('[VNC]   Protocol: ' + wsProtocol);
                    
                    var canvas = document.getElementById('canvas');
                    
                    try {{
                        var rfb = new RFB(canvas, wsUrl, {{ shared: true }});
                        
                        rfb.addEventListener('connect', function() {{
                            status.textContent = '? Connected to VNC';
                            status.style.color = '#00ff00';
                            console.log('[VNC] Connected successfully');
                        }});
                        
                        rfb.addEventListener('disconnect', function() {{
                            status.textContent = '? Disconnected';
                            status.style.color = '#ff0000';
                            console.log('[VNC] Disconnected');
                        }});
                        
                        rfb.addEventListener('error', function(e) {{
                            status.textContent = '? Error: ' + (e.detail.message || e.detail);
                            status.style.color = '#ff0000';
                            console.error('[VNC] Error:', e.detail);
                        }});
                        
                    }} catch(e) {{
                        status.textContent = '? Init Error: ' + e.message;
                        status.style.color = '#ff0000';
                        console.error('[VNC] Failed to initialize RFB:', e);
                    }}
                }}
                
                // Start loading scripts
                loadNextScript();
            }})();
        </script>
    </body>
    </html>'''
            
            return Response(vnc_html, mimetype='text/html')
            
        except Exception as e:
            print(f"[VNC_VIEWER_ERROR] {e}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/vnc/health/<novnc_port>', methods=['GET'])
    def check_vnc_health(novnc_port):
        """Check if VNC server is ready and accepting connections"""
        try:
            import socket
            
            novnc_port = int(novnc_port)
            server_host = settings.vnc_server_host
            
            http_ok = False
            websocket_ok = False
            
            try:
                response = requests.get(
                    f'http://{server_host}:{novnc_port}/vnc.html',
                    timeout=5
                )
                http_ok = response.status_code == 200
                print(f"[VNC_HEALTH] HTTP check on port {novnc_port}: {response.status_code}")
            except Exception as e:
                print(f"[VNC_HEALTH] HTTP check failed on port {novnc_port}: {e}")
            
            try:
                sock = socket.create_connection(
                    (server_host, novnc_port),
                    timeout=5
                )
                sock.close()
                websocket_ok = True
                print(f"[VNC_HEALTH] WebSocket check on port {novnc_port}: OK")
            except Exception as e:
                print(f"[VNC_HEALTH] WebSocket check failed on port {novnc_port}: {e}")
            
            is_ready = http_ok and websocket_ok
            
            return jsonify({
                'ready': is_ready,
                'http_accessible': http_ok,
                'websocket_accessible': websocket_ok,
                'novnc_port': novnc_port,
                'server_host': server_host
            }), 200 if is_ready else 503
            
        except Exception as e:
            print(f"[VNC_HEALTH_ERROR] {e}")
            return jsonify({'error': str(e), 'ready': False}), 500
    
    
    @bp.route('/api/vnc/status/<user_email>', methods=['GET'])
    def get_vnc_status(user_email):
        """Get VNC session status for a specific user"""
        try:
            user_email = unquote(user_email)
            print(f"[VNC_STATUS] Getting VNC status for user: {user_email}")
            
            from vnc_lifecycle_manager import vnc_lifecycle_manager
            
            status = vnc_lifecycle_manager.get_user_vnc_status(user_email)
            
            return jsonify(status), 200
            
        except Exception as e:
            print(f"[VNC_STATUS_ERROR] {e}")
            return jsonify({'error': str(e), 'has_active_session': False}), 500
    
    
    @bp.route('/api/vnc/cleanup/<user_email>', methods=['POST'])
    def cleanup_vnc_for_user(user_email):
        """Kill/cleanup all VNC sessions/ports for a specific user."""
        try:
            user_email = unquote(user_email)
            print(f"[VNC_CLEANUP] Cleanup request for user: {user_email}")
    
            from vnc_lifecycle_manager import vnc_lifecycle_manager
    
            cleanup_result = vnc_lifecycle_manager.cleanup_all_user_sessions(user_email)
            success = cleanup_result.get('success', False)
    
            if success:
                sessions_terminated = cleanup_result.get('sessions_terminated', 0)
                ports_cleaned = cleanup_result.get('ports_cleaned', [])
                print(f"[VNC_CLEANUP] Successfully cleaned up VNC for {user_email}. sessions={sessions_terminated}, ports={ports_cleaned}")
                return jsonify({
                    'success': True,
                    'message': cleanup_result.get('message', f'VNC sessions terminated for {user_email}'),
                    'user_email': user_email,
                    'sessions_terminated': sessions_terminated,
                    'ports_cleaned': ports_cleaned
                }), 200
    
            print(f"[VNC_CLEANUP] No active session found for {user_email}")
            return jsonify({
                'success': False,
                'message': cleanup_result.get('message', f'No active VNC session found for {user_email}'),
                'user_email': user_email,
                'sessions_terminated': cleanup_result.get('sessions_terminated', 0),
                'ports_cleaned': cleanup_result.get('ports_cleaned', [])
            }), 404
    
        except Exception as e:
            print(f"[VNC_CLEANUP_ERROR] {e}")
            return jsonify({'error': str(e), 'success': False}), 500
    

    @bp.route('/api/playwright/execute/<testcase_name>', methods=['POST'])
    def execute_testcase_playwright(testcase_name):
        """Execute a test case specifically using Playwright executor"""
        try:
            print(f"[PLAYWRIGHT] Starting Playwright test execution for: {testcase_name}")
    
            # Handle requests with or without JSON body
            request_data = None
            try:
                request_data = request.get_json()
                print(f"[PLAYWRIGHT] Request data: {request_data}")
            except Exception as e:
                print(f"[PLAYWRIGHT] No JSON body in request (this is OK): {e}")
                request_data = {}
    
            # Force executor type to playwright and server execution mode
            if not request_data:
                request_data = {}
            request_data['executor_type'] = 'playwright'
            request_data['server_execution'] = True
    
            # Use the existing execution logic
            return execute_single_testcase(testcase_name, request_data)
    
        except Exception as e:
            print(f"[ERROR] Playwright test execution failed: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e),
                'testcase_name': testcase_name,
                'executor_type': 'playwright'
            }), 500
    
    @bp.route('/api/selenium/execute/<testcase_name>', methods=['POST'])
    def execute_testcase_selenium(testcase_name):
        """Execute a test case specifically using Selenium executor"""
        try:
            print(f"[SELENIUM] Starting Selenium test execution for: {testcase_name}")
            
            # Handle requests with or without JSON body
            request_data = None
            try:
                request_data = request.get_json()
                print(f"[SELENIUM] Request data: {request_data}")
            except Exception as e:
                print(f"[SELENIUM] No JSON body in request (this is OK): {e}")
                request_data = {}
            
            # Force executor type to selenium
            if not request_data:
                request_data = {}
            request_data['executor_type'] = 'selenium'
            
            # Use the existing execution logic
            return execute_single_testcase(testcase_name, request_data)
            
        except Exception as e:
            print(f"[ERROR] Selenium test execution failed: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False, 
                'error': str(e),
                'testcase_name': testcase_name,
                'executor_type': 'selenium'
            }), 500
    
    
    @bp.route('/api/cypress/execute/<testcase_name>', methods=['POST'])
    def execute_testcase_cypress(testcase_name):
        """Execute a test case specifically using Cypress executor"""
        try:
            print(f"[CYPRESS] Starting Cypress test execution for: {testcase_name}")
    
            # Handle requests with or without JSON body
            request_data = None
            try:
                request_data = request.get_json()
                print(f"[CYPRESS] Request data: {request_data}")
            except Exception as e:
                print(f"[CYPRESS] No JSON body in request (this is OK): {e}")
                request_data = {}
    
            # Force executor type to cypress
            if not request_data:
                request_data = {}
            request_data['executor_type'] = 'cypress'
            request_data['server_execution'] = True
    
            # Use the existing execution logic
            return execute_single_testcase(testcase_name, request_data)
    
        except Exception as e:
            print(f"[ERROR] Cypress test execution failed: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e),
                'testcase_name': testcase_name,
                'executor_type': 'cypress'
            }), 500
    
    @bp.route('/api/executors/available', methods=['GET'])
    def get_available_executors():
        """Get list of available test executors"""
        try:
            executors = execution_orchestrator.available_executors()
            return jsonify({
                'success': True,
                'executors': executors,
                'default_executor': 'selenium'
            })
            
        except Exception as e:
            print(f"[ERROR] Error getting available executors: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/executors/test-connection', methods=['POST'])
    def test_executor_connection():
        """Test connection to a specific executor"""
        try:
            data = request.get_json()
            executor_type = data.get('executor_type', 'selenium').lower()
    
            print(f"[TEST_CONNECTION] Testing {executor_type} executor connection...")
    
            if executor_type == 'playwright':
                try:
                    from execution.executors import PlaywrightTestExecutor
                    executor = PlaywrightTestExecutor()
    
                    # Test browser launch
                    success = executor.launch_browser()
                    if success:
                        executor.close_browser()
                        return jsonify({
                            'success': True,
                            'executor_type': 'playwright',
                            'message': 'Playwright executor connection successful',
                            'browser_info': 'Chromium browser launched and closed successfully'
                        })
                    else:
                        return jsonify({
                            'success': False,
                            'executor_type': 'playwright',
                            'error': 'Failed to launch Playwright browser'
                        }), 500
    
                except Exception as e:
                    return jsonify({
                        'success': False,
                        'executor_type': 'playwright',
                        'error': f'Playwright executor error: {str(e)}'
                    }), 500
    
            elif executor_type == 'selenium':
                try:
                    from execution.executors import SeleniumTestExecutor
                    executor = SeleniumTestExecutor()
    
                    # Test browser launch
                    success = executor.launch_browser()
                    if success:
                        executor.close_browser()
                        return jsonify({
                            'success': True,
                            'executor_type': 'selenium',
                            'message': 'Selenium executor connection successful',
                            'browser_info': 'Chrome browser launched and closed successfully'
                        })
                    else:
                        return jsonify({
                            'success': False,
                            'executor_type': 'selenium',
                            'error': 'Failed to launch Selenium browser'
                        }), 500
    
                except Exception as e:
                    return jsonify({
                        'success': False,
                        'executor_type': 'selenium',
                        'error': f'Selenium executor error: {str(e)}'
                    }), 500
            elif executor_type == 'cypress':
                try:
                    # Quick check: ensure Cypress CLI is available via npx
                    cmd = ["npx", "cypress", "--version"]
                    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    
                    if proc.returncode == 0:
                        return jsonify({
                            'success': True,
                            'executor_type': 'cypress',
                            'message': 'Cypress CLI available via npx',
                            'browser_info': proc.stdout.strip()
                        })
                    else:
                        return jsonify({
                            'success': False,
                            'executor_type': 'cypress',
                            'error': f'Cypress CLI returned non-zero status: {proc.stderr or proc.stdout}'
                        }), 500
    
                except Exception as e:
                    return jsonify({
                        'success': False,
                        'executor_type': 'cypress',
                        'error': f'Cypress executor error: {str(e)}'
                    }), 500
            elif executor_type == 'extreme':
                try:
                    from execution.extreme import ExtremeTestExecutor
                    executor = ExtremeTestExecutor()
                    health = executor.health_check()
                    return jsonify({
                        'success': True,
                        'executor_type': 'extreme',
                        'message': 'EXtreme executor health check successful',
                        'browser_info': health.get('note'),
                        'capabilities': health,
                    })
                except Exception as e:
                    return jsonify({
                        'success': False,
                        'executor_type': 'extreme',
                        'error': f'EXtreme executor error: {str(e)}'
                    }), 500
            else:
                return jsonify({
                    'success': False,
                    'error': f'Unknown executor type: {executor_type}'
                }), 400
    
        except Exception as e:
            print(f"[ERROR] Error testing executor connection: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/execute/server', methods=['POST'])
    def execute_server():
        """Execute tests on server with optional live streaming"""
        try:
            print("[SERVER_EXECUTE] Starting server execution...")
            data = request.get_json() or {}
            user_email = get_current_user_email()

            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
            context = _prepare_server_execution_context(data, user_email)

            execution_thread = threading.Thread(
                target=_run_server_execution_context,
                args=(context,),
                daemon=True,
            )
            execution_thread.start()

            return jsonify(_build_server_execution_response(context)), 200
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        except Exception as e:
            print(f"[SERVER_EXECUTE_ERROR] {e}")
            traceback.print_exc()
            return jsonify({
                "success": False,
                "error": str(e)
            }), 500
    
    
    @bp.route('/api/execute/server/status/<execution_id>', methods=['GET'])
    def get_execute_server_status(execution_id):
        """Get status for a server execution started via /api/execute/server"""
        try:
            current_user_email = get_current_user_email()
            if not current_user_email:
                return jsonify({'error': 'Authentication required'}), 401

            execution_data = execution_results.get(execution_id)
            if not execution_data:
                return jsonify({'error': 'Execution not found'}), 404
    
            owner_email = execution_data.get('user_email')
            if owner_email and owner_email != current_user_email:
                return jsonify({'error': 'Not authorized to view this execution'}), 403
    
            return jsonify({
                'success': True,
                'execution_id': execution_id,
                'status': execution_data.get('status', 'unknown'),
                'started_at': execution_data.get('started_at'),
                'completed_at': execution_data.get('completed_at'),
                'executor_type': execution_data.get('executor_type'),
                'test_cases_count': execution_data.get('test_cases_count', 0),
                'summary': execution_data.get('summary', {}),
                'results': execution_data.get('results', []),
                'error': execution_data.get('error'),
                'cancel_requested': execution_data.get('cancel_requested', False),
                'cancel_reason': execution_data.get('cancel_reason'),
            }), 200
        except Exception as e:
            print(f"[SERVER_EXECUTE_STATUS_ERROR] {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/api/execute/server/cancel/<execution_id>', methods=['POST'])
    def cancel_execute_server(execution_id):
        try:
            execution_data = execution_results.get(execution_id)
            if not execution_data:
                return jsonify({'error': 'Execution not found'}), 404

            owner_email = execution_data.get('user_email')
            current_user_email = get_current_user_email()
            if owner_email and owner_email != current_user_email and not _is_admin():
                return jsonify({'error': 'Not authorized to cancel this execution'}), 403

            cancelled = _cancel_server_execution(
                execution_id,
                (request.get_json() or {}).get('reason'),
            )
            if not cancelled:
                return jsonify({'error': 'Execution cannot be cancelled'}), 409

            return jsonify({'success': True, 'execution_id': execution_id}), 200
        except Exception as e:
            print(f"[SERVER_EXECUTE_CANCEL_ERROR] {e}")
            return jsonify({'error': str(e)}), 500

    
    # Test Execution API - This will integrate with both Selenium and Playwright
    @bp.route('/api/execute/<testcase_name>', methods=['POST'])
    def execute_testcase(testcase_name):
        try:
            print(f"[ROCKET] Starting test execution for: {testcase_name}")
            print(f"[REQUEST] Request method: {request.method}")
    
            # Handle requests with or without JSON body
            request_data = None
            try:
                request_data = request.get_json()
                print(f"[REQUEST] Request data: {request_data}")
            except Exception as e:
                print(f"[REQUEST] No JSON body in request (this is OK): {e}")
                request_data = {}
    
            # Extract user information from JWT
            user_email = get_current_user_email()
            print(f"[USER_TRACKING] User email from JWT: {user_email}")
    
            # Add user information to request data
            if request_data is None:
                request_data = {}
            request_data['user_email'] = user_email
    
            # Check if multiple suites are requested
            suite_types = request_data.get('suite_types', []) if request_data else []
            single_suite_type = request_data.get('suite_type') if request_data else None
    
            # If multiple suites are specified, execute for each suite
            if suite_types and len(suite_types) > 1:
                print(f"[MULTI_SUITE] Executing test case for multiple suites: {suite_types}")
    
                all_results = []
                overall_success = True
    
                for suite_type in suite_types:
                    print(f"[MULTI_SUITE] Executing for suite: {suite_type}")
    
                    # Create a modified request data for this specific suite
                    suite_request_data = request_data.copy() if request_data else {}
                    suite_request_data['suite_type'] = suite_type
                    suite_request_data['suite_types'] = [suite_type]  # Single suite for this execution
    
                    # Execute the test case for this specific suite
                    try:
                        result = execute_single_testcase(testcase_name, suite_request_data)
                        all_results.append({
                            'suite_type': suite_type,
                            'result': result,
                            'success': result.get('success', False)
                        })
    
                        if not result.get('success', False):
                            overall_success = False
    
                    except Exception as e:
                        print(f"[MULTI_SUITE] Error executing for suite {suite_type}: {str(e)}")
                        all_results.append({
                            'suite_type': suite_type,
                            'result': {'success': False, 'error': str(e)},
                            'success': False
                        })
                        overall_success = False
    
                return jsonify({
                   'success': overall_success,
                     'multi_suite_execution': True,
                     'suite_results': all_results,
                     'total_suites': len(suite_types),
                     'successful_suites': sum(1 for r in all_results if r['success']),
                     'testcase_name': testcase_name
                })
    
            else:
                # Single suite execution (existing logic)
                return execute_single_testcase(testcase_name, request_data)
        except Exception as e:
            print(f"[ERROR] Test execution failed: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False, 
                'error': str(e),
                'testcase_name': testcase_name
            }), 500
    
    def execute_single_testcase(testcase_name, request_data=None):
        """Execute a single test case for a single suite"""
        try:
            print(f"[SINGLE_SUITE] Executing test case: {testcase_name}")
            if request_data:
                print(f"[SINGLE_SUITE] Request data: {request_data}")
    
            # Extract user information for tracking
            user_email = None
            if request_data and 'user_email' in request_data:
                user_email = request_data['user_email']
            else:
                user_email = get_current_user_email()

            print(f"[SINGLE_SUITE] User email for tracking: {user_email}")

            vnc_session = None
            
            # Load test steps from database
            conn = get_db_connection()
            cursor = conn.cursor()
            actor = get_current_user()
    
            # Get project and module info for the testcase to generate correct table name.
            # Prefer testcase_id when provided to avoid name-collision issues.
            requested_testcase_id = None
            if request_data:
                requested_testcase_id = request_data.get('testcase_id')
                if requested_testcase_id is None:
                    requested_testcase_id = request_data.get('testcaseId')
            try:
                requested_testcase_id = int(requested_testcase_id) if requested_testcase_id is not None else None
            except (TypeError, ValueError):
                requested_testcase_id = None

            metadata_query = """
                SELECT tc.id,
                       COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                       COALESCE(m.module_name, 'Unknown') as module_name
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE 1=1
            """
            metadata_params = []
            if requested_testcase_id is not None:
                metadata_query += " AND tc.id = ?"
                metadata_params.append(requested_testcase_id)
            else:
                metadata_query += " AND tc.name = ?"
                metadata_params.append(testcase_name)
            actor_email = _get_actor_email(actor)
            if not _is_admin(actor):
                metadata_query += " AND tc.owner_email = ?"
                metadata_params.append(actor_email or "")
            cursor.execute(metadata_query, metadata_params)

            metadata = cursor.fetchone()
            if not metadata:
                conn.close()
                return {
                    'success': False,
                    'error': 'Test case not found or not accessible.',
                    'testcase_name': testcase_name
                }

            resolved_testcase_id = metadata[0]
            project_name = metadata[1]
            module_name = metadata[2]
            table_name = generate_unique_table_name(project_name, module_name, testcase_name)
    
            print(f"[SEARCH] Looking for test steps in table: {table_name}")

            test_steps = []
            execution_mode = str(request_data.get('execution_mode') or request_data.get('executionMode') or '').lower() if request_data else ''
            dataset_row_index = request_data.get('dataset_row_index') if request_data else None
            if dataset_row_index is None and request_data:
                dataset_row_index = request_data.get('datasetRowIndex')

            if execution_mode == 'with_dataset' and dataset_row_index is not None:
                try:
                    dataset_execution = design_service.compile_testcase_dataset_iteration(
                        conn,
                        testcase_id=int(resolved_testcase_id),
                        row_index=int(dataset_row_index),
                        actor_email=actor_email or "",
                        is_admin=_is_admin(actor),
                    )
                    if dataset_execution.get('found'):
                        test_steps = dataset_execution.get('compiled_steps') or []
                        print(
                            f"[DATASET_EXEC] Using reusable dataset row {dataset_row_index} "
                            f"for {testcase_name}: {len(test_steps)} compiled steps"
                        )
                except Exception as dataset_error:
                    print(f"[DATASET_EXEC] Failed to compile reusable dataset steps for {testcase_name}: {dataset_error}")
                    traceback.print_exc()

            # Prefer reusable compositions as first-class execution source.
            with_values = bool(request_data.get('with_values', False)) if request_data else False
            if not test_steps and not with_values and execution_mode not in {'raw', 'with_value'}:
                try:
                    composition_execution = design_service.compile_testcase_composition_for_execution(
                        conn,
                        testcase_id=int(resolved_testcase_id),
                        actor_email=actor_email or "",
                        is_admin=_is_admin(actor),
                    )
                    if composition_execution.get('found'):
                        test_steps = composition_execution.get('compiled_steps') or []
                        print(
                            f"[COMPOSITION_EXEC] Using reusable composition for {testcase_name}: {len(test_steps)} compiled steps"
                        )
                except Exception as composition_error:
                    print(
                        f"[COMPOSITION_EXEC] Failed to compile reusable composition steps for {testcase_name}: {composition_error}"
                    )
                    traceback.print_exc()

            if not test_steps:
                test_steps = fetch_teststeps_for_testcase(cursor, int(resolved_testcase_id))
                if not test_steps:
                    legacy_steps = fetch_legacy_teststeps_table(cursor, table_name)
                    if not legacy_steps:
                        conn.close()
                        print(f"[ERROR] No test steps found in TestSteps or legacy table '{table_name}'")
                        return {
                            'success': False,
                            'error': f'No test steps found for "{testcase_name}".',
                            'testcase_name': testcase_name
                        }
                    test_steps = [
                        {
                            'tc_id': step.get('tc_id'),
                            'step_no': step.get('step_no'),
                            'test_step_description': step.get('test_step_description'),
                            'element_name': step.get('element_name'),
                            'action_type': step.get('action_type'),
                            'xpath': step.get('xpath'),
                            'values': step.get('values'),
                        }
                        for step in legacy_steps
                    ]
    
            cursor.close()  # Close cursor before closing connection
            conn.close()
            
            if not test_steps:
               return {'success': False, 'error': 'No test steps found', 'testcase_name': testcase_name}
            
            print(f"[INFO] Found {len(test_steps)} test steps")
            
            # Check if this is a WITH_VALUES execution and fetch Excel data
            with_values = request_data.get('with_values', False) if request_data else False
            value_set_index = request_data.get('value_set_index') if request_data else None
            
            print(f"[WITH_VALUES] Execution mode: with_values={with_values}, value_set_index={value_set_index}")
            
            if with_values and value_set_index is not None:
                print(f"[EXCEL_FETCH] Attempting to fetch Excel data for test case: {testcase_name}")
                try:
                    try:
                        value_set_index = int(value_set_index)
                    except Exception:
                        print(f"[EXCEL_FETCH] ERROR: Invalid value_set_index '{value_set_index}'")
                        value_set_index = None
    
                    if value_set_index is None:
                        raise ValueError("value_set_index is not a valid integer")
    
                    # Get mapped Excel details from ExcelMapping first (source of truth),
                    # then fallback to legacy columns on TestCases.
                    conn_excel = get_db_connection()
                    cursor_excel = conn_excel.cursor()
                    excel_mapping_query = """
                        SELECT TOP 1 v.original_name, em.sheet_name
                        FROM [dbo].[ExcelMapping] em
                        LEFT JOIN [dbo].[Values] v ON v.id = em.excel_file_id
                        WHERE em.testcase_id = ?
                    """
                    excel_mapping_params = [resolved_testcase_id]
                    actor_email = _get_actor_email(actor)
                    if not _is_admin(actor):
                        excel_mapping_query += " AND EXISTS (SELECT 1 FROM [dbo].[TestCases] tc WHERE tc.id = em.testcase_id AND tc.owner_email = ?)"
                        excel_mapping_params.append(actor_email or "")
                    cursor_excel.execute(excel_mapping_query, excel_mapping_params)
                    result = cursor_excel.fetchone()
                    if not result or not result[0]:
                        excel_mapping_fallback_query = """
                            SELECT TOP 1 v.original_name, em.sheet_name
                            FROM [dbo].[ExcelMapping] em
                            INNER JOIN [dbo].[TestCases] tc ON tc.id = em.testcase_id
                            LEFT JOIN [dbo].[Values] v ON v.id = em.excel_file_id
                            WHERE LOWER(tc.name) = LOWER(?)
                        """
                        excel_mapping_fallback_params = [testcase_name]
                        if not _is_admin(actor):
                            excel_mapping_fallback_query += " AND tc.owner_email = ?"
                            excel_mapping_fallback_params.append(actor_email or "")
                        cursor_excel.execute(excel_mapping_fallback_query, excel_mapping_fallback_params)
                        result = cursor_excel.fetchone()
                    if not result or not result[0]:
                        cursor_excel.execute("""
                            SELECT mapped_excel_file_name, mapped_excel_sheet_name
                            FROM [dbo].[TestCases]
                            WHERE id = ?
                        """, (resolved_testcase_id,))
                        result = cursor_excel.fetchone()
                    if not result or not result[0]:
                        cursor_excel.execute("""
                            SELECT mapped_excel_file_name, mapped_excel_sheet_name
                            FROM [dbo].[TestCases]
                            WHERE LOWER(name) = LOWER(?)
                        """, (testcase_name,))
                        result = cursor_excel.fetchone()
                    mapped_excel_name = result[0] if result and result[0] else None
                    mapped_sheet_name = result[1] if result and len(result) > 1 and result[1] else None
                    cursor_excel.close()
                    conn_excel.close()
                    
                    if not mapped_excel_name:
                        print(f"[EXCEL_FETCH] WARNING: No Excel file mapped for test case: {testcase_name}")
                    else:
                        print(f"[EXCEL_FETCH] Found mapped Excel file: {mapped_excel_name}")
                        
                        # Try to find and read the Excel file
                        conn_file = get_db_connection()
                        cursor_file = conn_file.cursor()
                        fallback_sheet_name = None
                        cursor_file.execute("""
                            SELECT TOP 1 file_path
                            FROM [Values]
                            WHERE original_name = ? AND status = 'Active'
                            ORDER BY id DESC
                        """, (mapped_excel_name,))
                        file_result = cursor_file.fetchone()
                        if not file_result:
                            cursor_file.execute("""
                                SELECT TOP 1 file_path
                                FROM [Values]
                                WHERE LOWER(original_name) = LOWER(?) AND status = 'Active'
                                ORDER BY id DESC
                            """, (mapped_excel_name,))
                            file_result = cursor_file.fetchone()
                        # Fallback: mapped value might be a sheet name instead of file name
                        if not file_result:
                            cursor_file.execute("""
                                SELECT TOP 1 file_path, original_name
                                FROM [Values]
                                WHERE status = 'Active'
                                ORDER BY id DESC
                            """)
                            latest_file = cursor_file.fetchone()
                            if latest_file and latest_file[0] and os.path.exists(latest_file[0]):
                                try:
                                    import pandas as pd
                                    latest_excel = pd.read_excel(latest_file[0], sheet_name=None, header=0)
                                    if latest_excel:
                                        target_sheet = mapped_sheet_name or mapped_excel_name
                                        if target_sheet and target_sheet in latest_excel:
                                            file_result = (latest_file[0],)
                                            fallback_sheet_name = target_sheet
                                            print(f"[EXCEL_FETCH] Fallback matched sheet '{target_sheet}' in latest file '{latest_file[1]}'")
                                except Exception as fallback_err:
                                    print(f"[EXCEL_FETCH] Fallback sheet lookup failed: {fallback_err}")
                        cursor_file.close()
                        conn_file.close()
                        
                        if file_result:
                            file_path = file_result[0]
                            print(f"[EXCEL_FETCH] Found file path: {file_path}")
                            
                            if os.path.exists(file_path):
                                try:
                                    headers = []
                                    num_rows = 0
                                    num_cols = 0
                                    read_cell_value = None
                                    pandas_error = None
    
                                    # Primary read path: pandas
                                    try:
                                        import pandas as pd
                                        excel_data = pd.read_excel(file_path, sheet_name=None, header=0)
                                        if excel_data:
                                            if fallback_sheet_name and fallback_sheet_name in excel_data:
                                                sheet_name = fallback_sheet_name
                                            elif mapped_sheet_name and mapped_sheet_name in excel_data:
                                                sheet_name = mapped_sheet_name
                                            else:
                                                sheet_name = list(excel_data.keys())[0]
                                            df = excel_data[sheet_name]
    
                                            # Keep active columns only (non-empty header or at least one non-empty cell)
                                            active_col_indices = []
                                            for col_idx in range(df.shape[1]):
                                                header_value = df.columns[col_idx]
                                                header_text = '' if pd.isna(header_value) else str(header_value).strip()
                                                col_series = df.iloc[:, col_idx]
                                                has_non_empty_data = any(
                                                    (not pd.isna(v)) and str(v).strip() != ''
                                                    for v in col_series.tolist()
                                                )
                                                if header_text != '' or has_non_empty_data:
                                                    active_col_indices.append(col_idx)
    
                                            headers = []
                                            for col_idx in active_col_indices:
                                                header_value = df.columns[col_idx]
                                                if pd.isna(header_value) or str(header_value).strip() == '':
                                                    headers.append(f'Unnamed: {col_idx}')
                                                else:
                                                    headers.append(str(header_value))
    
                                            active_row_indices = []
                                            for row_idx in range(len(df)):
                                                has_non_empty_data = False
                                                for actual_col_idx in active_col_indices:
                                                    value = df.iat[row_idx, actual_col_idx]
                                                    if not pd.isna(value) and str(value).strip() != '':
                                                        has_non_empty_data = True
                                                        break
                                                if has_non_empty_data:
                                                    active_row_indices.append(row_idx)
    
                                            num_rows = len(active_row_indices)
                                            num_cols = len(active_col_indices)
    
                                            def _read_cell_pandas(row_idx, col_idx):
                                                actual_col_idx = active_col_indices[col_idx]
                                                if row_idx >= num_rows:
                                                    return ''
                                                actual_row_idx = active_row_indices[row_idx]
                                                value = df.iat[actual_row_idx, actual_col_idx]
                                                if pd.isna(value):
                                                    return ''
                                                return _stringify_cell_value(value)
    
                                            read_cell_value = _read_cell_pandas
                                    except Exception as pd_err:
                                        pandas_error = str(pd_err)
    
                                    # Fallback read path: openpyxl
                                    if read_cell_value is None:
                                        from openpyxl import load_workbook
                                        workbook = load_workbook(file_path, data_only=True, read_only=True)
                                        try:
                                            if not workbook.sheetnames:
                                                raise ValueError("No sheets found in Excel file")
    
                                            if fallback_sheet_name and fallback_sheet_name in workbook.sheetnames:
                                                sheet_name = fallback_sheet_name
                                            elif mapped_sheet_name and mapped_sheet_name in workbook.sheetnames:
                                                sheet_name = mapped_sheet_name
                                            else:
                                                sheet_name = workbook.sheetnames[0]
    
                                            sheet = workbook[sheet_name]
                                            all_rows = list(sheet.iter_rows(values_only=True))
                                            if not all_rows:
                                                raise ValueError("Excel sheet is empty")
    
                                            raw_headers = list(all_rows[0])
                                            data_rows = all_rows[1:]
    
                                            active_col_indices = []
                                            for col_idx, header_value in enumerate(raw_headers):
                                                header_text = '' if header_value is None else str(header_value).strip()
                                                has_non_empty_data = any(
                                                    (col_idx < len(row_vals))
                                                    and (row_vals[col_idx] is not None)
                                                    and str(row_vals[col_idx]).strip() != ''
                                                    for row_vals in data_rows
                                                )
                                                if header_text != '' or has_non_empty_data:
                                                    active_col_indices.append(col_idx)
    
                                            headers = []
                                            for col_idx in active_col_indices:
                                                header_value = raw_headers[col_idx] if col_idx < len(raw_headers) else None
                                                if header_value is None or str(header_value).strip() == '':
                                                    headers.append(f'Unnamed: {col_idx}')
                                                else:
                                                    headers.append(str(header_value))
    
                                            active_row_indices = []
                                            for row_idx, row_vals in enumerate(data_rows):
                                                has_non_empty_data = any(
                                                    (actual_col_idx < len(row_vals))
                                                    and (row_vals[actual_col_idx] is not None)
                                                    and str(row_vals[actual_col_idx]).strip() != ''
                                                    for actual_col_idx in active_col_indices
                                                )
                                                if has_non_empty_data:
                                                    active_row_indices.append(row_idx)
    
                                            num_rows = len(active_row_indices)
                                            num_cols = len(active_col_indices)
    
                                            def _read_cell_openpyxl(row_idx, col_idx):
                                                if row_idx >= num_rows:
                                                    return ''
                                                actual_col_idx = active_col_indices[col_idx]
                                                actual_row_idx = active_row_indices[row_idx]
                                                row_vals = data_rows[actual_row_idx] if actual_row_idx < len(data_rows) else ()
                                                value = row_vals[actual_col_idx] if actual_col_idx < len(row_vals) else None
                                                return _stringify_cell_value(value)
    
                                            read_cell_value = _read_cell_openpyxl
                                        finally:
                                            workbook.close()
    
                                    selected_header = str(headers[value_set_index]) if value_set_index < len(headers) else ''
                                    selected_header_clean = re.sub(r'\.\d+$', '', selected_header.strip())
                                    header_is_url = bool(re.match(r'^https?://', selected_header_clean, re.IGNORECASE))
    
                                    print(f"[EXCEL_FETCH] Excel structure: {num_cols} columns, {num_rows} rows")
                                    print(f"[EXCEL_FETCH] Field names (column headers): {headers}")
                                    if pandas_error:
                                        print(f"[EXCEL_FETCH] Pandas unavailable, used openpyxl fallback: {pandas_error}")
    
                                    # Always use column-as-dataset mapping: columns are datasets, rows map to test steps
                                    mapped_test_steps = []
                                    print("[EXCEL_FETCH] Using column-as-dataset mapping (columns = datasets, rows -> steps)")
    
                                    if value_set_index < num_cols:
                                        for step_index, step in enumerate(test_steps):
                                            mapped_step = step.copy()
                                            cell_value = ''
                                            try:
                                                if step_index == 0 and header_is_url:
                                                    # Excel has URL in header cell (first visual row) for this column.
                                                    cell_value = selected_header_clean
                                                else:
                                                    row_index = step_index - 1 if header_is_url else step_index
                                                    cell_value = read_cell_value(row_index, value_set_index) if row_index >= 0 else ''
                                            except Exception as cell_err:
                                                print(f"[EXCEL_FETCH] Warning reading cell (row={step_index}, col={value_set_index}): {cell_err}")
                                                cell_value = ''
    
                                            mapped_step['values'] = cell_value
                                            print(f"[EXCEL_MAPPING] Step {step.get('step_no')}: values set to '{cell_value}' from cell (row={step_index}, col={value_set_index})")
    
                                            if step.get('element_name') and '{{' in str(step.get('element_name', '')):
                                                mapped_element = re.sub(r"\{\{\s*\w+\s*\}\}", cell_value, str(step['element_name']))
                                                mapped_step['element_name'] = mapped_element
    
                                            mapped_test_steps.append(mapped_step)
                                    else:
                                        print(f"[EXCEL_FETCH] ERROR: value_set_index {value_set_index} exceeds data column count {num_cols}")
    
                                    if mapped_test_steps:
                                        test_steps = mapped_test_steps
                                        print(f"[EXCEL_MAPPING] Applied Excel mapping for data set index {value_set_index} to {len(mapped_test_steps)} test steps")
                                except Exception as excel_error:
                                    print(f"[EXCEL_FETCH] ERROR reading Excel file: {str(excel_error)}")
                                    traceback.print_exc()
                            else:
                                print(f"[EXCEL_FETCH] ERROR: File not found at path: {file_path}")
                        else:
                            print(f"[EXCEL_FETCH] ERROR: Excel file '{mapped_excel_name}' not found in database")
                except Exception as e:
                    print(f"[EXCEL_FETCH] ERROR: Failed to fetch Excel data: {str(e)}")
                    traceback.print_exc()
            
            # Debug: Print first few test steps
            print("[DEBUG] Sample test steps from database:")
            for i, step in enumerate(test_steps[:3], 1):  # Show first 3 steps
                print(f"  Step {i}: action_type='{step.get('action_type', 'N/A')}', description='{step.get('test_step_description', 'N/A')[:50]}...'")
            if len(test_steps) > 3:
                print(f"  ... and {len(test_steps) - 3} more steps")
            
            # Get test case info to generate IDs
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Get test case details including testcase_id, suite_type, module_id, and project_id
            # Use COALESCE to get project info from either testcase.project_id or module.project_id
            testcase_info_query = """
                SELECT tc.testcase_id, tc.suite_type, tc.module_id, tc.project_id,
                       COALESCE(m.module_name, 'Unknown Module') as module_name, 
                       m.project_id as module_project_id,
                       COALESCE(p1.name, p2.name, 'Unknown Project') as project_name,
                       COALESCE(tc.project_id, m.project_id) as resolved_project_id
                FROM TestCases tc 
                LEFT JOIN Modules m ON tc.module_id = m.id 
                LEFT JOIN Projects p1 ON tc.project_id = p1.id 
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.id = ?
            """
            testcase_info_params = [resolved_testcase_id]
            actor_email = _get_actor_email(actor)
            if not _is_admin(actor):
                testcase_info_query += " AND tc.owner_email = ?"
                testcase_info_params.append(actor_email or "")
            cursor.execute(testcase_info_query, testcase_info_params)
            testcase_info = cursor.fetchone()
            
            # Debug: Log the testcase info query result
            print(f"[DEBUG] Testcase info query result for '{testcase_name}':")
            if testcase_info:
                print(f"  testcase_id: {testcase_info[0]}")
                print(f"  suite_type: {testcase_info[1]}")
                print(f"  module_id: {testcase_info[2]}")
                print(f"  testcase_project_id: {testcase_info[3]}")
                print(f"  module_name: {testcase_info[4]}")
                print(f"  module_project_id: {testcase_info[5]}")
                print(f"  project_name: {testcase_info[6]}")
                print(f"  resolved_project_id: {testcase_info[7]}")
            else:
                print(f"  No testcase info found for '{testcase_name}'")
            
            # Close cursor to avoid "Connection is busy" error
            cursor.close()
            
            if testcase_info:
                testcase_id = testcase_info[0] if testcase_info[0] else f"TC_{testcase_name}_001"
                # Use suite_type from request data (UI selection) if provided, otherwise fallback to database
                suite_type_from_request = request_data.get('suite_type') if request_data else None
                suite_type_from_db = testcase_info[1] if testcase_info[1] else "regression"
                
                if suite_type_from_request:
                    suite_type = suite_type_from_request
                    print(f"[SUITE_TYPE] Using suite_type from UI request: '{suite_type}'")
                else:
                    suite_type = suite_type_from_db
                    print(f"[SUITE_TYPE] Using suite_type from database: '{suite_type}'")
                
                module_id = testcase_info[2]
                testcase_project_id = testcase_info[3]
                module_name = testcase_info[4]  # Already handled by COALESCE in SQL
                module_project_id = testcase_info[5]
                project_name = testcase_info[6]  # Already handled by COALESCE in SQL
                resolved_project_id = testcase_info[7]  # Already handled by COALESCE in SQL
                
                # Use the resolved project_id from the COALESCE
                project_id = resolved_project_id;
                
                print(f"[DEBUG] Final metadata values:")
                print(f"  project_name: '{project_name}'")
                print(f"  module_name: '{module_name}'")
                print(f"  suite_type: '{suite_type}'")
                
            else:
                testcase_id = f"TC_{testcase_name}_001"
                # Use suite_type from request data (UI selection) if provided, otherwise default to regression
                suite_type_from_request = request_data.get('suite_type') if request_data else None
                
                # Define suite name mapping - only allow sanity, smoke, regression
                suite_name_mapping = {
                    'sanity': 'sanity',
                    'smoke': 'smoke',
                    'regression': 'regression',
                    # Legacy mappings for any old incorrect values
                    'functional': 'sanity',
                    'development': 'regression',
                    'general': 'sanity',
                    'unknown': 'regression'
                }
                
                if suite_type_from_request:
                    # Map the suite type to ensure only correct values are used
                    # Allow custom suite names - only map legacy values, use others as-is
                    suite_type_lower = suite_type_from_request.lower()
                    if suite_type_lower in suite_name_mapping:
                        suite_type = suite_name_mapping[suite_type_lower]
                    else:
                        # Use custom suite name as-is
                        suite_type = suite_type_lower
                    print(f"[SUITE_TYPE] Mapped UI request '{suite_type_from_request}' -> '{suite_type}'")
                else:
                    suite_type = "regression"
                    print(f"[SUITE_TYPE] Using default suite_type: '{suite_type}'")
                module_id = None
                project_id = None
                module_name = "Unknown Module"
                project_name = "Unknown Project"

            # Generate TestRun_id and Result_id
            testrun_id = generate_testrun_id(suite_type, testcase_name, conn)
            result_id = generate_result_id(testcase_id, testrun_id)
            
            conn.close()
            
            # Determine which executor to use.
            # Keep the default aligned with Excel execution so normal TestStep runs
            # also execute in visible Chrome unless UI explicitly selects another executor.
            request_payload = request_data or {}
            executor_type = str(request_payload.get('executor_type', 'selenium')).lower()
    
            # Determine if this is server execution (affects headless mode for Playwright)
            is_server_execution = bool(request_payload.get('server_execution', False))
            print(f"[EXECUTION_MODE] Server execution mode: {is_server_execution}")
    
            execution_id = str(uuid.uuid4())
            if user_email and is_server_execution:
                print(f"[VNC] Starting VNC session for user: {user_email}")
                try:
                    vnc_session = vnc_manager.start_streaming_session(user_email, execution_id)
                    if vnc_session:
                        print(f"[VNC] Session started: {vnc_session.get('novnc_url')}")
                    else:
                        print(f"[VNC] Failed to start streaming session")
                except Exception as vnc_error:
                    print(f"[VNC] Error starting VNC session: {str(vnc_error)}")
                    vnc_session = None
    
            # Get user information for Allure results
            user_info = {'username': '', 'role': ''}
            if user_email:
                try:
                    # Get user details from Authentication table
                    conn_user = get_db_connection()
                    cursor_user = conn_user.cursor()
                    cursor_user.execute("""
                        SELECT username, role FROM Authentication
                        WHERE email = ? AND status = 'Approved'
                    """, (user_email,))
                    user_data = cursor_user.fetchone()
                    if user_data:
                        user_info['username'] = user_data[0] or ''
                        user_info['role'] = user_data[1] or ''
                    conn_user.close()
                except Exception as e:
                    print(f"[WARNING] Could not retrieve user info for Allure results: {str(e)}")
    
            # Prepare metadata to pass to executor
            test_metadata = {
                'testcase_id': testcase_id,
                'testrun_id': testrun_id,
                'result_id': result_id,
                'suite_type': suite_type,
                'module_name': module_name,
                'project_name': project_name,
                'module_id': module_id,
                'project_id': project_id,
                'username': user_info['username'],
                'role': user_info['role']
            }
            explicit_site_plugin = str((request_data or {}).get('site_plugin') or '').strip().lower()
            if explicit_site_plugin:
                test_metadata['site_plugin'] = explicit_site_plugin
            execution_request = ExecutionRequest(
                testcase_name=testcase_name,
                executor_type=executor_type,
                request_data=request_data or {},
                user_email=user_email,
            )
    
            if executor_type == 'playwright':
                print("[PLAYWRIGHT] Creating PlaywrightTestExecutor instance...")
                display_id = vnc_session.get('display') if vnc_session else None
                executor = execution_orchestrator.create_executor(
                    execution_request,
                    server_execution=is_server_execution,
                    vnc_session=vnc_session,
                    display_id=display_id,
                )
                print(f"[PLAYWRIGHT] Starting test case execution (server_execution={is_server_execution})...")
                result = executor.execute_test_case(testcase_name, test_steps, test_metadata)
                print(f"[ALLURE_DEBUG] PlaywrightTestExecutor result status: {result.get('status')}")
    
            elif executor_type == 'cypress':
                print("[CYPRESS] Creating CypressTestExecutor instance...")
                headless = request_data.get('headless', False) if request_data else False
                print(f"[CYPRESS] Headless mode: {headless} (Window will {'NOT ' if not headless else ''}open)")
                executor = execution_orchestrator.create_executor(
                    execution_request,
                    server_execution=is_server_execution,
                )
                print(f"[CYPRESS] Starting test case execution (server_execution={is_server_execution})...")
                result = executor.execute_test_case(testcase_name, test_steps, test_metadata)
                print(f"[ALLURE_DEBUG] CypressTestExecutor result status: {result.get('status')}")
                print(f"[CYPRESS] Test execution completed")
            elif executor_type == 'extreme':
                print("[EXTREME] Creating ExtremeTestExecutor instance...")
                executor = execution_orchestrator.create_executor(
                    execution_request,
                    site_plugin=explicit_site_plugin or "base",
                )
                print("[EXTREME] Starting EXtreme test case execution...")
                result = executor.execute_test_case(testcase_name, test_steps, test_metadata)
                print(f"[ALLURE_DEBUG] ExtremeTestExecutor result status: {result.get('status')}")
    
            else: # Default to selenium
                # Execute test steps using your Selenium code
                print("[SELENIUM] Creating SeleniumTestExecutor instance...")
                executor = execution_orchestrator.create_executor(
                    execution_request,
                    server_execution=is_server_execution
                )
    
                print("[SELENIUM] Starting test case execution...")
                result = executor.execute_test_case(testcase_name, test_steps, test_metadata)
                print(f"[ALLURE_DEBUG] SeleniumTestExecutor result status: {result.get('status')}")
                print(f"[ALLURE_DEBUG] SeleniumTestExecutor result suite_type: {result.get('suite_type')}")
    
            if not result:
                raise Exception(f"{executor_type.capitalize()}TestExecutor returned null/undefined result")
    
            # Add executor_type to result for proper storage
            result['executor_type'] = executor_type
    
            # Metadata is already included in result from executor
    
            # Store results in selenium_results table
            store_selenium_results(testcase_name, result, user_email)
            
            # Auto-generate Allure report after test execution
            try:
                print("[ALLURE] Auto-generating Allure report after test execution...")
                success = auto_generate_allure_report()
                if success:
                    print("[ALLURE] Auto-generation completed successfully")
                else:
                    print("[ALLURE] Auto-generation failed or skipped")
            except Exception as e:
                print(f"[WARNING] Failed to auto-generate Allure report: {str(e)}")
                traceback.print_exc()
            
            # Transform result to match frontend expectations
            api_result = {
                'success': result.get('status') == 'PASS',
                'status': result.get('status'),
                'execution_id': result.get('execution_id'),
                'testcase_name': result.get('testcase_name'),
                'total_steps': result.get('total_steps'),
                'passed_steps': result.get('passed_steps'),
                'failed_steps': result.get('failed_steps'),
                'skipped_steps': result.get('skipped_steps'),
                'execution_time': result.get('execution_time'),
                'start_time': result.get('start_time'),
                'end_time': result.get('end_time'),
                'error_message': result.get('error_message'),
                'step_results': result.get('step_results'),
                'browser_info': result.get('browser_info')
            }
    
            if vnc_session:
                api_result['vnc_url'] = vnc_session.get('novnc_url')
                api_result['vnc_port'] = vnc_session.get('vnc_port')
                api_result['session_id'] = vnc_session.get('session_id')
                print(f"[VNC] VNC URL included in response: {vnc_session.get('novnc_url')}")
    
            # Add user information to the result
            if user_email:
                try:
                    # Get user details from Authentication table
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT username, role FROM Authentication
                        WHERE email = ? AND status = 'Approved'
                    """, (user_email,))
                    user_data = cursor.fetchone()
                    if user_data:
                        api_result['username'] = user_data[0] or ''
                        api_result['role'] = user_data[1] or ''
                        print(f"[USER_INFO] Added user info to result: username='{api_result['username']}', role='{api_result['role']}'")
                    else:
                        api_result['username'] = ''
                        api_result['role'] = ''
                        print(f"[USER_INFO] No user data found for email: {user_email}")
                    conn.close()
                except Exception as e:
                    print(f"[WARNING] Could not retrieve user info for result: {str(e)}")
                    api_result['username'] = ''
                    api_result['role'] = ''
            else:
                api_result['username'] = ''
                api_result['role'] = ''
                print(f"[USER_INFO] No user_email provided")
    
            print(f"[SUCCESS] Test execution completed for: {testcase_name}")
            return api_result
            
        except Exception as e:
            print(f"[ERROR] Single test execution failed: {str(e)}")
            traceback.print_exc()
            return {'success': False, 'error': str(e), 'testcase_name': testcase_name}
        finally:
            # VNC session cleanup removed - keep VNC alive for remote viewing
            # Users must explicitly stop VNC or it will timeout after idle period
            # if vnc_session:
            #     print(f"[VNC] Cleaning up VNC session: {vnc_session.get('session_id')}")
            #     try:
            #         vnc_manager.stop_user_vnc_session(vnc_session.get('session_id'))
            #         print(f"[VNC] Session cleaned up successfully")
            #     except Exception as e:
            #         print(f"[VNC] Error during cleanup: {str(e)}")
            pass

    @bp.route('/api/remote-viewing/start', methods=['POST'])
    def start_remote_viewing():
        """Start a remote viewing session for test execution"""
        try:
            # Get current user from JWT token
            current_user_email = get_current_user_email()
            if not current_user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            # Check if user is authorized for test_lab function
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT status, role FROM Authentication WHERE email = ?", (current_user_email,))
            user_result = cursor.fetchone()
            if not user_result:
                conn.close()
                return jsonify({'error': 'User not found'}), 404
    
            user_status, user_role = user_result
    
            # Check if user is approved
            if user_status != 'Approved':
                conn.close()
                return jsonify({'error': 'User not approved'}), 403
    
            # Admin users have access to all functions
            if user_role == 'Admin':
                conn.close()
            else:
                # Check if user is assigned to test_lab function
                cursor.execute("""
                    SELECT id FROM FunctionAssignments
                    WHERE function_name = 'test_lab' AND user_email = ?
                """, (current_user_email,))
                assignment = cursor.fetchone()
                conn.close()
    
                if not assignment:
                    return jsonify({'error': 'User not authorized for test_lab function'}), 403
    
            # Get request data
            data = request.get_json() or {}
            testcase_name = data.get('testcase_name')
            executor_type = data.get('executor_type', 'selenium')
    
            # Generate session ID
            session_id = str(uuid.uuid4())
    
            # Create remote viewing session
            session = RemoteViewingSession(session_id, current_user_email, testcase_name)
            remote_viewing_sessions[session_id] = session
    
            print(f"[REMOTE_VIEWING] Started session {session_id} for user {current_user_email}")
    
            return jsonify({
                'success': True,
                'session_id': session_id,
                'message': 'Remote viewing session started',
                'stream_url': f'/api/remote-viewing/stream/{session_id}',
                'status_url': f'/api/remote-viewing/status/{session_id}'
            }), 201
    
        except Exception as e:
            print(f"[ERROR] Failed to start remote viewing: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/server-execution/start', methods=['POST'])
    def start_server_execution():
        """Start server execution with isolated noVNC streaming and automatic VNC session creation"""
        import uuid
        import json
        from datetime import datetime, timezone
    
        # Import the new VNC Session Manager
        from vnc_session_manager import VNCSessionManager
    
        try:
            # Get request data
            request_data = request.get_json()
            current_user_email = request_data.get('user_email', 'anonymous@local')
    
            # Extract test execution parameters
            test_cases = request_data.get('test_cases', [])
            selected_suites = request_data.get('selected_suites', [])
            executor_type = request_data.get('executor_type', 'selenium')
            enable_isolation = request_data.get('enable_isolation', True)
            enable_parallel = request_data.get('enable_parallel', False)
            max_concurrent = request_data.get('max_concurrent', 3)
    
            # Generate unique execution ID
            execution_id = str(uuid.uuid4())
    
            print(f"[SERVER_EXEC] Starting execution {execution_id} for user {current_user_email}")
    
            # Create automatic noVNC session for this execution
            print(f"[SERVER_EXEC] Creating automatic VNC session for execution {execution_id}")
            session_info = vnc_manager.start_streaming_session(
                current_user_email,
                execution_id
            )
    
            if not session_info:
                return jsonify({
                    'success': False,
                    'error': 'Failed to create VNC session'
                }), 500
    
            # Get noVNC URL from session info
            novnc_url = session_info['novnc_url']
    
            print(f"[SERVER_EXEC] VNC session created: {session_info}")
            print(f"[SERVER_EXEC] Generated noVNC URL: {novnc_url}")
    
            # Create server execution manager
            from server_execution_manager import ServerExecutionManager
    
            server_manager = ServerExecutionManager(
                execution_id=execution_id,
                test_cases=test_cases,
                selected_suites=selected_suites,
                executor_type=executor_type,
                browser_name=str(request_data.get('browser_type') or request_data.get('browser_name') or 'chromium').strip().lower(),
                headless=bool(request_data.get('headless', False)),
                enable_isolation=enable_isolation,
                enable_parallel=enable_parallel,
                max_concurrent=max_concurrent,
                enable_streaming=True,  # Always enable streaming
                user_email=current_user_email,
                vnc_session_info=session_info  # Pass already-created VNC session
            )
    
            # Execute tests in background thread
            def execute_tests_async():
                try:
                    print(f"[SERVER_EXEC] Starting test execution for {execution_id}")
                    results = server_manager.execute()
    
                    # Store execution results
                    execution_results[execution_id] = {
                        'results': results,
                        'completed_at': format_timestamp(datetime.now(pytz.timezone('Asia/Kolkata'))),
                        'status': 'completed',
                        'novnc_url': novnc_url,
                        'vnc_session_info': session_info
                    }
    
                    # VNC session cleanup removed - keep VNC alive for remote viewing
                    # print(f"[SERVER_EXEC] Cleaning up VNC session after execution {execution_id}")
                    # vnc_manager.stop_user_vnc_session(session_info['session_id'])
    
                except Exception as e:
                    print(f"[SERVER_EXEC] Test execution failed for {execution_id}: {str(e)}")
                    execution_results[execution_id] = {
                        'error': str(e),
                        'completed_at': format_timestamp(datetime.now(pytz.timezone('Asia/Kolkata'))),
                        'status': 'failed',
                        'novnc_url': novnc_url,
                        'vnc_session_info': session_info
                    }
    
                    # VNC session cleanup removed - keep VNC alive for remote viewing
                    # try:
                    #     vnc_manager.stop_user_vnc_session(session_info['session_id'])
                    # except:
                    #     pass
    
            # Store execution results globally
            execution_results[execution_id] = {
                'status': 'running',
                'started_at': format_timestamp(datetime.now(pytz.timezone('Asia/Kolkata'))),
                'novnc_url': novnc_url,
                'vnc_session_info': session_info
            }
    
            # Start execution in background
            execution_thread = threading.Thread(target=execute_tests_async)
            execution_thread.daemon = True
            execution_thread.start()
    
            # Return execution details with noVNC URL for frontend to open in new tab
            print(f"[SERVER_EXEC] Returning execution response with noVNC URL: {novnc_url}")
            return jsonify({
                'success': True,
                'execution_id': execution_id,
                'message': 'Server execution started with live streaming',
                'novnc_url': novnc_url,
                'vnc_session_id': session_info['session_id'],
                'streaming_active': True
            }), 200
    
        except Exception as e:
            print(f"[SERVER_EXEC] Failed to start server execution: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    
    @bp.route('/api/execute-test-lab', methods=['POST'])
    def execute_test_lab():
        """Start server execution with isolated noVNC streaming"""
        try:
            # Get current user from JWT token
            current_user_email = get_current_user_email()
            if not current_user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            # Check if user is authorized for test_lab function
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT status, role FROM Authentication WHERE email = ?", (current_user_email,))
            user_result = cursor.fetchone()
            if not user_result:
                conn.close()
                return jsonify({'error': 'User not found'}), 404
    
            user_status, user_role = user_result
    
            # Check if user is approved
            if user_status != 'Approved':
                conn.close()
                return jsonify({'error': 'User not approved'}), 403
    
            # Admin users have access to all functions
            if user_role == 'Admin':
                conn.close()
            else:
                # Check if user is assigned to test_lab function
                cursor.execute("""
                    SELECT id FROM FunctionAssignments
                    WHERE function_name = 'test_lab' AND user_email = ?
                """, (current_user_email,))
                assignment = cursor.fetchone()
                conn.close()
    
                if not assignment:
                    return jsonify({'error': 'User not authorized for test_lab function'}), 403
    
            # Get request data
            data = request.get_json() or {}
            execution_id = data.get('execution_id')
            test_cases = data.get('test_cases', [])
            selected_suites = data.get('selected_suites', [])
            enable_parallel = data.get('enable_parallel', False)
    
            if not execution_id:
                return jsonify({'error': 'execution_id is required'}), 400
    
            # Generate unique session ID
            session_id = f"server_exec_{execution_id}_{uuid.uuid4().hex[:8]}"
    
            # Check if this is a single test case or multiple test cases
            if len(test_cases) == 1:
                # Single test case - create one isolated session
                test_case = test_cases[0]
                test_name = test_case.get('name', 'Unknown')
    
                session_result = start_isolated_novnc_session(session_id, current_user_email, test_name)
                novnc_url = session_result['novnc_url']
    
                # Create remote viewing session for tracking
                session = RemoteViewingSession(session_id, current_user_email, test_name)
                session.execution_id = execution_id
                session.execution_mode = 'server'
                session.test_cases = test_cases
                session.selected_suites = selected_suites
                session.novnc_url = novnc_url
                remote_viewing_sessions[session_id] = session
    
                print(f"[SERVER_EXECUTION] Started single test execution session {session_id}")
                print(f"[SERVER_EXECUTION] noVNC URL: {novnc_url}")
    
                return jsonify({
                    'success': True,
                    'session_id': session_id,
                    'execution_id': execution_id,
                    'novnc_url': novnc_url,
                    'message': 'Server execution started with isolated streaming.',
                    'execution_mode': 'server',
                    'parallel_execution': False,
                    'test_count': 1
                }), 200
    
            else:
                # Multiple test cases - create isolated sessions for each
                streams = []
                session_ids = []
    
                for i, test_case in enumerate(test_cases):
                    test_session_id = f"{session_id}_test_{i}"
                    test_name = test_case.get('name', f'Test_{i+1}')
    
                    try:
                        session_result = start_isolated_novnc_session(test_session_id, current_user_email, test_name)
                        novnc_url = session_result['novnc_url']
    
                        streams.append({
                            'test_name': test_name,
                            'url': novnc_url,
                            'session_id': test_session_id
                        })
    
                        session_ids.append(test_session_id)
    
                        # Create remote viewing session for tracking
                        session = RemoteViewingSession(test_session_id, current_user_email, test_name)
                        session.execution_id = execution_id
                        session.execution_mode = 'server'
                        session.test_cases = [test_case]
                        session.selected_suites = selected_suites
                        session.novnc_url = novnc_url
                        remote_viewing_sessions[test_session_id] = session
    
                    except Exception as e:
                        print(f"[SERVER_EXECUTION] Failed to create session for {test_name}: {str(e)}")
                        # Continue with other tests, but log the failure
    
                if not streams:
                    return jsonify({'error': 'Failed to create any streaming sessions'}), 500
    
                print(f"[SERVER_EXECUTION] Started multi-test execution with {len(streams)} isolated streams")
    
                return jsonify({
                    'success': True,
                    'execution_id': execution_id,
                    'streams': streams,
                    'session_ids': session_ids,
                    'message': f'Server execution started with {len(streams)} isolated streams.',
                    'execution_mode': 'server',
                    'parallel_execution': enable_parallel,
                    'test_count': len(test_cases),
                    'active_streams': len(streams)
                }), 200
    
        except Exception as e:
            print(f"[ERROR] Failed to start server execution: {str(e)}")
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/remote-viewing/status/<session_id>', methods=['GET'])
    def get_remote_viewing_status(session_id):
        """Get status of a remote viewing session"""
        try:
            if session_id not in remote_viewing_sessions:
                return jsonify({'error': 'Session not found'}), 404
    
            session = remote_viewing_sessions[session_id]
    
            # Update session activity
            session.update_activity()
    
            streaming_status = None
            if session.execution_mode == 'server' and session.novnc_url:
                streaming_status = {
                    'active': True,
                    'novnc_url': session.novnc_url
                }
    
            return jsonify({
                'session_id': session_id,
                'status': session.status,
                'viewer_count': len(session.viewers),
                'testcase_name': session.testcase_name,
                'current_step': session.current_step,
                'total_steps': session.total_steps,
                'stream_url': session.stream_url,
                'novnc_url': session.novnc_url,
                'streaming_active': session.novnc_url is not None,
                'execution_id': session.execution_id,
                'execution_mode': session.execution_mode,
                'streaming_status': streaming_status,
                'last_activity': format_timestamp(session.last_activity),
                'created_at': format_timestamp(session.created_at)
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Failed to get session status: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/remote-viewing/stop/<session_id>', methods=['POST'])
    def stop_remote_viewing(session_id):
        """Stop a remote viewing session"""
        try:
            if session_id not in remote_viewing_sessions:
                return jsonify({'error': 'Session not found'}), 404
    
            session = remote_viewing_sessions[session_id]
    
            # Stop the session
            session.status = 'stopped'
    
            # IMPORTANT: VNC session cleanup removed - keep VNC alive for remote viewing
            # VNC cleanup should only happen on:
            # 1. Explicit user stop via separate endpoint, OR
            # 2. Idle timeout expires (>1 hour)
            # This allows browser to close while keeping VNC/noVNC streaming active
    
            # Close browser if executor exists
            if session.executor:
                try:
                    session.executor.close_browser()
                except Exception as e:
                    print(f"[WARNING] Error closing browser for session {session_id}: {str(e)}")
    
            # Notify all viewers
            socketio.emit('session_stopped', {
                'session_id': session_id,
                'message': 'Remote viewing session stopped'
            }, to=session_id)
    
            # Clean up session after a delay
            def cleanup_session():
                time.sleep(5)  # Give time for final messages
                if session_id in remote_viewing_sessions:
                    del remote_viewing_sessions[session_id]
                    print(f"[REMOTE_VIEWING] Cleaned up session {session_id}")
    
            threading.Thread(target=cleanup_session, daemon=True).start()
    
            return jsonify({
                'success': True,
                'message': 'Remote viewing session stopped'
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Failed to stop remote viewing: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/remote-viewing/stop-vnc/<session_id>', methods=['POST'])
    def stop_vnc_streaming(session_id):
        """Explicitly stop VNC/noVNC streaming for a remote viewing session"""
        try:
            if session_id not in remote_viewing_sessions:
                return jsonify({'error': 'Session not found'}), 404
    
            session = remote_viewing_sessions[session_id]
    
            # Stop noVNC streaming if active
            if session.execution_mode == 'server' and session.novnc_url:
                try:
                    cleanup_isolated_session(session_id)
                    print(f"[SERVER_EXECUTION] Stopped isolated noVNC streaming for session {session_id}")
                except Exception as novnc_error:
                    print(f"[WARNING] Error stopping noVNC streaming for session {session_id}: {str(novnc_error)}")
    
            return jsonify({
                'success': True,
                'message': 'VNC/noVNC streaming stopped'
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Failed to stop VNC streaming: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/remote-viewing/stream/<session_id>')
    def stream_remote_viewing(session_id):
        """Stream video feed for remote viewing (placeholder for WebRTC implementation)"""
        try:
            if session_id not in remote_viewing_sessions:
                return jsonify({'error': 'Session not found'}), 404
    
            session = remote_viewing_sessions[session_id]
    
            if session.status != 'active':
                return jsonify({'error': 'Session not active'}), 400
    
            # For now, return a placeholder response
            # In a full implementation, this would establish WebRTC connection
            return jsonify({
                'session_id': session_id,
                'status': 'streaming',
                'message': 'Video streaming endpoint (WebRTC implementation needed)'
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Failed to stream remote viewing: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # noVNC Streaming Functions
    def start_isolated_novnc_session(execution_id, user_email, test_name=None):
        """Start an isolated noVNC session for a specific execution using VNC manager"""
        try:
            print(f"[ISOLATED_NOVNC] Starting isolated session for {user_email}, execution={execution_id}")
            
            session_info = vnc_manager.start_streaming_session(
                user_email,
                execution_id
            )
            if not session_info:
                raise Exception("Failed to start VNC streaming session")
            
            print(f"[ISOLATED_NOVNC] Session {session_info['session_id']} started successfully")
            
            return {
                'session_id': session_info['session_id'],
                'novnc_url': session_info['novnc_url'],
                'display_id': session_info['display_num'],
                'vnc_port': session_info['vnc_port'],
                'novnc_port': session_info['novnc_port'],
                'execution_id': execution_id,
                'test_name': test_name
            }
        
        except Exception as e:
            print(f"[ISOLATED_NOVNC] Failed to start isolated session: {str(e)}")
            raise e
    
    def cleanup_isolated_session(session_id):
        """Clean up an isolated noVNC session"""
        try:
            print(f"[CLEANUP] Cleaning up isolated session {session_id}")
            vnc_manager.stop_user_vnc_session(session_id)
            print(f"[CLEANUP] Isolated session {session_id} cleaned up successfully")
        except Exception as e:
            print(f"[CLEANUP] Error during cleanup: {str(e)}")
    
    def start_novnc_server():
        """Legacy function - kept for backward compatibility"""
        return start_isolated_novnc_session('legacy_session', 'system', 'legacy')
    
    def find_novnc_installation():
        """Find noVNC installation path"""
        try:
            # Common installation paths - prioritize system installation
            possible_paths = [
                '/usr/share/novnc',  # Linux system installation (Ubuntu/Debian)
                '/usr/share/novnc',  # Alternative system path
                '/opt/novnc',        # Alternative Linux path
                './novnc',           # Local directory
                '../novnc',          # Parent directory
            ]
    
            for path in possible_paths:
                if os.path.exists(path) and os.path.exists(os.path.join(path, 'vnc.html')):
                    print(f"[NOVNC] Found noVNC installation at: {path}")
                    return os.path.abspath(path)
    
            # Try to find in current environment
            current_dir = os.getcwd()
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
                novnc_path = os.path.join(project_root, 'novnc')
                if os.path.exists(novnc_path):
                    print(f"[NOVNC] Found noVNC in project root: {novnc_path}")
                    return novnc_path
    
            print("[NOVNC] noVNC installation not found in common locations")
            return None
    
        except Exception as e:
            print(f"[NOVNC] Error finding noVNC installation: {str(e)}")
            return None
    
    # Socket.IO event handlers for real-time communication
    @socketio.on('join_session')
    def handle_join_session(data):
        """Handle viewer joining a remote viewing session"""
        try:
            session_id = data.get('session_id')
            viewer_id = data.get('viewer_id') or _get_request_sid() or ''
    
            if session_id not in remote_viewing_sessions:
                emit('error', {'message': 'Session not found'})
                return
    
            session = remote_viewing_sessions[session_id]
            session.add_viewer(viewer_id)
            join_room(session_id)
    
            print(f"[SOCKET] Viewer {viewer_id} joined session {session_id}")
    
            # Notify all viewers in the session
            emit('viewer_joined', {
                'viewer_id': viewer_id,
                'viewer_count': len(session.viewers)
            }, to=session_id)
    
            # Send current session status to the new viewer
            emit('session_status', session.to_dict())
    
        except Exception as e:
            print(f"[SOCKET_ERROR] Error joining session: {str(e)}")
            emit('error', {'message': str(e)})
    
    @socketio.on('leave_session')
    def handle_leave_session(data):
        """Handle viewer leaving a remote viewing session"""
        try:
            session_id = data.get('session_id')
            viewer_id = data.get('viewer_id') or _get_request_sid() or ''
    
            if session_id in remote_viewing_sessions:
                session = remote_viewing_sessions[session_id]
                session.remove_viewer(viewer_id)
                leave_room(session_id)
    
                print(f"[SOCKET] Viewer {viewer_id} left session {session_id}")
    
                # Notify remaining viewers
                emit('viewer_left', {
                    'viewer_id': viewer_id,
                    'viewer_count': len(session.viewers)
                }, to=session_id)
    
                # If no viewers left, consider stopping the session
                if len(session.viewers) == 0:
                    print(f"[SOCKET] No viewers left in session {session_id}, stopping...")
                    session.status = 'stopped'
    
        except Exception as e:
            print(f"[SOCKET_ERROR] Error leaving session: {str(e)}")
    
    @socketio.on('start_test_execution')
    def handle_start_test_execution(data):
        """Handle starting test execution in a remote viewing session"""
        try:
            session_id = data.get('session_id')
            testcase_name = data.get('testcase_name')
            executor_type = data.get('executor_type', 'selenium')
    
            if session_id not in remote_viewing_sessions:
                emit('error', {'message': 'Session not found'})
                return
    
            session = remote_viewing_sessions[session_id]
    
            # Update session status
            session.status = 'executing'
            session.testcase_name = testcase_name
    
            # Emit status update to all viewers
            emit('session_status_update', session.to_dict(), to=session_id)
    
            # Start test execution in a separate thread
            def execute_test():
                try:
                    print(f"[REMOTE_EXEC] Starting test execution for {testcase_name} in session {session_id}")
    
                    # Get test steps from database
                    conn = get_db_connection()
                    cursor = conn.cursor()
    
                    # Get project and module info for generating unique table name
                    socket_actor = get_current_user()
                    socket_user_email = get_current_user_email()
                    metadata_query = """
                        SELECT tc.id,
                               COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                               COALESCE(m.module_name, 'Unknown') as module_name
                        FROM TestCases tc
                        LEFT JOIN Modules m ON tc.module_id = m.id
                        LEFT JOIN Projects p1 ON tc.project_id = p1.id
                        LEFT JOIN Projects p2 ON m.project_id = p2.id
                        WHERE tc.name = ?
                    """
                    metadata_params = [testcase_name]
                    if not _is_admin(socket_actor) and socket_user_email:
                        metadata_query += " AND tc.owner_email = ?"
                        metadata_params.append(socket_user_email)
                    cursor.execute(metadata_query, metadata_params)
    
                    metadata = cursor.fetchone()
                    if metadata:
                        testcase_db_id = metadata[0]
                        project_name = metadata[1]
                        module_name = metadata[2]
                        table_name = generate_unique_table_name(project_name, module_name, testcase_name)
                    else:
                        # Fallback to old naming for backward compatibility
                        testcase_db_id = None
                        table_name = sanitize_table_name(testcase_name)
    
                    test_steps = fetch_teststeps_for_testcase(cursor, int(testcase_db_id)) if testcase_db_id is not None else []
                    if not test_steps:
                        legacy_steps = fetch_legacy_teststeps_table(cursor, table_name)
                        test_steps = [
                            {
                                'tc_id': step.get('tc_id'),
                                'step_no': step.get('step_no'),
                                'test_step_description': step.get('test_step_description'),
                                'element_name': step.get('element_name'),
                                'action_type': step.get('action_type'),
                                'xpath': step.get('xpath'),
                                'values': step.get('values')
                            }
                            for step in legacy_steps
                        ]
    
                    cursor.close()
                    conn.close()
    
                    if not test_steps:
                        emit('execution_error', {'message': 'No test steps found'}, to=session_id)
                        return
    
                    session.total_steps = len(test_steps)
    
                    # Create executor
                    if executor_type == 'playwright':
                        from execution.executors import PlaywrightTestExecutor
                        executor = PlaywrightTestExecutor()
                    else:
                        from execution.executors import SeleniumTestExecutor
                        executor = SeleniumTestExecutor()
    
                    session.executor = executor
    
                    # Execute test with real-time updates
                    for i, step in enumerate(test_steps, 1):
                        session.current_step = i
    
                        # Emit step start
                        emit('step_started', {
                            'step_number': i,
                            'description': step.get('test_step_description', ''),
                            'total_steps': session.total_steps
                        }, to=session_id)
    
                        try:
                            # Execute the step (this would need modification to the executor)
                            # For now, simulate execution
                            time.sleep(2)  # Simulate step execution time
    
                            # Emit step completion
                            emit('step_completed', {
                                'step_number': i,
                                'status': 'PASS',
                                'description': step.get('test_step_description', ''),
                                'execution_time': '2.0s'
                            }, to=session_id)
    
                        except Exception as e:
                            emit('step_failed', {
                                'step_number': i,
                                'error': str(e),
                                'description': step.get('test_step_description', '')
                            }, to=session_id)
                            break
    
                    # Emit test completion
                    emit('test_completed', {
                        'status': 'PASS',
                        'total_steps': session.total_steps,
                        'passed_steps': session.total_steps,
                        'failed_steps': 0
                    }, to=session_id)
    
                    # Close browser
                    try:
                        executor.close_browser()
                    except:
                        pass
    
                    session.status = 'completed'
    
                except Exception as e:
                    print(f"[REMOTE_EXEC_ERROR] Test execution failed: {str(e)}")
                    emit('execution_error', {'message': str(e)}, to=session_id)
                    session.status = 'error'
    
            # Start execution thread
            execution_thread = threading.Thread(target=execute_test, daemon=True)
            execution_thread.start()
    
        except Exception as e:
            print(f"[SOCKET_ERROR] Error starting test execution: {str(e)}")
            emit('error', {'message': str(e)})
    
    # Static file serving for screenshots and attachments

    @bp.route('/api/execute-with-excel-values', methods=['POST'])
    def execute_with_excel_values():
        """Execute test case with values from Excel file"""
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400
    
            testcase_name = data.get('testcase_name')
            excel_values = data.get('excel_values', [])
            executor_type = data.get('executor_type', 'selenium')
    
            if not testcase_name:
                return jsonify({'error': 'testcase_name is required'}), 400
    
            if not excel_values or len(excel_values) == 0:
                return jsonify({'error': 'excel_values array must contain at least one data set'}), 400
    
# Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            print(f"[EXCEL_EXECUTE] Starting execution of {testcase_name} with {len(excel_values)} data sets")
    
            # Execute with each data set from Excel
            execution_results = []
    
            for i, data_set in enumerate(excel_values):
                print(f"[EXCEL_EXECUTE] Executing data set {i+1}/{len(excel_values)}")
    
                try:
                    # Create a modified request data for execution
                    execution_data = {
                        'executor_type': executor_type,
                        'user_email': user_email,
                        'excel_data': data_set,  # Pass the current Excel data set for mapping
                        'data_set_index': i + 1,
                        'total_data_sets': len(excel_values)
                    }
    
                    # Execute the test case with this data set
                    result = execute_single_testcase_with_excel_data(testcase_name, execution_data)
    
                    # If result is a Response object (from Flask), extract JSON
                    if hasattr(result, 'get_json'):
                        result_data = result.get_json()
                    else:
                        result_data = result
    
                    execution_results.append({
                        'data_set_index': i + 1,
                        'data_set': data_set,
                        'result': result_data,
                        'success': result_data.get('success', False)
                    })
    
                except Exception as dataset_error:
                    print(f"[EXCEL_EXECUTE] Error executing data set {i+1}: {str(dataset_error)}")
                    execution_results.append({
                        'data_set_index': i + 1,
                        'data_set': data_set,
                        'result': {'success': False, 'error': str(dataset_error)},
                        'success': False
                    })
    
            # Calculate overall success
            successful_executions = sum(1 for r in execution_results if r['success'])
            total_executions = len(execution_results)
    
            print(f"[EXCEL_EXECUTE] Completed execution: {successful_executions}/{total_executions} successful")
    
            return jsonify({
                'success': successful_executions > 0,
                'message': f'Executed {total_executions} data sets, {successful_executions} successful',
                'total_data_sets': total_executions,
                'successful_executions': successful_executions,
                'execution_results': execution_results
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Execute with Excel values failed: {str(e)}")
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    
    def execute_single_testcase_with_excel_data(testcase_name, request_data=None):
        """Execute a single test case with Excel data mapping"""
        try:
            print(f"[EXCEL_SINGLE] Executing test case: {testcase_name} with Excel data")
            if request_data:
                print(f"[EXCEL_SINGLE] Request data: {request_data}")
    
            # Extract Excel data
            excel_data = request_data.get('excel_data', {}) if request_data else {}
            data_set_index = request_data.get('data_set_index', 1) if request_data else 1
            total_data_sets = request_data.get('total_data_sets', 1) if request_data else 1
    
            # Extract user information for tracking
            user_email = None
            if request_data and 'user_email' in request_data:
                user_email = request_data['user_email']
            else:
                user_email = get_current_user_email()

            print(f"[EXCEL_SINGLE] User email for tracking: {user_email}")
            print(f"[EXCEL_SINGLE] Excel data keys: {list(excel_data.keys()) if excel_data else 'None'}")
    
            # Load test steps from database
            conn = get_db_connection()
            cursor = conn.cursor()
            actor = get_current_user()
    
            # Get project and module info for the testcase to generate correct table name
            metadata_query = """
                SELECT tc.id,
                       COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                       COALESCE(m.module_name, 'Unknown') as module_name
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.name = ?
            """
            metadata_params = [testcase_name]
            actor_email = _get_actor_email(actor)
            if not _is_admin(actor):
                metadata_query += " AND tc.owner_email = ?"
                metadata_params.append(actor_email or "")
            cursor.execute(metadata_query, metadata_params)

            metadata = cursor.fetchone()
            if not metadata:
                conn.close()
                return {
                    'success': False,
                    'error': 'Test case not found or not accessible.',
                    'testcase_name': testcase_name
                }

            testcase_db_id = metadata[0]
            project_name = metadata[1]
            module_name = metadata[2]
            table_name = generate_unique_table_name(project_name, module_name, testcase_name)
    
            print(f"[EXCEL_SINGLE] Looking for test steps in table: {table_name}")

            test_steps = fetch_teststeps_for_testcase(cursor, int(testcase_db_id))
            if not test_steps:
                legacy_steps = fetch_legacy_teststeps_table(cursor, table_name)
                if not legacy_steps:
                    conn.close()
                    print(f"[ERROR] No test steps found in TestSteps or legacy table '{table_name}'")
                    return {
                        'success': False,
                        'error': f'No test steps found for "{testcase_name}".',
                        'testcase_name': testcase_name
                    }
                test_steps = [
                    {
                        'tc_id': step.get('tc_id'),
                        'step_no': step.get('step_no'),
                        'test_step_description': step.get('test_step_description'),
                        'element_name': step.get('element_name'),
                        'action_type': step.get('action_type'),
                        'xpath': step.get('xpath'),
                        'values': step.get('values')
                    }
                    for step in legacy_steps
                ]
    
            cursor.close()
            conn.close()
    
            if not test_steps:
               return {'success': False, 'error': 'No test steps found', 'testcase_name': testcase_name}
    
            print(f"[EXCEL_SINGLE] Found {len(test_steps)} test steps")
    
            # Apply Excel data mapping to test steps
            # Now excel_data contains: {'step_1': 'value_for_row1', 'step_2': 'value_for_row2', ...}
            # Each step_no in test_steps should match the step_X format
            mapped_test_steps = []
            for step in test_steps:
                mapped_step = step.copy()
    
                # Map values field - replace {{step_X}} with Excel data
                # The step_no in test_steps (1-based) maps to step_X in excel_data
                if step.get('values'):
                    original_values = str(step['values'])
                    mapped_values = original_values
    
                    # For new format: {{step_X}} where X is the row/step number
                    # Also support legacy format: {{column_name}} for backward compatibility
                    for excel_key, excel_value in excel_data.items():
                        # Support both {{step_1}} and {{column_name}} formats
                        if excel_key.startswith('step_'):
                            # New format: {{step_1}}, {{step_2}}, etc.
                            placeholder = '{{' + str(excel_key) + '}}'
                        else:
                            # Legacy format: {{column_name}}
                            placeholder = '{{' + str(excel_key) + '}}'
                        
                        replacement = str(excel_value) if excel_value is not None else ''
                        mapped_values = mapped_values.replace(placeholder, replacement)
    
                    mapped_step['values'] = mapped_values
                    print(f"[EXCEL_MAPPING] Step {step['step_no']}: '{original_values}' -> '{mapped_values}'")
    
                # Also map element_name if it contains placeholders
                if step.get('element_name'):
                    original_element = str(step['element_name'])
                    mapped_element = original_element
    
                    for excel_key, excel_value in excel_data.items():
                        if excel_key.startswith('step_'):
                            placeholder = '{{' + str(excel_key) + '}}'
                        else:
                            placeholder = '{{' + str(excel_key) + '}}'
                        
                        replacement = str(excel_value) if excel_value is not None else ''
                        mapped_element = mapped_element.replace(placeholder, replacement)
    
                    mapped_step['element_name'] = mapped_element
    
                mapped_test_steps.append(mapped_step)
    
            print(f"[EXCEL_SINGLE] Applied Excel data mapping to {len(mapped_test_steps)} test steps")
    
            # Get test case info to generate IDs
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Get test case details including testcase_id, suite_type, module_id, and project_id
            testcase_info_query = """
                SELECT tc.testcase_id, tc.suite_type, tc.module_id, tc.project_id,
                        COALESCE(m.module_name, 'Unknown Module') as module_name,
                        m.project_id as module_project_id,
                        COALESCE(p1.name, p2.name, 'Unknown Project') as project_name,
                        COALESCE(tc.project_id, m.project_id) as resolved_project_id
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.name = ?
            """
            testcase_info_params = [testcase_name]
            actor_email = _get_actor_email(actor)
            if not _is_admin(actor):
                testcase_info_query += " AND tc.owner_email = ?"
                testcase_info_params.append(actor_email or "")
            cursor.execute(testcase_info_query, testcase_info_params)
    
            testcase_info = cursor.fetchone()
            cursor.close()
            conn.close()
    
            if testcase_info:
                testcase_id = testcase_info[0] if testcase_info[0] else f"TC_{testcase_name}_001"
                suite_type = testcase_info[1] if testcase_info[1] else "regression"
                module_id = testcase_info[2]
                testcase_project_id = testcase_info[3]
                module_name = testcase_info[4]
                module_project_id = testcase_info[5]
                project_name = testcase_info[6]
                resolved_project_id = testcase_info[7]
                project_id = resolved_project_id
            else:
                testcase_id = f"TC_{testcase_name}_001"
                suite_type = "regression"
                module_id = None
                project_id = None
                module_name = "Unknown Module"
                project_name = "Unknown Project"

            # Generate TestRun_id and Result_id with Excel data set indicator
            testrun_id = generate_testrun_id(suite_type, testcase_name, conn)
            # Modify testrun_id to include data set index
            if total_data_sets > 1:
                testrun_id = f"{testrun_id}_DS{data_set_index}"
    
            result_id = generate_result_id(testcase_id, testrun_id)
    
            conn.close()
    
            # Determine which executor to use
            request_payload = request_data or {}
            executor_type = str(request_payload.get('executor_type', 'selenium')).lower()
    
            # Prepare metadata to pass to executor
            test_metadata = {
                'testcase_id': testcase_id,
                'testrun_id': testrun_id,
                'result_id': result_id,
                'suite_type': suite_type,
                'module_name': module_name,
                'project_name': project_name,
                'module_id': module_id,
                'project_id': project_id,
                'username': '',  # Will be set from user info
                'role': '',      # Will be set from user info
                'excel_data_set': data_set_index,
                'total_excel_data_sets': total_data_sets
            }
            explicit_site_plugin = str((request_data or {}).get('site_plugin') or '').strip().lower()
            if explicit_site_plugin:
                test_metadata['site_plugin'] = explicit_site_plugin
    
            # Get user information for Allure results
            user_info = {'username': '', 'role': ''}
            if user_email:
                try:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT username, role FROM Authentication
                        WHERE email = ? AND status = 'Approved'
                    """, (user_email,))
                    user_data = cursor.fetchone()
                    if user_data:
                        user_info['username'] = user_data[0] or ''
                        user_info['role'] = user_data[1] or ''
                    conn.close()
                except Exception as e:
                    print(f"[WARNING] Could not retrieve user info for Allure results: {str(e)}")
    
            test_metadata.update(user_info)
            execution_request = ExecutionRequest(
                testcase_name=testcase_name,
                executor_type=executor_type,
                request_data=request_data or {},
                user_email=user_email,
            )
    
            # Execute with the appropriate executor
            if executor_type == 'playwright':
                print("[EXCEL_PLAYWRIGHT] Creating PlaywrightTestExecutor instance...")
                executor = execution_orchestrator.create_executor(execution_request)
                print("[EXCEL_PLAYWRIGHT] Starting test case execution...")
                result = executor.execute_test_case(testcase_name, mapped_test_steps, test_metadata)
                print(f"[EXCEL_ALLURE_DEBUG] PlaywrightTestExecutor result status: {result.get('status')}")
    
            elif executor_type == 'cypress':
                print("[EXCEL_CYPRESS] Creating CypressTestExecutor instance...")
                executor = execution_orchestrator.create_executor(execution_request)
                print("[EXCEL_CYPRESS] Starting test case execution...")
                result = executor.execute_test_case(testcase_name, mapped_test_steps, test_metadata)
                print(f"[EXCEL_ALLURE_DEBUG] CypressTestExecutor result status: {result.get('status')}")
                print("[EXCEL_CYPRESS] Test execution completed")
            elif executor_type == 'extreme':
                print("[EXCEL_EXTREME] Creating ExtremeTestExecutor instance...")
                executor = execution_orchestrator.create_executor(execution_request)
                print("[EXCEL_EXTREME] Starting EXtreme test case execution...")
                result = executor.execute_test_case(testcase_name, mapped_test_steps, test_metadata)
                print(f"[EXCEL_ALLURE_DEBUG] ExtremeTestExecutor result status: {result.get('status')}")
    
            else: # Default to selenium
                print("[EXCEL_SELENIUM] Creating SeleniumTestExecutor instance...")
                executor = execution_orchestrator.create_executor(execution_request, server_execution=False)
                print("[EXCEL_SELENIUM] Starting test case execution...")
                result = executor.execute_test_case(testcase_name, mapped_test_steps, test_metadata)
                print(f"[EXCEL_ALLURE_DEBUG] SeleniumTestExecutor result status: {result.get('status')}")
                print(f"[EXCEL_ALLURE_DEBUG] SeleniumTestExecutor result suite_type: {result.get('suite_type')}")
    
            if not result:
                raise Exception(f"{executor_type.capitalize()}TestExecutor returned null/undefined result")
    
            # Add executor_type to result for proper storage
            result['executor_type'] = executor_type
            result['excel_data_set'] = data_set_index
            result['total_excel_data_sets'] = total_data_sets
    
            # Store results in selenium_results table
            store_selenium_results(testcase_name, result, user_email)
    
            # Auto-generate Allure report after test execution
            try:
                print("[EXCEL_ALLURE] Auto-generating Allure report after Excel test execution...")
                success = auto_generate_allure_report()
                if success:
                    print("[EXCEL_ALLURE] Auto-generation completed successfully")
                else:
                    print("[EXCEL_ALLURE] Auto-generation failed or skipped")
            except Exception as e:
                print(f"[WARNING] Failed to auto-generate Allure report: {str(e)}")
    
            # Transform result to match frontend expectations
            api_result = {
                'success': result.get('status') == 'PASS',
                'status': result.get('status'),
                'execution_id': result.get('execution_id'),
                'testcase_name': result.get('testcase_name'),
                'total_steps': result.get('total_steps'),
                'passed_steps': result.get('passed_steps'),
                'failed_steps': result.get('failed_steps'),
                'skipped_steps': result.get('skipped_steps'),
                'execution_time': result.get('execution_time'),
                'start_time': result.get('start_time'),
                'end_time': result.get('end_time'),
                'error_message': result.get('error_message'),
                'step_results': result.get('step_results'),
                'browser_info': result.get('browser_info'),
                'excel_data_set': data_set_index,
                'total_excel_data_sets': total_data_sets
            }
    
            # Add user information to the result
            if user_email:
                try:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT username, role FROM Authentication
                        WHERE email = ? AND status = 'Approved'
                    """, (user_email,))
                    user_data = cursor.fetchone()
                    if user_data:
                        api_result['username'] = user_data[0] or ''
                        api_result['role'] = user_data[1] or ''
                    conn.close()
                except Exception as e:
                    print(f"[WARNING] Could not retrieve user info for result: {str(e)}")
                    api_result['username'] = ''
                    api_result['role'] = ''
    
            print(f"[EXCEL_SUCCESS] Test execution completed for: {testcase_name} (Data set {data_set_index}/{total_data_sets})")
            return api_result
    
        except Exception as e:
            print(f"[ERROR] Excel single test execution failed: {str(e)}")
            traceback.print_exc()
            return {'success': False, 'error': str(e), 'testcase_name': testcase_name}
    

    return bp
