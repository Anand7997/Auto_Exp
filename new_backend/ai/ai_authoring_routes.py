"""
Phase 4 – Flask routes for AI-assisted authoring & maintenance.
"""

from __future__ import annotations

import json
import os
import re
import traceback
from typing import Any

from flask import Blueprint, jsonify, request

from ai.ai_authoring_service import (
    _apply_positional_hint_to_xpath,
    _derive_expected_result,
    _infer_action_type,
    _match_page_object,
    _normalize_positional_hint,
    ai_analyze_requirement_feasibility,
    ai_generate_test_case,
    ai_generate_test_steps,
    ai_heal_locator,
    ai_suggest_impacted_tests,
    ai_summarize_brd_to_modules,
    ai_triage_failure,
)
from ai.service import AIServiceError
from common.auth_context import get_current_user, get_current_user_email, is_preflight_request
from common.db import get_db_connection, replace_teststeps_for_testcase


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
                "SELECT id, file_name, original_name, file_type, file_path, description, upload_mode, [type] FROM BRD WHERE id = ?",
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
            "upload_mode": str(row[6] or row[7] or "").strip(),
            "type": str(row[7] or row[6] or "").strip(),
        }

    def _normalize_brd_upload_mode(raw_value: Any) -> str:
        value = str(raw_value or "").strip().lower()
        if value in {"", "ai", "brd", "brd_generation", "brd-generation"}:
            return "brd-generation"
        if value in {"direct", "direct_implementation", "direct-implementation"}:
            return "direct-implementation"
        return "brd-generation"

    def _normalize_direct_text(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip()

    def _split_direct_step_lines(value: Any) -> list[str]:
        text = str(value or "").replace("\r", "\n")
        parts: list[str] = []
        for chunk in re.split(r"\n+|(?=\s*\d+[\.\)])|[;|]+", text):
            normalized = _normalize_direct_text(re.sub(r"^\s*(?:step\s*)?\d+[\.\)\-:]*\s*", "", chunk, flags=re.IGNORECASE))
            if normalized:
                parts.append(normalized)
        return parts

    def _extract_direct_steps_from_text(text: str) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        seen: set[str] = set()

        for raw_line in str(text or "").splitlines():
            line = _normalize_direct_text(raw_line)
            lowered = line.lower()
            if not line or lowered.startswith("sheet:"):
                continue
            if "test case" in lowered and ("step" in lowered or "description" in lowered):
                continue

            parts = [part.strip() for part in re.split(r"\t+|\s{2,}|\|", line) if part.strip()]
            candidate_text = line

            if len(parts) >= 3:
                candidate_text = " ".join(parts[2:])
            elif len(parts) == 2 and re.match(r"^(?:step\s*)?\d+[\.\)\-:]*$", parts[0], re.IGNORECASE):
                candidate_text = parts[1]
            elif len(parts) == 2 and parts[0].lower().startswith("tc"):
                candidate_text = parts[1]

            for chunk in _split_direct_step_lines(candidate_text):
                normalized = _normalize_direct_text(chunk)
                lowered_chunk = normalized.lower()
                if not normalized or lowered_chunk in seen:
                    continue
                if lowered_chunk.startswith("tc") and ":" in normalized:
                    normalized = _normalize_direct_text(normalized.split(":", 1)[1])
                    lowered_chunk = normalized.lower()
                if len(normalized) < 4:
                    continue
                seen.add(lowered_chunk)
                steps.append({
                    "step_no": len(steps) + 1,
                    "test_step_description": normalized,
                    "expected_result": "",
                })

        return steps[:20]

    def _derive_direct_value(*, description: str, action_type: str, browser_url: str) -> str:
        if action_type == "NAVIGATE":
            match = re.search(r"https?://\S+", description)
            if match:
                return match.group(0).rstrip(".,)")
            return browser_url

        if action_type not in {"TYPE", "SELECT"}:
            return ""

        quoted_match = re.search(r'"([^"]+)"|\'([^\']+)\'', description)
        if quoted_match:
            return next((group for group in quoted_match.groups() if group), "")

        pattern_map = [
            (r"(?:enter|type|input|fill)\s+(.+?)(?:\s+(?:into|in|for)\b|$)", "TYPE"),
            (r"(?:select|choose|pick)\s+(.+?)(?:\s+(?:from|in|for)\b|$)", "SELECT"),
        ]
        for pattern, expected_action in pattern_map:
            if action_type != expected_action:
                continue
            match = re.search(pattern, description, re.IGNORECASE)
            if match:
                return _normalize_direct_text(match.group(1).strip(" .,:;"))

        return ""

    def _build_direct_step_generation_result(
        *,
        source_text: str,
        known_page_objects: list[dict[str, Any]],
        source_label: str,
    ) -> dict[str, Any]:
        raw_steps = _extract_direct_steps_from_text(source_text)
        if not raw_steps:
            raise AIServiceError("No structured steps could be extracted from the direct implementation document")

        normalized_steps: list[dict[str, Any]] = []
        warnings = [
            f"{source_label} was parsed directly without OpenAI model selection.",
        ]

        for index, step in enumerate(raw_steps[:12], start=1):
            description = str(step.get("test_step_description") or "").strip()
            if not description:
                continue

            action_type = _infer_action_type(step.get("action_type"), description)
            positional_hint = _normalize_positional_hint(step.get("positional_hint"))
            match = _match_page_object(
                known_page_objects,
                page_name=str(step.get("page") or "").strip(),
                element_name=str(step.get("element_name") or "").strip(),
                step_description=description,
                action_type=action_type,
            )

            page = ""
            element_name = ""
            xpath = ""
            browser_url = ""

            if match:
                page = str(match.get("page_name") or "").strip()
                browser_url = str(match.get("browser_url") or "").strip()
                if not bool(match.get("is_browser")):
                    element_name = str(match.get("object_name") or "").strip()
                elif action_type == "NAVIGATE":
                    element_name = "BROWSER"
                xpath = str(match.get("xpath") or "").strip()

            if positional_hint and xpath:
                xpath = _apply_positional_hint_to_xpath(xpath, positional_hint)

            values = _derive_direct_value(
                description=description,
                action_type=action_type,
                browser_url=browser_url,
            )
            expected_result = _derive_expected_result(
                description=description,
                action_type=action_type,
                page=page,
                element_name=element_name,
                values=values,
            )
            confidence = 0.58
            if page:
                confidence += 0.12
            if element_name:
                confidence += 0.12
            if xpath:
                confidence += 0.1
            if values:
                confidence += 0.05

            normalized_steps.append({
                "step_no": int(step.get("step_no") or index),
                "test_step_description": description,
                "page": page,
                "element_name": element_name,
                "action_type": action_type,
                "assertion_type": "VISIBLE" if action_type == "VERIFY" else "",
                "secondary_action": None,
                "secondary_value": None,
                "xpath": xpath,
                "values": values,
                "expected_result": expected_result,
                "confidence": round(min(confidence, 0.92), 4),
                "positional_hint": positional_hint,
            })

        if not normalized_steps:
            raise AIServiceError("No usable test steps could be derived from the direct implementation document")

        if not known_page_objects:
            warnings.append("No page-object repository entries were available, so page and locator enrichment was limited.")
        elif any(not str(step.get("xpath") or "").strip() for step in normalized_steps):
            warnings.append("Some direct steps could not be matched to a stored page object and may need locator review.")

        average_confidence = round(
            sum(float(step.get("confidence") or 0.0) for step in normalized_steps) / len(normalized_steps),
            4,
        )
        return {
            "steps": normalized_steps,
            "warnings": warnings,
            "confidence_score": average_confidence,
            "model_used": "",
        }

    def _table_exists(cursor, table_name: str) -> bool:
        cursor.execute(
            """
            SELECT 1
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_NAME = ?
            """,
            (table_name,),
        )
        return cursor.fetchone() is not None

    def _load_page_object_catalog(actor_email: str | None, is_admin: bool) -> list[dict[str, Any]]:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            catalog: list[dict[str, Any]] = []

            if _table_exists(cursor, "pages"):
                query = """
                    SELECT page_name, object_name, xpath
                    FROM pages
                """
                params: list[Any] = []
                if not is_admin and actor_email:
                    query += " WHERE owner_email = ?"
                    params.append(actor_email)
                query += " ORDER BY page_name, object_name"
                cursor.execute(query, params)
                for row in cursor.fetchall():
                    catalog.append({
                        "page_name": row[0],
                        "object_name": row[1],
                        "xpath": row[2],
                        "browser_url": "",
                        "is_browser": False,
                    })

            if _table_exists(cursor, "pages_master"):
                query = """
                    SELECT page_name, browser_url
                    FROM pages_master
                    WHERE COALESCE(LTRIM(RTRIM(browser_url)), '') <> ''
                """
                params = []
                if not is_admin and actor_email:
                    query += " AND owner_email = ?"
                    params.append(actor_email)
                query += " ORDER BY page_name"
                cursor.execute(query, params)
                for row in cursor.fetchall():
                    catalog.append({
                        "page_name": row[0],
                        "object_name": "BROWSER",
                        "xpath": "",
                        "browser_url": row[1] or "",
                        "is_browser": True,
                    })

            return catalog
        finally:
            conn.close()

    def _resolve_project_module_context(
        *,
        project_id: Any,
        module_id: Any,
        actor_email: str | None,
        is_admin: bool,
    ) -> dict[str, Any]:
        if not project_id and not module_id:
            return {}

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            if module_id:
                query = """
                    SELECT
                        p.id AS project_id,
                        p.name AS project_name,
                        m.id AS module_id,
                        m.module_name
                    FROM Modules m
                    INNER JOIN Projects p ON p.id = m.project_id
                    WHERE m.id = ?
                """
                params: list[Any] = [module_id]
                if not is_admin and actor_email:
                    query += " AND m.owner_email = ?"
                    params.append(actor_email)
                cursor.execute(query, params)
                row = cursor.fetchone()
                if row:
                    return {
                        "project_id": row[0],
                        "project_name": row[1],
                        "module_id": row[2],
                        "module_name": row[3],
                    }

            if project_id:
                query = "SELECT id, name FROM Projects WHERE id = ?"
                params = [project_id]
                if not is_admin and actor_email:
                    query += " AND owner_email = ?"
                    params.append(actor_email)
                cursor.execute(query, params)
                row = cursor.fetchone()
                if row:
                    return {
                        "project_id": row[0],
                        "project_name": row[1],
                        "module_id": None,
                        "module_name": "",
                    }
            return {}
        finally:
            conn.close()

    def _resolve_testcase_context(
        testcase_identifier: Any,
        *,
        actor_email: str | None,
        is_admin: bool,
    ) -> dict[str, Any] | None:
        identifier = str(testcase_identifier or "").strip()
        if not identifier:
            return None

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            query = """
                SELECT TOP 1
                    tc.id,
                    tc.testcase_id,
                    tc.name,
                    COALESCE(p1.name, p2.name, '') AS project_name,
                    COALESCE(m.module_name, '') AS module_name,
                    COALESCE(tc.project_id, p2.id) AS project_id,
                    tc.module_id
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE (tc.testcase_id = ? OR CAST(tc.id AS NVARCHAR(50)) = ?)
            """
            params: list[Any] = [identifier, identifier]
            if not is_admin and actor_email:
                query += " AND tc.owner_email = ?"
                params.append(actor_email)
            query += " ORDER BY tc.id DESC"
            cursor.execute(query, params)
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "id": row[0],
                "testcase_id": row[1],
                "name": row[2],
                "project_name": row[3],
                "module_name": row[4],
                "project_id": row[5],
                "module_id": row[6],
            }
        finally:
            conn.close()

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route("/api/ai/generate-steps-from-text", methods=["POST"])
    def generate_steps_from_text():
        data = request.get_json() or {}
        prompt = str(data.get("prompt") or data.get("requirement") or "").strip()
        if not prompt:
            return jsonify({"error": "prompt is required"}), 400

        actor_email, is_admin = _actor_context()
        testcase_context = _resolve_testcase_context(
            data.get("tc_id"),
            actor_email=actor_email,
            is_admin=is_admin,
        )
        id_context = _resolve_project_module_context(
            project_id=data.get("project_id"),
            module_id=data.get("module_id"),
            actor_email=actor_email,
            is_admin=is_admin,
        )
        page_object_catalog = _load_page_object_catalog(actor_email, is_admin)

        try:
            result = ai_generate_test_steps(
                prompt=prompt,
                project_name=str(data.get("project_name") or (testcase_context or {}).get("project_name") or id_context.get("project_name") or ""),
                module_name=str(data.get("module_name") or (testcase_context or {}).get("module_name") or id_context.get("module_name") or ""),
                testcase_name=str((testcase_context or {}).get("name") or ""),
                known_page_objects=page_object_catalog,
                selected_model=str(data.get("selected_model") or "").strip() or None,
                source_label="Natural language prompt",
            )
            return jsonify({"success": True, **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/ai/generate-from-file", methods=["POST"])
    def generate_from_file():
        data = request.get_json() or {}
        file_id = data.get("file_id")
        if not file_id:
            return jsonify({"error": "file_id is required"}), 400

        try:
            source_text, metadata = _load_brd_text_from_db(file_id)
        except Exception as exc:
            return jsonify({"error": f"Failed to load file content: {exc}"}), 400

        actor_email, is_admin = _actor_context()
        testcase_context = _resolve_testcase_context(
            data.get("tc_id"),
            actor_email=actor_email,
            is_admin=is_admin,
        )
        id_context = _resolve_project_module_context(
            project_id=data.get("project_id"),
            module_id=data.get("module_id"),
            actor_email=actor_email,
            is_admin=is_admin,
        )
        page_object_catalog = _load_page_object_catalog(actor_email, is_admin)
        prompt_prefix = str(data.get("prompt") or "").strip()
        generation_source = f"{prompt_prefix}\n\n{source_text}" if prompt_prefix else source_text
        upload_mode = _normalize_brd_upload_mode(
            data.get("upload_mode") or metadata.get("upload_mode") or metadata.get("type")
        )

        try:
            if upload_mode == "direct-implementation":
                result = _build_direct_step_generation_result(
                    source_text=generation_source,
                    known_page_objects=page_object_catalog,
                    source_label=f"Direct implementation file: {metadata.get('original_name') or metadata.get('file_name') or file_id}",
                )
                return jsonify({
                    "success": True,
                    "source": metadata,
                    "generation_mode": "direct",
                    **result,
                }), 200

            result = ai_generate_test_steps(
                prompt=generation_source,
                project_name=str(data.get("project_name") or (testcase_context or {}).get("project_name") or id_context.get("project_name") or ""),
                module_name=str(data.get("module_name") or (testcase_context or {}).get("module_name") or id_context.get("module_name") or ""),
                testcase_name=str((testcase_context or {}).get("name") or ""),
                known_page_objects=page_object_catalog,
                selected_model=str(data.get("selected_model") or "").strip() or None,
                source_label=f"Requirement file: {metadata.get('original_name') or metadata.get('file_name') or file_id}",
            )
            return jsonify({"success": True, "source": metadata, "generation_mode": "ai", **result}), 200
        except AIServiceError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/ai/save-generated-steps", methods=["POST"])
    def save_generated_steps():
        data = request.get_json() or {}
        steps = data.get("steps")
        if not isinstance(steps, list) or not steps:
            return jsonify({"error": "steps array is required"}), 400

        testcase_identifier = data.get("tc_id") or data.get("testcase_id")
        if not testcase_identifier:
            return jsonify({"error": "tc_id is required"}), 400

        actor_email, is_admin = _actor_context()
        testcase_context = _resolve_testcase_context(
            testcase_identifier,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        if not testcase_context:
            return jsonify({"error": "Test case not found"}), 404

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            inserted_count = replace_teststeps_for_testcase(
                cursor,
                testcase_id=int(testcase_context["id"]),
                steps=[step for step in steps if isinstance(step, dict)],
            )
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            "success": True,
            "saved_count": inserted_count,
            "testcase_id": testcase_context["testcase_id"],
            "testcase_name": testcase_context["name"],
        }), 200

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

    # ── 5. Vision-Enhanced Test Case Generation ───────────────────────
    @bp.route("/api/ai/generate-test-case", methods=["POST"])
    def generate_test_case():
        """
        Generate test case from requirement with optional screenshot

        Request JSON:
        {
            "requirement": "text requirement",
            "screenshot": "base64 image" (optional)
        }
        """
        data = request.get_json() or {}
        requirement = str(data.get("requirement") or "").strip()
        screenshot = data.get("screenshot")
        selected_model = str(data.get("selected_model") or "").strip() or None

        if not requirement:
            return jsonify({"error": "Requirement is required"}), 400

        try:
            result = ai_generate_test_case(
                requirement=requirement,
                screenshot=screenshot,
                selected_model=selected_model,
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

    @bp.route('/api/ai/suggest-next-step', methods=['POST'])
    def suggest_next_step():
        """Suggest the next logical test step given the previous steps as context."""
        if is_preflight_request():
            return jsonify({}), 204

        data = request.get_json(silent=True) or {}
        previous_steps = data.get('previous_steps') or []
        testcase_name = str(data.get('testcase_name') or '').strip()

        if not previous_steps:
            return jsonify({'error': 'previous_steps is required'}), 400

        from ai.service import create_chat_completion, AIServiceError as _AIServiceError
        import json as _json

        system_prompt = (
            "You are a senior QA test designer. Given the previous test steps of an automated test case, "
            "suggest the single most logical next step. "
            "Return valid JSON only with this shape: "
            '{"step_no": <int>, "description": <str>, "page": <str>, "element_name": <str>, "action_type": <str>, "test_data": <str>, "expected_result": <str>}'
        )
        steps_text = "\n".join(
            f"{s.get('step_no', i+1)}. [{s.get('action_type', '')}] {s.get('description', '')} on '{s.get('element_name', '')}' ({s.get('page', '')})"
            for i, s in enumerate(previous_steps[-5:])
        )
        user_prompt = (
            f"Test case: {testcase_name or 'Unknown'}\n\n"
            f"Previous steps:\n{steps_text}\n\n"
            "What is the most logical next step? Return one step as JSON."
        )

        try:
            raw = create_chat_completion(system_prompt, user_prompt, max_tokens=400, temperature=0.4)
            step_data = _json.loads(raw[raw.find('{'):raw.rfind('}')+1])
            return jsonify({'step': step_data})
        except _AIServiceError as exc:
            return jsonify({'error': str(exc)}), 503
        except Exception as exc:
            return jsonify({'error': str(exc)}), 500

    return bp
