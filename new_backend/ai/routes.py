from __future__ import annotations

from flask import Blueprint, Response, jsonify, request, send_from_directory
from flask_socketio import emit, join_room, leave_room
import importlib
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


from ai.ai_authoring_service import _normalize_generated_steps, _summarize_page_object_catalog
from ai.service import AIServiceError, create_chat_completion, create_streaming_completion, generate_test_value
from common.auth_context import get_current_user, get_current_user_email, is_preflight_request
from common.db import insert_teststep
from reporting.traceability_service import record_requirement_traceability_links


VALID_BRD_UPLOAD_MODES = {"brd-generation", "direct-implementation"}


def _normalize_generation_mode(raw_value):
    value = str(raw_value or "").strip().lower()
    if value in {"", "ai", "brd", "brd_generation", "brd-generation"}:
        return "ai"
    if value in {"direct", "direct_implementation", "direct-implementation"}:
        return "direct"
    return None


def _normalize_brd_upload_mode(raw_value):
    value = str(raw_value or "").strip().lower()
    if value in {"", "ai", "brd", "brd_generation", "brd-generation"}:
        return "brd-generation"
    if value in {"direct", "direct_implementation", "direct-implementation"}:
        return "direct-implementation"
    return None


def _normalize_direct_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _is_direct_header_row(line):
    normalized = _normalize_direct_text(line).lower()
    if not normalized:
        return False
    return "test case" in normalized and ("step" in normalized or "description" in normalized)


def _split_direct_step_lines(value):
    text = str(value or "").replace("\r", "\n")
    parts = []
    for chunk in re.split(r"\n+|(?=\s*\d+[\.\)])|[;|]+", text):
        normalized = _normalize_direct_text(re.sub(r"^\s*\d+[\.\)]\s*", "", chunk))
        if normalized:
            parts.append(normalized)
    return parts


def _append_direct_steps(testcase, step_lines):
    if testcase is None:
        return
    seen = {
        _normalize_direct_text(step["description"]).lower()
        for step in testcase.get("test_steps", [])
        if step.get("description")
    }
    for line in step_lines:
        normalized = _normalize_direct_text(line)
        if not normalized or normalized.lower() in seen:
            continue
        testcase.setdefault("test_steps", []).append(
            {
                "step_no": len(testcase.get("test_steps", [])) + 1,
                "description": normalized,
                "expected_result": "",
            }
        )
        seen.add(normalized.lower())


def _finalize_direct_testcase(testcase):
    if not testcase:
        return None
    testcase["name"] = _normalize_direct_text(testcase.get("name"))
    testcase["description"] = _normalize_direct_text(testcase.get("description"))
    testcase["priority"] = testcase.get("priority") or "Medium"
    testcase["suite_type"] = testcase.get("suite_type") or "regression"
    if not testcase["name"] or not testcase.get("test_steps"):
        return None
    for index, step in enumerate(testcase["test_steps"], start=1):
        step["step_no"] = index
        step["description"] = _normalize_direct_text(step.get("description"))
    return testcase


def _extract_direct_testcases_from_rows(rows):
    testcases = []
    current = None
    last_name = ""
    for row in rows:
        name = _normalize_direct_text(row.get("name"))
        description = _normalize_direct_text(row.get("description"))
        steps = []
        for key in ("steps", "expected_result"):
            if row.get(key):
                steps.extend(_split_direct_step_lines(row.get(key)))
        if name:
            if current and name.lower() == last_name.lower():
                if len(description) > len(current.get("description", "")):
                    current["description"] = description
            else:
                finalized = _finalize_direct_testcase(current)
                if finalized:
                    testcases.append(finalized)
                current = {
                    "name": name,
                    "description": description,
                    "priority": "Medium",
                    "suite_type": "regression",
                    "test_steps": [],
                }
                last_name = name
        elif current and description and len(description) > len(current.get("description", "")):
            current["description"] = description
        _append_direct_steps(current, steps)

    finalized = _finalize_direct_testcase(current)
    if finalized:
        testcases.append(finalized)
    return testcases


def _extract_direct_rows_from_text(text):
    rows = []
    current = None
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line or _is_direct_header_row(line):
            continue
        parts = [part.strip() for part in re.split(r"\t+|\s{2,}|\|", line) if part.strip()]
        if len(parts) >= 3:
            current = {
                "name": parts[0],
                "description": parts[1],
                "steps": " ".join(parts[2:]),
                "expected_result": "",
            }
            rows.append(current)
            continue
        testcase_match = re.match(r"^(?:tc[\w\-]*\s*[:\-]?\s*)?([^:]+?)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if testcase_match and len(line) < 220:
            current = {
                "name": testcase_match.group(1),
                "description": "",
                "steps": testcase_match.group(2),
                "expected_result": "",
            }
            rows.append(current)
            continue
        if current:
            current["steps"] = f"{current.get('steps', '')}\n{line}".strip()
    return rows


def _extract_direct_testcases_from_doc(file_path):
    import docx

    doc = docx.Document(file_path)
    text_parts = [para.text for para in doc.paragraphs if para.text and para.text.strip()]
    return _extract_direct_testcases_from_rows(_extract_direct_rows_from_text("\n".join(text_parts)))


def _extract_direct_testcases_from_pdf(file_path):
    text_chunks = []
    try:
        pdfplumber = importlib.import_module("pdfplumber")
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                text_chunks.append(page.extract_text() or "")
    except Exception:
        import PyPDF2

        with open(file_path, "rb") as file_handle:
            pdf_reader = PyPDF2.PdfReader(file_handle)
            for page in pdf_reader.pages:
                text_chunks.append(page.extract_text() or "")
    return _extract_direct_testcases_from_rows(_extract_direct_rows_from_text("\n".join(text_chunks)))


def _extract_direct_testcases_from_excel(file_path):
    rows = []
    openpyxl_error = None
    pandas_error = None

    try:
        from openpyxl import load_workbook

        workbook = load_workbook(filename=file_path, read_only=True, data_only=True)
        for sheet in workbook.worksheets:
            header_map = None
            for values in sheet.iter_rows(values_only=True):
                normalized_values = [_normalize_direct_text(value) for value in values]
                non_empty_values = [value for value in normalized_values if value]
                if not non_empty_values:
                    continue

                lowered_values = [value.lower() for value in normalized_values]
                if header_map is None:
                    candidate_map = {}
                    for index, lowered in enumerate(lowered_values):
                        if not lowered:
                            continue
                        if "test case" in lowered and "name" in lowered:
                            candidate_map["name"] = index
                        elif ("description" in lowered or "desc" in lowered) and "step" not in lowered:
                            candidate_map["description"] = index
                        elif "step" in lowered:
                            candidate_map["steps"] = index
                        elif "expected" in lowered:
                            candidate_map["expected_result"] = index
                    if "name" in candidate_map and "steps" in candidate_map:
                        header_map = candidate_map
                        continue

                if header_map:
                    row = {
                        "name": normalized_values[header_map["name"]] if header_map.get("name") is not None and header_map["name"] < len(normalized_values) else "",
                        "description": normalized_values[header_map["description"]] if header_map.get("description") is not None and header_map["description"] < len(normalized_values) else "",
                        "steps": normalized_values[header_map["steps"]] if header_map.get("steps") is not None and header_map["steps"] < len(normalized_values) else "",
                        "expected_result": normalized_values[header_map["expected_result"]] if header_map.get("expected_result") is not None and header_map["expected_result"] < len(normalized_values) else "",
                    }
                else:
                    row = {
                        "name": normalized_values[0] if len(normalized_values) > 0 else "",
                        "description": normalized_values[1] if len(normalized_values) > 1 else "",
                        "steps": normalized_values[2] if len(normalized_values) > 2 else "",
                        "expected_result": " | ".join(value for value in normalized_values[3:] if value),
                    }

                if any(row.values()):
                    rows.append(row)
    except Exception as exc:
        openpyxl_error = exc

    if not rows:
        try:
            import pandas as pd

            workbook = pd.read_excel(file_path, sheet_name=None, header=None)
            for _, df in workbook.items():
                for row_values in df.fillna("").itertuples(index=False):
                    normalized_values = [_normalize_direct_text(value) for value in row_values]
                    if not any(normalized_values):
                        continue
                    rows.append({
                        "name": normalized_values[0] if len(normalized_values) > 0 else "",
                        "description": normalized_values[1] if len(normalized_values) > 1 else "",
                        "steps": normalized_values[2] if len(normalized_values) > 2 else "",
                        "expected_result": " | ".join(value for value in normalized_values[3:] if value),
                    })
        except Exception as exc:
            pandas_error = exc

    testcases = _extract_direct_testcases_from_rows(rows)
    if testcases:
        return testcases

    if openpyxl_error:
        raise openpyxl_error
    if pandas_error:
        raise pandas_error
    return []


def _merge_direct_testcases(testcases):
    merged = {}
    ordered = []
    for testcase in testcases:
        finalized = _finalize_direct_testcase(testcase)
        if not finalized:
            continue
        key = finalized["name"].strip().lower()
        if key not in merged:
            merged[key] = {
                "name": finalized["name"],
                "description": finalized.get("description", ""),
                "priority": finalized.get("priority", "Medium"),
                "suite_type": finalized.get("suite_type", "regression"),
                "test_steps": [],
            }
            ordered.append(merged[key])
        elif len(finalized.get("description", "")) > len(merged[key].get("description", "")):
            merged[key]["description"] = finalized["description"]
        _append_direct_steps(merged[key], [step.get("description") for step in finalized.get("test_steps", [])])

    return [_finalize_direct_testcase(item) for item in ordered if _finalize_direct_testcase(item)]


def _extract_json_payload(raw_text):
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()
    if not cleaned:
        raise ValueError("AI response was empty after cleanup")

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        json_start = cleaned.find("{")
        json_end = cleaned.rfind("}") + 1
        if json_start == -1 or json_end <= json_start:
            raise ValueError(f"Invalid JSON response from OpenAI: {cleaned[:200]}...")
        try:
            return json.loads(cleaned[json_start:json_end])
        except json.JSONDecodeError:
            decoder = json.JSONDecoder()
            testcases_key_match = re.search(r'"testcases"\s*:\s*\[', cleaned)
            if not testcases_key_match:
                raise ValueError(f"Invalid JSON response from OpenAI: {cleaned[:200]}...")

            cursor = testcases_key_match.end()
            salvaged_testcases = []
            while cursor < len(cleaned):
                while cursor < len(cleaned) and cleaned[cursor] in " \r\n\t,":
                    cursor += 1
                if cursor >= len(cleaned) or cleaned[cursor] == "]":
                    break
                try:
                    testcase_obj, next_cursor = decoder.raw_decode(cleaned, cursor)
                except json.JSONDecodeError:
                    break
                if isinstance(testcase_obj, dict):
                    salvaged_testcases.append(testcase_obj)
                cursor = next_cursor

            if salvaged_testcases:
                print(f"[WARNING] Salvaged {len(salvaged_testcases)} testcase(s) from a malformed AI JSON response")
                return {"testcases": salvaged_testcases}

            raise ValueError(f"Invalid JSON response from OpenAI: {cleaned[:200]}...")


def _extract_requirement_text_from_excel(file_path, original_name):
    sections = [f"Requirement spreadsheet: {original_name}"]
    parsed_any = False
    pandas_error = None

    try:
        import pandas as pd

        workbook = pd.read_excel(file_path, sheet_name=None, header=None)
        for sheet_name, df in workbook.items():
            if df.empty:
                continue
            sections.append(f"Sheet: {sheet_name}")
            for row in df.fillna("").itertuples(index=False):
                values = [_normalize_direct_text(cell) for cell in row if _normalize_direct_text(cell)]
                if values:
                    sections.append(" | ".join(values))
                    parsed_any = True
    except Exception as exc:
        pandas_error = exc

    if not parsed_any:
        from openpyxl import load_workbook

        workbook = load_workbook(filename=file_path, read_only=True, data_only=True)
        for sheet in workbook.worksheets:
            sections.append(f"Sheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                values = [_normalize_direct_text(cell) for cell in row if _normalize_direct_text(cell)]
                if values:
                    sections.append(" | ".join(values))
                    parsed_any = True

    if not parsed_any and pandas_error:
        raise pandas_error

    return "\n".join(sections).strip()


def _build_generation_summary(testcases, model_used):
    testcase_count = len(testcases)
    total_steps = sum(len(tc.get("test_steps", [])) for tc in testcases)
    average_steps = round(total_steps / testcase_count, 1) if testcase_count else 0
    suite_types = sorted({str(tc.get("suite_type") or "").strip() for tc in testcases if str(tc.get("suite_type") or "").strip()})
    priorities = sorted({str(tc.get("priority") or "").strip() for tc in testcases if str(tc.get("priority") or "").strip()})
    combined_text = " ".join(
        _normalize_direct_text(
            " ".join(
                [
                    tc.get("name", ""),
                    tc.get("description", ""),
                    " ".join(step.get("description", "") for step in tc.get("test_steps", [])),
                    " ".join(step.get("expected_result", "") for step in tc.get("test_steps", [])),
                ]
            )
        ).lower()
        for tc in testcases
    )

    coverage_signals = {
        "negative": any(token in combined_text for token in ["negative", "invalid", "error", "failure", "exception"]),
        "boundary": any(token in combined_text for token in ["boundary", "limit", "minimum", "maximum", "range"]),
        "validation": any(token in combined_text for token in ["validate", "validation", "required", "mandatory", "format"]),
        "workflow": any(token in combined_text for token in ["workflow", "journey", "process", "submit", "approve", "navigation"]),
        "security": any(token in combined_text for token in ["security", "authentication", "authorization", "access", "role", "permission"]),
        "integration": any(token in combined_text for token in ["integration", "api", "service", "external", "sync", "interface"]),
    }

    score = 0
    score += min(25, testcase_count * 4)
    score += min(20, total_steps)
    score += min(15, int(average_steps * 3))
    score += min(10, len(suite_types) * 3)
    score += min(5, len(priorities) * 2)
    score += sum(4 if present else 0 for present in coverage_signals.values())
    coverage_score = min(100, score)

    if coverage_score >= 85:
        coverage_rating = "Excellent"
    elif coverage_score >= 70:
        coverage_rating = "Strong"
    elif coverage_score >= 55:
        coverage_rating = "Moderate"
    else:
        coverage_rating = "Basic"

    return {
        "coverage_score": coverage_score,
        "coverage_rating": coverage_rating,
        "testcase_count": testcase_count,
        "teststep_count": total_steps,
        "average_steps_per_testcase": average_steps,
        "suite_types_used": suite_types,
        "priorities_used": priorities,
        "coverage_signals": coverage_signals,
        "model_used": model_used,
    }


def create_ai_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('ai', __name__)

    def _is_admin(actor=None) -> bool:
        actor = actor or get_current_user()
        return bool(actor and actor.role == "Admin")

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

    def _load_page_object_catalog(actor_email: str | None, is_admin: bool) -> list[dict[str, object]]:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            catalog: list[dict[str, object]] = []

            if _table_exists(cursor, "pages"):
                query = """
                    SELECT page_name, object_name, xpath
                    FROM pages
                """
                params: list[object] = []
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

    def _prepare_enriched_steps(
        raw_steps,
        *,
        known_page_objects: list[dict[str, object]],
        selected_model: str | None,
    ) -> list[dict[str, object]]:
        prepared_steps = []
        for index, step in enumerate(raw_steps or [], start=1):
            if not isinstance(step, dict):
                continue
            prepared_steps.append({
                "step_no": step.get("step_no") or index,
                "test_step_description": step.get("test_step_description") or step.get("description") or step.get("step_description") or "",
                "page": step.get("page") or "",
                "element_name": step.get("element_name") or step.get("object_name") or "",
                "action_type": step.get("action_type") or step.get("action") or "",
                "values": step.get("values") or step.get("value") or step.get("test_data") or "",
                "expected_result": step.get("expected_result") or "",
                "assertion_type": step.get("assertion_type") or "",
                "secondary_action": step.get("secondary_action") or "",
                "secondary_value": step.get("secondary_value") or "",
                "xpath": step.get("xpath") or "",
                "positional_hint": step.get("positional_hint") or "",
                "confidence": step.get("confidence") or step.get("confidence_score"),
            })

        enriched_steps = _normalize_generated_steps(
            prepared_steps,
            known_page_objects=known_page_objects,
            selected_model=selected_model,
        )
        if enriched_steps:
            return enriched_steps

        fallback_steps = []
        for index, step in enumerate(prepared_steps, start=1):
            description = str(step.get("test_step_description") or "").strip()
            if not description:
                continue
            fallback_steps.append({
                "step_no": int(step.get("step_no") or index),
                "test_step_description": description,
                "page": str(step.get("page") or "").strip(),
                "element_name": str(step.get("element_name") or "").strip(),
                "action_type": str(step.get("action_type") or "CLICK").strip().upper() or "CLICK",
                "assertion_type": str(step.get("assertion_type") or "").strip() or None,
                "secondary_action": str(step.get("secondary_action") or "").strip() or None,
                "secondary_value": str(step.get("secondary_value") or "").strip() or None,
                "xpath": str(step.get("xpath") or "").strip(),
                "values": str(step.get("values") or "").strip(),
                "expected_result": str(step.get("expected_result") or "").strip(),
                "confidence": step.get("confidence"),
                "positional_hint": str(step.get("positional_hint") or "").strip(),
            })
        return fallback_steps

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route('/api/generate-testcases-from-brd', methods=['POST'])
    def generate_testcases_from_brd():
        """Generate test cases from BRD documents using the configured AI provider."""
    
        try:
            actor = get_current_user()
            create_brd_table_if_not_exists()
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400
    
            brd_files = data.get('brd_files', [])
            project_id = data.get('project_id')
            module_id = data.get('module_id')
            generation_mode = _normalize_generation_mode(data.get('generation_mode'))
            requested_upload_mode = _normalize_brd_upload_mode(data.get('upload_mode'))
            selected_model = str(data.get('selected_model') or '').strip() or None

            if not brd_files:
                return jsonify({'error': 'No BRD files selected'}), 400
    
            if not project_id or not module_id:
                return jsonify({'error': 'Project and module information required'}), 400
    
            # Get project and module details
            conn = get_db_connection()
            cursor = conn.cursor()
    
            project_module_query = """
                SELECT p.name as project_name, m.module_name
                FROM Projects p
                JOIN Modules m ON p.id = m.project_id
                WHERE p.id = ? AND m.id = ?
            """
            project_module_params = [project_id, module_id]
            if not _is_admin(actor):
                project_module_query += " AND p.owner_email = ? AND m.owner_email = ?"
                project_module_params.extend([user_email, user_email])
            cursor.execute(project_module_query, project_module_params)
    
            project_module = cursor.fetchone()
            if not project_module:
                conn.close()
                return jsonify({'error': 'Invalid project or module'}), 400
    
            project_name, module_name = project_module
            page_object_catalog = _load_page_object_catalog(user_email, _is_admin(actor))
            page_object_catalog_summary = _summarize_page_object_catalog(page_object_catalog)
    
            # Read BRD files content
            brd_content = ""
            excel_files = []  # Initialize here to collect Excel file data
            direct_testcases = []
            direct_import_errors = []
            resolved_upload_modes = set()
            selected_brd_sources = []
            for brd_file in brd_files:
                file_id = brd_file.get('id')
                if not file_id:
                    continue

                file_upload_mode = _normalize_brd_upload_mode(
                    brd_file.get('upload_mode') or brd_file.get('type') or requested_upload_mode
                )
                if file_upload_mode:
                    resolved_upload_modes.add(file_upload_mode)
    
                query = """
                    SELECT file_path, original_name, file_type, upload_mode, [type]
                    FROM BRD
                    WHERE id = ? AND uploaded_by = ?
                """
                params = [file_id, user_email]
                if file_upload_mode:
                    query += " AND (upload_mode = ? OR [type] = ?)"
                    params.extend([file_upload_mode, file_upload_mode])
                cursor.execute(query, tuple(params))
    
                file_row = cursor.fetchone()
                if file_row:
                    file_path, original_name, file_type, stored_upload_mode, stored_type = file_row
                    normalized_stored_mode = _normalize_brd_upload_mode(stored_upload_mode or stored_type)
                    selected_brd_sources.append({
                        "id": file_id,
                        "original_name": original_name,
                        "file_type": file_type,
                        "upload_mode": normalized_stored_mode or stored_upload_mode or stored_type,
                    })
                    if normalized_stored_mode:
                        resolved_upload_modes.add(normalized_stored_mode)
                    active_generation_mode = generation_mode or (
                        'direct' if normalized_stored_mode == 'direct-implementation' else 'ai'
                    )
    
                    if os.path.exists(file_path):
                        try:
                            # Read file content based on type
                            if active_generation_mode == 'direct' and file_type == 'pdf':
                                direct_testcases.extend(_extract_direct_testcases_from_pdf(file_path))
                            elif active_generation_mode == 'direct' and file_type == 'document':
                                direct_testcases.extend(_extract_direct_testcases_from_doc(file_path))
                            elif file_type == 'pdf':
                                import PyPDF2
                                with open(file_path, 'rb') as f:
                                    pdf_reader = PyPDF2.PdfReader(f)
                                    for page in pdf_reader.pages:
                                        brd_content += page.extract_text() + "\n"
                            elif file_type == 'document':
                                import docx
                                doc = docx.Document(file_path)
                                for para in doc.paragraphs:
                                    brd_content += para.text + "\n"
                            elif active_generation_mode == 'ai' and file_type == 'excel':
                                print(f"[BRD][EXCEL] Converting Excel BRD into requirement text: {original_name}")
                                brd_content += _extract_requirement_text_from_excel(file_path, original_name) + "\n"
                            elif file_type == 'excel':
                                print(f"[EXCEL] Processing Excel file: {original_name}")
                                try:
                                    excel_testcases = _extract_direct_testcases_from_excel(file_path)
                                except Exception as excel_error:
                                    print(f"[EXCEL] Error reading Excel file: {str(excel_error)}")
                                    error_text = str(excel_error)
                                    if "six.moves" in error_text:
                                        error_text = f"{error_text}. The backend Excel parser dependency `six` is missing."
                                    direct_import_errors.append(f"{original_name}: {error_text}")
                                    continue

                                excel_files.append({
                                    'file_name': original_name,
                                    'testcases': excel_testcases
                                })

                                print(f"[EXCEL] Successfully processed {len(excel_testcases)} test cases from {original_name}")
                                brd_content += f"\n--- Excel file {original_name} processed with {len(excel_testcases)} test cases ---\n\n"
                            else:
                                # For other file types, try to read as text
                                with open(file_path, 'r', encoding='utf-8') as f:
                                    brd_content += f.read() + "\n"
    
                            brd_content += f"\n--- End of {original_name} ---\n\n"
    
                        except Exception as e:
                            print(f"[WARNING] Could not read file {original_name}: {str(e)}")
                            if active_generation_mode == 'direct':
                                direct_import_errors.append(f"{original_name}: {str(e)}")
                            continue
    
            conn.close()
    
            if len(resolved_upload_modes) > 1:
                return jsonify({'error': 'Please select files from only one flow at a time'}), 400

            inferred_upload_mode = next(iter(resolved_upload_modes), None)
            if generation_mode is None:
                generation_mode = 'direct' if inferred_upload_mode == 'direct-implementation' else 'ai'

            # Check if we have Excel files with direct test case data
            print(f"[DEBUG] Excel files found: {len(excel_files)}")
            if generation_mode == 'direct':
                all_testcases = list(direct_testcases)
                for excel_file in excel_files:
                    all_testcases.extend(excel_file['testcases'])
                testcases = _merge_direct_testcases(all_testcases)
                if not testcases:
                    if direct_import_errors:
                        return jsonify({
                            'error': f"No valid structured test cases found. First parser issue: {direct_import_errors[0]}"
                        }), 400
                    return jsonify({'error': 'No valid structured test cases found in the selected files'}), 400
            elif excel_files:
                print(f"[EXCEL] Found {len(excel_files)} Excel files with direct test case data")
                # Use Excel data directly instead of AI generation
                all_testcases = []
                for excel_file in excel_files:
                    all_testcases.extend(excel_file['testcases'])
    
                if all_testcases:
                    print(f"[EXCEL] Using {len(all_testcases)} test cases directly from Excel files")
                    testcases = _merge_direct_testcases(all_testcases)
                else:
                    return jsonify({'error': 'No valid test cases found in Excel files. Please ensure your Excel has columns for Test Case names and Test Step descriptions.'}), 400
            else:
                # Use traditional BRD processing with AI for non-Excel files
                if not brd_content.strip():
                    return jsonify({'error': 'No readable content found in BRD files'}), 400
    
                ai_runtime = get_brd_runtime_config(selected_model)
    
                prompt = f"""
                Generate QA test cases from the following BRD content and return JSON only.

                SOURCE BRD FILES:
                {json.dumps(selected_brd_sources, default=str)[:2000]}

                KNOWN PAGE OBJECT REPOSITORY:
                {page_object_catalog_summary[:3000]}

                BRD CONTENT:
                {brd_content[:16000]}

                OUTPUT JSON SHAPE:
                {{
                  "testcases": [
                    {{
                      "name": "Short but specific testcase title",
                      "description": "Compact but detailed explanation of what is validated",
                      "priority": "High|Medium|Low",
                      "suite_type": "smoke|sanity|regression|general|automation|development",
                      "source_requirements": [
                        {{
                          "brd_id": 123,
                          "requirement_ref": "REQ-001",
                          "requirement_title": "Short requirement title",
                          "requirement_text": "Brief source requirement excerpt",
                          "confidence": 0.85
                        }}
                      ],
                      "test_steps": [
                        {{
                          "step_no": 1,
                          "description": "Concrete user or system action",
                          "page": "Page or screen name when known",
                          "element_name": "UI element name when known",
                          "action_type": "NAVIGATE|CLICK|TYPE|SELECT|VERIFY|WAIT|SCROLL",
                          "values": "Input or selection value when applicable",
                          "expected_result": "Observable validation result",
                          "positional_hint": "first|second|third|4th|5th or empty"
                        }}
                      ]
                    }}
                  ]
                }}

                RULES:
                1. Return valid JSON only.
                2. Generate 6 to 14 testcases depending on requirement depth.
                3. Each testcase must include 3 to 8 meaningful steps.
                4. Cover workflow, validation, negative, and boundary scenarios when supported by the BRD.
                5. Keep descriptions concise but detailed enough for implementation.
                6. For each testcase, include source_requirements linking it to the BRD requirement(s) it validates.
                7. Use brd_id values only from SOURCE BRD FILES. If no explicit requirement ID exists, create a stable ref like BRD-<brd_id>-REQ-001.
                8. Reuse page and element names from the KNOWN PAGE OBJECT REPOSITORY when they clearly match the requirement.
                9. Include action_type, values, and positional_hint whenever they can be inferred from the BRD.
                10. Do not invent fields outside the required JSON shape.
                """
    
                try:
                    ai_response = create_chat_completion(
                        "You are an expert QA engineer. Produce compact, implementation-ready JSON testcases from BRD content. The response must be valid JSON.",
                        prompt,
                        max_tokens=4000,
                        selected_model=selected_model,
                    )
    
                    # Check if response is None or empty
                    if not ai_response:
                        print("[ERROR] OpenAI returned empty response")
                        raise Exception("OpenAI returned an empty response")
    
                    ai_response = ai_response.strip()
    
                    # Handle potential empty response after stripping
                    if not ai_response:
                        print("[ERROR] OpenAI returned only whitespace")
                        raise Exception("OpenAI returned only whitespace")
    
                    print(f"[DEBUG] Raw AI response length: {len(ai_response)}")
                    print(f"[DEBUG] AI response starts with: {ai_response[:200]}...")
    
                    try:
                        generated_data = _extract_json_payload(ai_response)
                        print("[SUCCESS] Successfully parsed JSON response from OpenAI")
                    except json.JSONDecodeError as json_error:
                        print(f"[ERROR] JSON parsing failed: {str(json_error)}")
                        print(f"[DEBUG] Cleaned AI response: {ai_response[:500]}...")
                        raise Exception(f"Invalid JSON response from OpenAI: {ai_response[:200]}...")
    
                    testcases = generated_data.get('testcases', [])
    
                    if not testcases:
                        return jsonify({'error': 'No test cases generated'}), 500
    
                except AIServiceError as e:
                    print(f"[ERROR] AI provider error: {str(e)}")
                    return jsonify({'error': f'{ai_runtime.provider.capitalize()} provider error: {str(e)}'}), 500
                except Exception as e:
                    print(f"[ERROR] AI generation error: {str(e)}")
                    return jsonify({'error': f'AI generation error: {str(e)}'}), 500
    
            # Save generated test cases to database (for both Excel and AI-generated test cases)
            print(f"[SAVE] Starting to save {len(testcases) if 'testcases' in locals() else 'undefined'} test cases to database")
            if 'testcases' not in locals():
                print("[ERROR] testcases variable is not defined!")
                return jsonify({'error': 'testcases variable not defined'}), 500
            print(f"[SAVE] testcases content: {testcases[:2] if testcases else 'empty'}")  # Show first 2 items
            conn = get_db_connection()
            cursor = conn.cursor()
    
            generated_testcases = []
            model_used = ai_runtime.model if generation_mode == 'ai' else None
    
            for tc_data in testcases:
                    # Generate testcase_id
                    testcase_id = generate_testcase_id(project_name, module_name, tc_data['name'], conn)
                    enriched_steps = _prepare_enriched_steps(
                        tc_data.get('test_steps', []),
                        known_page_objects=page_object_catalog,
                        selected_model=selected_model,
                    )
                    tc_data['test_steps'] = enriched_steps
    
                    # Set defaults for Excel files (which may not have priority/suite_type)
                    priority = tc_data.get('priority', 'Medium')  # Default to Medium
                    suite_type = tc_data.get('suite_type', 'regression')  # Default to regression
    
                    # Create test case
                    cursor.execute("""
                        INSERT INTO TestCases (
                            testcase_id, name, description, project_id, module_id,
                            priority, status, suite_type, created_date
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 'Active', ?, GETDATE())
                    """, (
                        testcase_id,
                        tc_data['name'],
                        tc_data['description'],
                        project_id,
                        module_id,
                        priority,
                        suite_type
                    ))
    
                    # Get the inserted test case ID
                    cursor.execute("SELECT @@IDENTITY")
                    tc_db_id = cursor.fetchone()[0]
                    trace_links = record_requirement_traceability_links(
                        conn,
                        testcase_db_id=int(tc_db_id),
                        testcase_public_id=testcase_id,
                        testcase_name=tc_data['name'],
                        testcase_data=tc_data,
                        source_brd_files=selected_brd_sources,
                        project_id=project_id,
                        module_id=module_id,
                        actor_email=user_email,
                        generation_mode=generation_mode,
                        model_used=model_used,
                    )
    
                    # Insert test steps into the consolidated TestSteps table.
                    for step in tc_data.get('test_steps', []):
                        insert_teststep(
                            cursor,
                            testcase_id=int(tc_db_id),
                            step=step,
                        )
    
                    generated_testcases.append({
                        'id': tc_db_id,
                        'testcase_id': testcase_id,
                        'name': tc_data['name'],
                        'description': tc_data['description'],
                        'priority': priority,
                        'steps_count': len(tc_data.get('test_steps', [])),
                        'requirement_refs': [link["requirement_ref"] for link in trace_links],
                        'source_brd_ids': sorted({
                            link["brd_id"] for link in trace_links if link.get("brd_id") is not None
                        })
                    })
    
            conn.commit()
            conn.close()
    
            generation_summary = _build_generation_summary(testcases, model_used)

            return jsonify({
                    'success': True,
                    'message': f'Successfully generated {len(generated_testcases)} test cases from BRD documents',
                    'generated_testcases': generated_testcases,
                    'brd_files_processed': len(brd_files),
                    'generation_mode': generation_mode,
                    'model_used': model_used,
                    'generation_summary': generation_summary,
                    'traceability_links_created': sum(len(tc.get('requirement_refs', [])) for tc in generated_testcases)
                }), 200
    
        except Exception as e:
            print(f"[ERROR] Generate testcases from BRD failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    

    @bp.route('/api/ai/generate-test-value', methods=['POST'])
    def generate_test_value_route():
        try:
            data = request.get_json() or {}
            value, model = generate_test_value(
                element_name=str(data.get('element_name') or '').strip(),
                test_step_description=str(data.get('test_step_description') or '').strip(),
                action_type=str(data.get('action_type') or '').strip(),
                page=str(data.get('page') or '').strip(),
                selected_model=str(data.get('selected_model') or '').strip() or None,
            )
            return jsonify({
                'value': value,
                'source': 'ai',
                'model': model,
            })
        except AIServiceError as e:
            return jsonify({'error': str(e)}), 400
        except Exception as e:
            print(f"[ERROR] AI test value generation failed: {str(e)}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/api/ai/stream-generate', methods=['POST'])
    def stream_generate():
        """Stream AI response tokens via Server-Sent Events (SSE)."""
        if is_preflight_request():
            return Response(status=204)

        data = request.get_json(silent=True) or {}
        system_prompt = str(data.get('system_prompt') or '').strip()
        user_prompt = str(data.get('user_prompt') or '').strip()
        max_tokens = int(data.get('max_tokens') or 4000)
        temperature = float(data.get('temperature') or 0.3)
        selected_model = data.get('selected_model') or None

        if not system_prompt or not user_prompt:
            return jsonify({'error': 'system_prompt and user_prompt are required'}), 400

        def generate():
            try:
                yield from create_streaming_completion(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    selected_model=selected_model,
                )
            except AIServiceError as exc:
                import json as _json
                yield f"data: {_json.dumps({'error': str(exc)})}\n\n"
            except Exception as exc:
                import json as _json
                yield f"data: {_json.dumps({'error': str(exc)})}\n\n"

        from flask import stream_with_context
        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',
            },
        )

    @bp.route('/api/ai/chat', methods=['POST'])
    def ai_chat():
        """Multi-turn AI conversation with per-session memory."""
        if is_preflight_request():
            return jsonify({}), 204

        data = request.get_json(silent=True) or {}
        user_message = str(data.get('message') or '').strip()
        session_id = str(data.get('session_id') or 'default').strip()
        context = str(data.get('context') or '').strip()

        if not user_message:
            return jsonify({'error': 'message is required'}), 400

        try:
            from ai.workflow_engine.factory import get_memory_manager
            memory = get_memory_manager()
            memory.add_to_conversation(session_id, role='user', content=user_message)
            history = memory.get_conversation_history(session_id, max_messages=10)

            messages_text = '\n'.join(
                f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content']}"
                for m in history[:-1]
            )
            system_prompt = (
                "You are a helpful QA automation assistant. You help users design, analyze, and improve test cases. "
                "Keep answers concise and actionable."
                + (f"\n\nContext: {context}" if context else "")
            )
            user_prompt = (
                (f"Conversation so far:\n{messages_text}\n\n" if messages_text else "")
                + f"User: {user_message}"
            )

            reply = create_chat_completion(
                system_prompt, user_prompt,
                max_tokens=1000, temperature=0.5,
            )
            memory.add_to_conversation(session_id, role='assistant', content=reply)
            return jsonify({'reply': reply, 'session_id': session_id})

        except AIServiceError as exc:
            return jsonify({'error': str(exc)}), 503
        except Exception as exc:
            return jsonify({'error': str(exc)}), 500

    return bp
