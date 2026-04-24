"""
Flask routes for the unified execution debugging interface.

Endpoints:
- GET  /api/debug-analysis/raw-data     -> Raw logs and execution context
- GET  /api/debug-analysis/flaws        -> Parsed diagnostics and errors
- POST /api/debug-analysis/solutions    -> AI and heuristic fix suggestions
- POST /api/debug-analysis/preview-fix  -> Diff preview before applying changes
- POST /api/debug-analysis/implement    -> Confirmed fix application
- POST /api/debug-analysis/revert       -> Restore from a saved backup
- POST /api/debug-analysis/rerun-step   -> Re-execute only the failed step
- POST /api/debug-analysis/full         -> Combined three-panel payload
"""

from __future__ import annotations

import traceback

from flask import Blueprint, jsonify, request

from ai.debugging_analysis_service import (
    detect_flaws,
    fetch_execution_raw_data,
    fetch_execution_step_detail,
    generate_solutions,
    implement_solution,
    preview_solution_fix,
    rerun_failed_step,
    revert_solution,
    run_full_analysis,
)
from common.auth_context import get_current_user, get_current_user_email, is_preflight_request


def create_debugging_analysis_blueprint() -> Blueprint:
    bp = Blueprint("debugging_analysis", __name__)

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route("/api/debug-analysis/raw-data", methods=["GET"])
    def get_raw_data():
        result_id = request.args.get("result_id", "").strip() or None
        execution_id = request.args.get("execution_id", "").strip() or None
        testcase_name = request.args.get("testcase_name", "").strip() or None
        limit = request.args.get("limit", default=20, type=int)

        try:
            data = fetch_execution_raw_data(
                result_id=result_id,
                execution_id=execution_id,
                testcase_name=testcase_name,
                limit=limit,
            )
            return jsonify({"success": True, **data}), 200
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/debug-analysis/step-detail", methods=["GET"])
    def get_step_detail():
        result_id = request.args.get("result_id", "").strip()
        step_no = request.args.get("step_no", default=0, type=int)

        if not result_id:
            return jsonify({"error": "result_id is required"}), 400
        if not step_no:
            return jsonify({"error": "step_no is required"}), 400

        try:
            data = fetch_execution_step_detail(result_id=result_id, step_no=step_no)
            if data.get("error"):
                return jsonify({"error": data["error"]}), 404
            return jsonify({"success": True, **data}), 200
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/debug-analysis/flaws", methods=["GET"])
    def get_flaws():
        result_id = request.args.get("result_id", "").strip() or None
        execution_id = request.args.get("execution_id", "").strip() or None
        testcase_name = request.args.get("testcase_name", "").strip() or None

        try:
            data = detect_flaws(
                result_id=result_id,
                execution_id=execution_id,
                testcase_name=testcase_name,
            )
            return jsonify({"success": True, **data}), 200
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/debug-analysis/solutions", methods=["POST"])
    def get_solutions():
        data = request.get_json() or {}

        flaw_id = str(data.get("flaw_id") or "").strip() or None
        result_id = str(data.get("result_id") or "").strip() or None
        step_no_raw = data.get("step_no")
        step_no = int(step_no_raw) if step_no_raw is not None else None
        testcase_name = str(data.get("testcase_name") or "").strip() or None
        testcase_public_id = str(data.get("testcase_public_id") or "").strip() or None
        error_message = str(data.get("error_message") or "").strip() or None
        xpath = str(data.get("xpath") or "").strip() or None
        element_name = str(data.get("element_name") or "").strip() or None
        page_name = str(data.get("page_name") or "").strip() or None
        action_type = str(data.get("action_type") or "").strip() or None
        category = str(data.get("category") or "").strip() or None
        executor_type = str(data.get("executor_type") or "").strip() or None
        selected_model = str(data.get("selected_model") or "").strip() or None

        try:
            result = generate_solutions(
                flaw_id=flaw_id,
                result_id=result_id,
                step_no=step_no,
                testcase_name=testcase_name,
                testcase_public_id=testcase_public_id,
                error_message=error_message,
                xpath=xpath,
                element_name=element_name,
                page_name=page_name,
                action_type=action_type,
                category=category,
                executor_type=executor_type,
                selected_model=selected_model,
            )
            return jsonify({"success": True, **result}), 200
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/debug-analysis/preview-fix", methods=["POST"])
    def preview_fix():
        data = request.get_json() or {}

        testcase_id = str(data.get("testcase_id") or "").strip()
        solution_id = str(data.get("solution_id") or "").strip()
        implementation_data = data.get("implementation_data")

        if not testcase_id:
            return jsonify({"error": "testcase_id is required"}), 400
        if not solution_id:
            return jsonify({"error": "solution_id is required"}), 400
        if not isinstance(implementation_data, dict):
            return jsonify({"error": "implementation_data object is required"}), 400

        try:
            result = preview_solution_fix(
                testcase_id=testcase_id,
                solution_id=solution_id,
                implementation_data=implementation_data,
            )
            status_code = 200 if result.get("success") else 400
            return jsonify(result), status_code
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"success": False, "error": str(exc)}), 500

    @bp.route("/api/debug-analysis/implement", methods=["POST"])
    def apply_solution():
        data = request.get_json() or {}

        testcase_id = str(data.get("testcase_id") or "").strip()
        solution_id = str(data.get("solution_id") or "").strip()
        preview_id = str(data.get("preview_id") or "").strip() or None
        confirm = bool(data.get("confirm"))
        implementation_data = data.get("implementation_data")

        if not testcase_id:
            return jsonify({"error": "testcase_id is required"}), 400
        if not solution_id:
            return jsonify({"error": "solution_id is required"}), 400
        if not preview_id and not isinstance(implementation_data, dict):
            return jsonify({"error": "implementation_data object is required"}), 400

        try:
            result = implement_solution(
                testcase_id=testcase_id,
                solution_id=solution_id,
                implementation_data=implementation_data or {},
                preview_id=preview_id,
                confirm=confirm,
                applied_by=get_current_user_email(),
            )
            status_code = 200 if result.get("success") else 400
            return jsonify(result), status_code
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"success": False, "error": str(exc)}), 500

    @bp.route("/api/debug-analysis/revert", methods=["POST"])
    def revert_fix():
        data = request.get_json() or {}
        backup_id = str(data.get("backup_id") or "").strip()

        if not backup_id:
            return jsonify({"error": "backup_id is required"}), 400

        try:
            result = revert_solution(backup_id=backup_id)
            status_code = 200 if result.get("success") else 400
            return jsonify(result), status_code
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"success": False, "error": str(exc)}), 500

    @bp.route("/api/debug-analysis/rerun-step", methods=["POST"])
    def rerun_step():
        data = request.get_json() or {}

        testcase_id = str(data.get("testcase_id") or "").strip()
        step_no_raw = data.get("step_no")
        step_no = int(step_no_raw) if step_no_raw is not None else None
        executor_type = str(data.get("executor_type") or "").strip() or "selenium"
        testcase_name = str(data.get("testcase_name") or "").strip() or None
        testcase_public_id = str(data.get("testcase_public_id") or "").strip() or None
        result_id = str(data.get("result_id") or "").strip() or None

        if not testcase_id:
            return jsonify({"error": "testcase_id is required"}), 400
        if step_no is None:
            return jsonify({"error": "step_no is required"}), 400

        try:
            result = rerun_failed_step(
                testcase_id=testcase_id,
                step_no=step_no,
                executor_type=executor_type,
                testcase_name=testcase_name,
                testcase_public_id=testcase_public_id,
                result_id=result_id,
                user_email=get_current_user_email(),
            )
            status_code = 200 if result.get("success") else 400
            return jsonify(result), status_code
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"success": False, "error": str(exc)}), 500

    @bp.route("/api/debug-analysis/full", methods=["POST"])
    def full_analysis():
        data = request.get_json() or {}

        result_id = str(data.get("result_id") or "").strip() or None
        execution_id = str(data.get("execution_id") or "").strip() or None
        testcase_name = str(data.get("testcase_name") or "").strip() or None
        selected_model = str(data.get("selected_model") or "").strip() or None

        if not result_id and not execution_id and not testcase_name:
            return jsonify({"error": "At least one of result_id, execution_id, or testcase_name is required"}), 400

        try:
            result = run_full_analysis(
                result_id=result_id,
                execution_id=execution_id,
                testcase_name=testcase_name,
                selected_model=selected_model,
            )
            return jsonify({"success": True, **result}), 200
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    return bp
