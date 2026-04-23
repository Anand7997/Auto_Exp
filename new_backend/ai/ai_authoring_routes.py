"""
Phase 4 – Flask routes for AI-assisted authoring & maintenance.
"""

from __future__ import annotations

import json
import os
import traceback
from typing import Any

from flask import Blueprint, jsonify, request

from ai.ai_authoring_service import (
    ai_analyze_requirement_feasibility,
    ai_heal_locator,
    ai_suggest_impacted_tests,
    ai_summarize_brd_to_modules,
    ai_triage_failure,
)
from ai.service import AIServiceError
from common.auth_context import get_current_user, get_current_user_email, is_preflight_request
from common.db import get_db_connection


def create_ai_authoring_blueprint() -> Blueprint:
    bp = Blueprint("ai_authoring", __name__)

    def _actor_context() -> tuple[str | None, bool]:
        actor = get_current_user()
        if not actor:
            return None, False
        return actor.email, actor.role == "Admin"

    def _load_brd_text_from_db(brd_file_id: Any) -> tuple[str, dict[str, Any]]:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, file_name, original_name, file_type, file_path, description FROM BRD WHERE id = ?",
                (brd_file_id,),
            )
            row = cursor.fetchone()
        finally:
            conn.close()

        if not row:
            raise ValueError("BRD file was not found")

        file_path = row[4]
        if not file_path or not os.path.exists(file_path):
            raise ValueError("Stored BRD file is missing from disk")

        file_type = str(row[3] or "").lower()
        original_name = str(row[2] or row[1] or "BRD")

        if file_type == "pdf":
            import PyPDF2
            with open(file_path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif file_type == "document":
            import docx
            doc = docx.Document(file_path)
            text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
        elif file_type == "excel":
            import openpyxl
            workbook = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            parts: list[str] = []
            for sheet in workbook.worksheets:
                parts.append(f"Sheet: {sheet.title}")
                for row_values in sheet.iter_rows(values_only=True):
                    cells = [str(cell).strip() for cell in row_values if cell is not None and str(cell).strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            workbook.close()
            text = "\n".join(parts)
        else:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()

        return text, {
            "brd_file_id": row[0],
            "file_name": row[1],
            "original_name": original_name,
            "file_type": file_type,
            "description": row[5],
        }

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    # ── 1. AI BRD Summarization → Draft Modules ───────────────────────
    @bp.route("/api/ai/summarize-brd-to-modules", methods=["POST"])
    def summarize_brd_to_modules():
        """
        POST { brd_file_id: int | null, brd_text: str | null, project_name: str, selected_model: str | null }
        If brd_file_id is provided, the text is loaded from the stored BRD file.
        """
        data = request.get_json() or {}
        brd_text = str(data.get("brd_text") or "").strip()
        brd_file_id = data.get("brd_file_id")
        project_name = str(data.get("project_name") or "").strip()
        selected_model = str(data.get("selected_model") or "").strip() or None
        max_modules = int(data.get("max_modules") or 8)

        if not brd_text and brd_file_id:
            try:
                brd_text, _metadata = _load_brd_text_from_db(brd_file_id)
            except Exception as exc:
                return jsonify({"error": f"Failed to load BRD file: {exc}"}), 400

        if not brd_text:
            return jsonify({"error": "No BRD content provided or BRD file could not be read"}), 400

        try:
            result = ai_summarize_brd_to_modules(
                brd_text=brd_text,
                project_name=project_name,
                max_modules=max_modules,
                selected_model=selected_model,
            )
            return jsonify({"success": True, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    # ── 2. AI Locator Healing ─────────────────────────────────────────
    @bp.route("/api/ai/analyze-requirement-feasibility", methods=["POST"])
    def analyze_requirement_feasibility():
        """
        POST { brd_file_id: int | null, brd_text: str | null, project_name: str, selected_model: str | null }
        """
        data = request.get_json() or {}
        brd_text = str(data.get("brd_text") or "").strip()
        brd_file_id = data.get("brd_file_id")
        project_name = str(data.get("project_name") or "").strip()
        selected_model = str(data.get("selected_model") or "").strip() or None
        metadata: dict[str, Any] = {}

        if not brd_text and brd_file_id:
            try:
                brd_text, metadata = _load_brd_text_from_db(brd_file_id)
            except Exception as exc:
                return jsonify({"error": f"Failed to load BRD file: {exc}"}), 400

        if not brd_text:
            return jsonify({"error": "No BRD content provided or BRD file could not be read"}), 400

        try:
            result = ai_analyze_requirement_feasibility(
                brd_text=brd_text,
                project_name=project_name or str(metadata.get("file_name") or ""),
                selected_model=selected_model,
            )
            return jsonify({"success": True, "source": metadata, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/ai/heal-locator", methods=["POST"])
    def heal_locator():
        """
        POST { page_name, object_name, current_xpath, page_html_snippet?, error_message?, selected_model? }
        """
        data = request.get_json() or {}
        required = ["page_name", "object_name", "current_xpath"]
        for field in required:
            if not str(data.get(field) or "").strip():
                return jsonify({"error": f"{field} is required"}), 400

        try:
            result = ai_heal_locator(
                page_name=data["page_name"],
                object_name=data["object_name"],
                current_xpath=data["current_xpath"],
                page_html_snippet=str(data.get("page_html_snippet") or ""),
                error_message=str(data.get("error_message") or ""),
                selected_model=str(data.get("selected_model") or "") or None,
            )
            return jsonify({"success": True, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    # ── 3. AI Failure Triage ──────────────────────────────────────────
    @bp.route("/api/ai/triage-failure", methods=["POST"])
    def triage_failure():
        """
        POST { testcase_name, error_message, step_details?, executor_type?, selected_model? }
        Can also accept execution_id to load failure data from DB automatically.
        """
        data = request.get_json() or {}
        testcase_name = str(data.get("testcase_name") or "").strip()
        error_message = str(data.get("error_message") or "").strip()
        execution_id = data.get("execution_id")

        # Auto-load from DB if execution_id provided
        if execution_id and (not testcase_name or not error_message):
            try:
                conn = get_db_connection()
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT testcase_name, error_message, step_details, executor_type
                    FROM selenium_results
                    WHERE id = ? OR result_id = ? OR external_execution_id = ?
                    """,
                    (execution_id, str(execution_id), str(execution_id)),
                )
                row = cursor.fetchone()
                conn.close()
                if row:
                    testcase_name = testcase_name or str(row[0] or "")
                    error_message = error_message or str(row[1] or "")
                    data.setdefault("step_details", row[2])
                    data.setdefault("executor_type", row[3])
            except Exception:
                pass

        if not testcase_name:
            return jsonify({"error": "testcase_name is required"}), 400
        if not error_message:
            return jsonify({"error": "error_message is required (or provide execution_id with a failed run)"}), 400

        # Fetch recent history for this test case
        recent_history: list[dict[str, Any]] = []
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT TOP 10 status, created_date, error_message
                FROM selenium_results
                WHERE testcase_name = ?
                ORDER BY created_date DESC
                """,
                (testcase_name,),
            )
            for row in cursor.fetchall():
                recent_history.append({
                    "status": row[0],
                    "created_date": str(row[1] or ""),
                    "error_snippet": str(row[2] or "")[:200],
                })
            conn.close()
        except Exception:
            pass

        try:
            result = ai_triage_failure(
                testcase_name=testcase_name,
                error_message=error_message,
                step_details=data.get("step_details"),
                executor_type=str(data.get("executor_type") or "selenium"),
                recent_history=recent_history,
                selected_model=str(data.get("selected_model") or "") or None,
            )
            return jsonify({"success": True, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    # ── 4. AI Impact Suggestions After UI Changes ─────────────────────
    @bp.route("/api/ai/suggest-impact", methods=["POST"])
    def suggest_impact():
        """
        POST { page_name, changed_objects: [{object_name, old_xpath, new_xpath, ...}], selected_model? }
        """
        data = request.get_json() or {}
        page_name = str(data.get("page_name") or "").strip()
        changed_objects = data.get("changed_objects") or []

        if not page_name:
            return jsonify({"error": "page_name is required"}), 400
        if not changed_objects:
            return jsonify({"error": "changed_objects array is required"}), 400

        try:
            result = ai_suggest_impacted_tests(
                page_name=page_name,
                changed_objects=changed_objects,
                selected_model=str(data.get("selected_model") or "") or None,
            )
            return jsonify({"success": True, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    return bp
