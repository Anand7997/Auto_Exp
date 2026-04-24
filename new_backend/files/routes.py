from __future__ import annotations

from flask import Blueprint, Response, jsonify, request, send_from_directory
from flask_socketio import emit, join_room, leave_room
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


from common.auth_context import get_current_user, get_current_user_email
from common.db import fetch_legacy_teststeps_table, fetch_teststeps_for_testcase


VALID_BRD_UPLOAD_MODES = {"brd-generation", "direct-implementation"}


def _normalize_brd_upload_mode(raw_value):
    value = str(raw_value or "").strip().lower()
    if value in {"", "ai", "brd", "brd_generation", "brd-generation"}:
        return "brd-generation"
    if value in {"direct", "direct_implementation", "direct-implementation"}:
        return "direct-implementation"
    return None


def _find_testcase_for_mapping(cursor, testcase_name: str, testcase_id=None, actor=None):
    actor_email = getattr(actor, "email", None)
    is_admin = bool(actor and getattr(actor, "role", None) == "Admin")

    def _fetch_one(where_clause: str, *params):
        query = f"SELECT id, name FROM [dbo].[TestCases] WHERE {where_clause}"
        query_params = list(params)
        if actor_email and not is_admin:
            query += " AND owner_email = ?"
            query_params.append(actor_email)
        cursor.execute(query, tuple(query_params))
        return cursor.fetchone()

    if testcase_id is not None:
        match = _fetch_one("id = ?", testcase_id)
        if match:
            return match

    normalized_name = (testcase_name or "").strip()
    if not normalized_name:
        return None

    match = _fetch_one("name = ?", normalized_name)
    if match:
        return match

    return _fetch_one("LOWER(name) = LOWER(?)", normalized_name)


def create_files_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('files', __name__)

    @bp.before_request
    def _enforce_auth():
        if request.method == "OPTIONS":
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route('/api/brd/upload', methods=['POST'])
    def upload_brd_file():
        """Upload BRD file and store in database"""
        try:
            # Ensure BRD table exists
            create_brd_table_if_not_exists()
            
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            # Check if file is present
            if 'file' not in request.files:
                return jsonify({'error': 'No file provided'}), 400
    
            file = request.files['file']
            if file.filename == '':
                return jsonify({'error': 'No file selected'}), 400
    
            # Get file type from form data
            file_type = request.form.get('file_type', 'document')
            if file_type not in ['document', 'pdf', 'excel']:
                return jsonify({'error': 'Invalid file type'}), 400

            upload_mode = _normalize_brd_upload_mode(
                request.form.get('upload_mode') or request.form.get('type')
            )
            if upload_mode not in VALID_BRD_UPLOAD_MODES:
                return jsonify({'error': 'Invalid upload mode'}), 400
    
            # Get name and description from form data
            name = request.form.get('name', '').strip()
            description = request.form.get('description', '').strip()
    
            if not name:
                return jsonify({'error': 'Name is required'}), 400
    
            # Validate file extension based on type
            allowed_extensions = {
                'document': ['.doc', '.docx'],
                'pdf': ['.pdf'],
                'excel': ['.xlsx', '.xls']
            }
    
            file_ext = '.' + file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
            if file_ext not in allowed_extensions[file_type]:
                return jsonify({'error': f'Invalid file extension for {file_type} type'}), 400
    
            # Generate unique filename
            import uuid
            unique_filename = f"{uuid.uuid4()}_{file.filename}"
    
            # Create uploads directory if it doesn't exist
            uploads_dir = os.path.join(os.getcwd(), 'uploads', 'brd')
            os.makedirs(uploads_dir, exist_ok=True)
    
            # Save file
            file_path = os.path.join(uploads_dir, unique_filename)
            file.save(file_path)
    
            # Get file size
            file_size = os.path.getsize(file_path)
    
            # Store in database
            conn = get_db_connection()
            cursor = conn.cursor()
    
            cursor.execute("""
                INSERT INTO BRD (file_name, file_type, upload_mode, [type], original_name, file_path, file_size, uploaded_by, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, file_type, upload_mode, upload_mode, file.filename, file_path, file_size, user_email, description))
    
            brd_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
    
            conn.commit()
            conn.close()
    
            return jsonify({
                'success': True,
                'message': 'BRD file uploaded successfully',
                'brd_id': brd_id,
                'file_name': name,
                'original_name': file.filename,
                'file_type': file_type,
                'upload_mode': upload_mode,
                'type': upload_mode,
                'file_size': file_size
            }), 201
    
        except Exception as e:
            print(f"[ERROR] BRD upload failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/brd/files', methods=['GET'])
    def get_brd_files():
        """Get list of uploaded BRD files"""
        try:
            create_brd_table_if_not_exists()
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()

            upload_mode = _normalize_brd_upload_mode(
                request.args.get('upload_mode') or request.args.get('type')
            )
            query = """
                SELECT id, file_name, file_type, upload_mode, [type], original_name, file_size, uploaded_by, uploaded_at, status
                FROM BRD
                WHERE uploaded_by = ?
            """
            params = [user_email]
            if upload_mode:
                query += " AND (upload_mode = ? OR [type] = ?)"
                params.extend([upload_mode, upload_mode])
            query += " ORDER BY uploaded_at DESC"
    
            cursor.execute(query, tuple(params))
    
            files = []
            for row in cursor.fetchall():
                files.append({
                    'id': row[0],
                    'file_name': row[1],
                    'file_type': row[2],
                    'upload_mode': row[3] or row[4] or 'brd-generation',
                    'type': row[4] or row[3] or 'brd-generation',
                    'original_name': row[5],
                    'file_size': row[6],
                    'uploaded_by': row[7],
                    'uploaded_at': format_timestamp(row[8]) if row[8] else None,
                    'status': row[9]
                })
    
            conn.close()
            return jsonify({'files': files}), 200
    
        except Exception as e:
            print(f"[ERROR] Get BRD files failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/brd/download/<int:file_id>', methods=['GET'])
    def download_brd_file(file_id):
        """Download BRD file"""
        try:
            create_brd_table_if_not_exists()
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            upload_mode = _normalize_brd_upload_mode(
                request.args.get('upload_mode') or request.args.get('type')
            )
            query = """
                SELECT file_path, original_name, uploaded_by, upload_mode, [type]
                FROM BRD
                WHERE id = ? AND uploaded_by = ?
            """
            params = [file_id, user_email]
            if upload_mode:
                query += " AND (upload_mode = ? OR [type] = ?)"
                params.extend([upload_mode, upload_mode])
    
            cursor.execute(query, tuple(params))
    
            row = cursor.fetchone()
            conn.close()
    
            if not row:
                return jsonify({'error': 'File not found or access denied'}), 404
    
            file_path, original_name, uploaded_by, stored_upload_mode, stored_type = row
    
            if not os.path.exists(file_path):
                return jsonify({'error': 'File not found on disk'}), 404
    
            return send_from_directory(
                os.path.dirname(file_path),
                os.path.basename(file_path),
                as_attachment=True,
                download_name=original_name
            )
    
        except Exception as e:
            print(f"[ERROR] BRD download failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/brd/delete/<int:file_id>', methods=['DELETE'])
    def delete_brd_file(file_id):
        """Delete BRD file"""
        try:
            create_brd_table_if_not_exists()
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            upload_mode = _normalize_brd_upload_mode(
                request.args.get('upload_mode') or request.args.get('type')
            )
    
            # Get file info and verify ownership
            query = """
                SELECT file_path, original_name, uploaded_by, upload_mode, [type]
                FROM BRD
                WHERE id = ? AND uploaded_by = ?
            """
            params = [file_id, user_email]
            if upload_mode:
                query += " AND (upload_mode = ? OR [type] = ?)"
                params.extend([upload_mode, upload_mode])
            cursor.execute(query, tuple(params))
    
            row = cursor.fetchone()
    
            if not row:
                conn.close()
                return jsonify({'error': 'File not found or access denied'}), 404
    
            file_path, original_name, uploaded_by, stored_upload_mode, stored_type = row
    
            # Delete file from disk if it exists
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    print(f"[BRD_DELETE] Deleted file from disk: {file_path}")
                except Exception as e:
                    print(f"[WARNING] Could not delete file from disk: {str(e)}")
    
            # Delete record from database
            cursor.execute("DELETE FROM BRD WHERE id = ?", (file_id,))
            conn.commit()
            conn.close()
    
            print(f"[SUCCESS] BRD file deleted: {original_name} (ID: {file_id})")
    
            return jsonify({
                'success': True,
                'message': 'BRD file deleted successfully',
                'file_id': file_id,
                'file_name': original_name
            }), 200
    
        except Exception as e:
            print(f"[ERROR] BRD delete failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/extension/download', methods=['GET'])
    def download_chrome_extension():
        """Create and download the Chrome extension as a zip."""
        try:
            backend_dir = os.path.dirname(os.path.abspath(__file__))
            extension_dir = os.path.abspath(os.path.join(backend_dir, '..', 'chrome-extension'))
    
            if not os.path.isdir(extension_dir):
                return jsonify({'error': f'Extension directory not found: {extension_dir}'}), 404
    
            memory_file = io.BytesIO()
            with zipfile.ZipFile(memory_file, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, _, files in os.walk(extension_dir):
                    for filename in files:
                        file_path = os.path.join(root, filename)
                        rel_path = os.path.relpath(file_path, extension_dir)
                        zipf.write(file_path, rel_path)
    
            memory_file.seek(0)
            return Response(
                memory_file.getvalue(),
                mimetype='application/zip',
                headers={
                    'Content-Disposition': 'attachment; filename=chrome-extension.zip',
                    'Cache-Control': 'no-store'
                }
            )
        except Exception as e:
            print(f"[ERROR] Extension download failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    

    @bp.route('/api/excel-files/upload', methods=['POST'])
    def upload_excel_file():
        """Upload Excel file and store in Values table"""
        try:
            # Get user email from JWT or form data
            user_email = request.form.get('user_email') or get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            # No user authentication required for Excel upload
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
    
            # Check if file is present
            if 'file' not in request.files:
                conn.close()
                return jsonify({'error': 'No file provided'}), 400
    
            file = request.files['file']
            if file.filename == '':
                conn.close()
                return jsonify({'error': 'No file selected'}), 400
    
            # Validate file extension
            allowed_extensions = ['.xlsx', '.xls']
            file_ext = '.' + file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
            if file_ext not in allowed_extensions:
                conn.close()
                return jsonify({'error': 'Invalid file type. Only .xlsx and .xls files are allowed'}), 400
    
            # Generate unique filename
            import uuid
            unique_filename = f"{uuid.uuid4()}_{file.filename}"
    
            # Create uploads directory if it doesn't exist
            uploads_dir = os.path.join(os.getcwd(), 'uploads', 'excel_values')
            os.makedirs(uploads_dir, exist_ok=True)
    
            # Save file
            file_path = os.path.join(uploads_dir, unique_filename)
            file.save(file_path)
    
            # Get file size
            file_size = os.path.getsize(file_path)
    
            # Store in Values table
            cursor.execute("""
                INSERT INTO [Values] (file_name, original_name, file_path, file_size, uploaded_by)
                VALUES (?, ?, ?, ?, ?)
            """, (unique_filename, file.filename, file_path, file_size, user_email))
    
            file_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
    
            conn.commit()
            conn.close()
    
            print(f"[EXCEL_UPLOAD] File uploaded: {file.filename} (ID: {file_id}) by {user_email}")
    
            return jsonify({
                'success': True,
                'message': 'Excel file uploaded successfully',
                'file_id': file_id,
                'file_name': unique_filename,
                'original_name': file.filename,
                'file_size': file_size
            }), 201
    
        except Exception as e:
            print(f"[ERROR] Excel file upload failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/excel-files', methods=['GET'])
    def get_excel_files():
        """Get list of uploaded Excel files for the current user"""
        try:
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
    
            cursor.execute("""
                SELECT id, file_name, original_name, file_size, uploaded_by, uploaded_at, status
                FROM [Values]
                WHERE uploaded_by = ? AND status = 'Active'
                ORDER BY uploaded_at DESC
            """, (user_email,))
    
            files = []
            for row in cursor.fetchall():
                files.append({
                    'id': row[0],
                    'file_name': row[1],
                    'original_name': row[2],
                    'file_size': row[3],
                    'uploaded_by': row[4],
                    'uploaded_at': format_timestamp(row[5]) if row[5] else None,
                    'status': row[6]
                })
    
            conn.close()
    
            return jsonify({'files': files}), 200
    
        except Exception as e:
            print(f"[ERROR] Get Excel files failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    def _get_excel_sheets_metadata(file_path):
        """Return sheet metadata for an Excel file."""
        if not file_path or not os.path.exists(file_path):
            return []
    
        sheets = []
    
        try:
            import pandas as pd
            xls = pd.ExcelFile(file_path)
            for sheet_name in xls.sheet_names:
                row_count = 0
                try:
                    df = xls.parse(sheet_name, header=0)
                    row_count = 0 if df is None else len(df)
                except Exception:
                    row_count = 0
                sheets.append({'name': sheet_name, 'row_count': row_count})
            return sheets
        except Exception as pandas_err:
            print(f"[EXCEL_SHEETS] Pandas metadata read failed, trying openpyxl: {pandas_err}")
    
        try:
            from openpyxl import load_workbook
            workbook = load_workbook(file_path, data_only=True, read_only=True)
            try:
                for sheet_name in workbook.sheetnames:
                    sheet = workbook[sheet_name]
                    rows = list(sheet.iter_rows(values_only=True))
                    row_count = max(len(rows) - 1, 0) if rows else 0
                    sheets.append({'name': sheet_name, 'row_count': row_count})
            finally:
                workbook.close()
        except Exception as openpyxl_err:
            print(f"[EXCEL_SHEETS] openpyxl metadata read failed: {openpyxl_err}")
    
        return sheets
    
    @bp.route('/api/excel-files/<int:file_id>/sheets', methods=['GET'])
    def get_excel_file_sheets(file_id):
        """Get list of sheet names for an uploaded Excel file."""
        try:
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
    
            cursor.execute("""
                SELECT file_path, original_name, uploaded_by
                FROM [Values]
                WHERE id = ? AND status = 'Active'
            """, (file_id,))
            file_row = cursor.fetchone()
            conn.close()
    
            if not file_row:
                return jsonify({'error': 'File not found'}), 404
    
            file_path, original_name, uploaded_by = file_row
            if uploaded_by != user_email:
                return jsonify({'error': 'Access denied'}), 403
    
            sheets = _get_excel_sheets_metadata(file_path)
            if not sheets:
                return jsonify({'error': 'No sheets found in Excel file'}), 400
    
            return jsonify({
                'success': True,
                'file_id': file_id,
                'file_name': original_name,
                'sheets': sheets
            }), 200
        except Exception as e:
            print(f"[ERROR] Get Excel sheets failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/excel-files/<int:file_id>/parse', methods=['GET'])
    def parse_excel_file(file_id):
        """Parse Excel file and extract values for test execution"""
        try:
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
    
            # Get file info and verify ownership
            cursor.execute("""
                SELECT file_path, original_name, uploaded_by
                FROM [Values]
                WHERE id = ? AND status = 'Active'
            """, (file_id,))
    
            file_row = cursor.fetchone()
            conn.close()
    
            if not file_row:
                return jsonify({'error': 'File not found'}), 404
    
            file_path, original_name, uploaded_by = file_row
    
            # Verify ownership
            if uploaded_by != user_email:
                return jsonify({'error': 'Access denied'}), 403
    
            # Check if file exists
            if not os.path.exists(file_path):
                return jsonify({'error': 'File not found on disk'}), 404
    
            # Parse Excel file
            try:
                selected_sheet_name_param = (request.args.get('sheet_name') or '').strip()
                headers = []
                values = []
                sheet_name = None
                available_sheets = []
                row_count = 0
                parser_used = None
                pandas_error = None
    
                def _normalize_excel_value(cell_value):
                    if cell_value is None:
                        return ''
                    if hasattr(cell_value, 'item'):
                        try:
                            cell_value = cell_value.item()
                        except Exception:
                            pass
                    if hasattr(cell_value, 'isoformat'):
                        try:
                            return cell_value.isoformat()
                        except Exception:
                            pass
                    return str(cell_value).strip()
    
                def _build_dataset_values(header_texts, active_indices, active_row_indices, read_cell_value):
                    dataset_values = []
                    logical_row_count = len(active_row_indices)
                    derived_row_count = logical_row_count
    
                    for col_position, actual_col_idx in enumerate(active_indices):
                        selected_header = header_texts[col_position] if col_position < len(header_texts) else ''
                        selected_header_clean = re.sub(r'\.\d+$', '', str(selected_header).strip())
                        header_is_url = bool(re.match(r'^https?://', selected_header_clean, re.IGNORECASE))
    
                        col_dict = {}
                        visual_step_count = logical_row_count + (1 if header_is_url else 0)
                        derived_row_count = max(derived_row_count, visual_step_count)
    
                        for step_idx in range(visual_step_count):
                            step_key = f"step_{step_idx + 1}"
                            if header_is_url and step_idx == 0:
                                cell_value = selected_header_clean
                            else:
                                row_idx = step_idx - 1 if header_is_url else step_idx
                                raw_value = read_cell_value(row_idx, actual_col_idx) if row_idx >= 0 else ''
                                cell_value = _normalize_excel_value(raw_value)
                            col_dict[step_key] = cell_value
    
                        dataset_values.append(col_dict)
    
                    return dataset_values, derived_row_count
    
                # Primary path: pandas (fast and preserves existing behavior)
                try:
                    import pandas as pd
    
                    excel_data = pd.read_excel(file_path, sheet_name=None, header=0)
                    if excel_data:
                        available_sheets = list(excel_data.keys())
                        # Auto-pick first non-empty sheet with active dataset columns unless a sheet is explicitly selected.
                        selected_sheet_name = None
                        selected_df = None
                        selected_active_col_indices = []
    
                        if selected_sheet_name_param:
                            if selected_sheet_name_param not in excel_data:
                                return jsonify({
                                    'error': f"Sheet '{selected_sheet_name_param}' not found",
                                    'available_sheets': available_sheets
                                }), 400
                            selected_sheet_name = selected_sheet_name_param
                            selected_df = excel_data[selected_sheet_name]
                            for col_idx in range(selected_df.shape[1]):
                                header_value = selected_df.columns[col_idx]
                                header_text = '' if pd.isna(header_value) else str(header_value).strip()
                                col_series = selected_df.iloc[:, col_idx]
                                has_non_empty_data = any(
                                    (not pd.isna(v)) and str(v).strip() != ''
                                    for v in col_series.tolist()
                                )
                                if header_text != '' or has_non_empty_data:
                                    selected_active_col_indices.append(col_idx)
                            if not selected_active_col_indices and selected_df is not None:
                                selected_active_col_indices = list(range(selected_df.shape[1]))
                        else:
                            for candidate_sheet_name, candidate_df in excel_data.items():
                                if candidate_df is None or candidate_df.empty:
                                    continue
    
                                candidate_active_cols = []
                                for col_idx in range(candidate_df.shape[1]):
                                    header_value = candidate_df.columns[col_idx]
                                    header_text = '' if pd.isna(header_value) else str(header_value).strip()
                                    col_series = candidate_df.iloc[:, col_idx]
                                    has_non_empty_data = any(
                                        (not pd.isna(v)) and str(v).strip() != ''
                                        for v in col_series.tolist()
                                    )
                                    if header_text != '' or has_non_empty_data:
                                        candidate_active_cols.append(col_idx)
    
                                if candidate_active_cols:
                                    selected_sheet_name = candidate_sheet_name
                                    selected_df = candidate_df
                                    selected_active_col_indices = candidate_active_cols
                                    break
    
                            if selected_sheet_name is None:
                                # Fallback: keep old behavior if no sheet has active columns.
                                selected_sheet_name = list(excel_data.keys())[0]
                                selected_df = excel_data[selected_sheet_name]
                                selected_active_col_indices = list(range(selected_df.shape[1])) if selected_df is not None else []
    
                        sheet_name = selected_sheet_name
                        df = selected_df
    
                        if not df.empty:
                            parser_used = 'pandas'
    
                            # Keep only active columns (actual dataset columns).
                            active_col_indices = selected_active_col_indices
                            active_row_indices = []
                            for row_idx in range(len(df)):
                                has_non_empty_data = False
                                for actual_col_idx in active_col_indices:
                                    cell_value = df.iloc[row_idx, actual_col_idx]
                                    if not pd.isna(cell_value) and str(cell_value).strip() != '':
                                        has_non_empty_data = True
                                        break
                                if has_non_empty_data:
                                    active_row_indices.append(row_idx)
    
                            headers = []
                            for col_idx in active_col_indices:
                                header_value = df.columns[col_idx]
                                if pd.isna(header_value) or str(header_value).strip() == '':
                                    headers.append(f'Unnamed: {col_idx}')
                                else:
                                    headers.append(str(header_value).strip())
    
                            def _read_cell_pandas(row_idx, actual_col_idx):
                                if row_idx < 0 or row_idx >= len(active_row_indices):
                                    return ''
                                actual_row_idx = active_row_indices[row_idx]
                                cell_value = df.iloc[actual_row_idx, actual_col_idx]
                                if pd.isna(cell_value):
                                    return ''
                                return cell_value
    
                            values, row_count = _build_dataset_values(
                                headers,
                                active_col_indices,
                                active_row_indices,
                                _read_cell_pandas
                            )
                except Exception as e:
                    pandas_error = str(e)
    
                # Fallback path: openpyxl (handles environments where pandas import is broken)
                if not values:
                    from openpyxl import load_workbook
    
                    workbook = load_workbook(file_path, data_only=True, read_only=True)
                    try:
                        if not workbook.sheetnames:
                            return jsonify({'error': 'No sheets found in Excel file'}), 400
                        available_sheets = list(workbook.sheetnames)
    
                        # Auto-pick first non-empty sheet with active dataset columns unless a sheet is explicitly selected.
                        raw_headers = []
                        data_rows = []
                        active_col_indices = []
                        selected = False
                        if selected_sheet_name_param:
                            if selected_sheet_name_param not in workbook.sheetnames:
                                return jsonify({
                                    'error': f"Sheet '{selected_sheet_name_param}' not found",
                                    'available_sheets': available_sheets
                                }), 400
                            sheet_name = selected_sheet_name_param
                            sheet = workbook[sheet_name]
                            rows = list(sheet.iter_rows(values_only=True))
                            if not rows:
                                return jsonify({'error': 'Excel sheet is empty'}), 400
                            candidate_raw_headers = list(rows[0])
                            candidate_data_rows = rows[1:]
                            candidate_active_cols = []
                            for col_idx, header_value in enumerate(candidate_raw_headers):
                                header_text = '' if header_value is None else str(header_value).strip()
                                has_non_empty_data = any(
                                    (col_idx < len(row_values)) and
                                    (row_values[col_idx] is not None) and
                                    str(row_values[col_idx]).strip() != ''
                                    for row_values in candidate_data_rows
                                )
                                if header_text != '' or has_non_empty_data:
                                    candidate_active_cols.append(col_idx)
                            raw_headers = candidate_raw_headers
                            data_rows = candidate_data_rows
                            active_col_indices = candidate_active_cols if candidate_active_cols else list(range(len(raw_headers)))
                            selected = True
                        else:
                            for candidate_sheet_name in workbook.sheetnames:
                                sheet = workbook[candidate_sheet_name]
                                rows = list(sheet.iter_rows(values_only=True))
                                if not rows:
                                    continue
    
                                candidate_raw_headers = list(rows[0])
                                candidate_data_rows = rows[1:]
                                candidate_active_cols = []
                                for col_idx, header_value in enumerate(candidate_raw_headers):
                                    header_text = '' if header_value is None else str(header_value).strip()
                                    has_non_empty_data = any(
                                        (col_idx < len(row_values)) and
                                        (row_values[col_idx] is not None) and
                                        str(row_values[col_idx]).strip() != ''
                                        for row_values in candidate_data_rows
                                    )
                                    if header_text != '' or has_non_empty_data:
                                        candidate_active_cols.append(col_idx)
    
                                if candidate_active_cols:
                                    sheet_name = candidate_sheet_name
                                    raw_headers = candidate_raw_headers
                                    data_rows = candidate_data_rows
                                    active_col_indices = candidate_active_cols
                                    selected = True
                                    break
    
                            if not selected:
                                # Fallback: keep old behavior if no sheet has active columns.
                                sheet_name = workbook.sheetnames[0]
                                sheet = workbook[sheet_name]
                                rows = list(sheet.iter_rows(values_only=True))
                                if not rows:
                                    return jsonify({'error': 'Excel sheet is empty'}), 400
                                raw_headers = list(rows[0])
                                data_rows = rows[1:]
                                active_col_indices = list(range(len(raw_headers)))
    
                        if not raw_headers:
                            return jsonify({'error': 'No columns found in Excel file'}), 400
    
                        parser_used = 'openpyxl'
                        active_row_indices = []
                        for row_idx, row_values in enumerate(data_rows):
                            has_non_empty_data = any(
                                (actual_col_idx < len(row_values))
                                and (row_values[actual_col_idx] is not None)
                                and str(row_values[actual_col_idx]).strip() != ''
                                for actual_col_idx in active_col_indices
                            )
                            if has_non_empty_data:
                                active_row_indices.append(row_idx)
    
                        headers = []
                        for col_idx in active_col_indices:
                            header_value = raw_headers[col_idx] if col_idx < len(raw_headers) else None
                            if header_value is None or str(header_value).strip() == '':
                                headers.append(f'Unnamed: {col_idx}')
                            else:
                                headers.append(str(header_value).strip())
    
                        def _read_cell_openpyxl(row_idx, actual_col_idx):
                            if row_idx < 0 or row_idx >= len(active_row_indices):
                                return ''
                            actual_row_idx = active_row_indices[row_idx]
                            row_values = data_rows[actual_row_idx]
                            if actual_col_idx >= len(row_values):
                                return ''
                            return row_values[actual_col_idx]
    
                        values, row_count = _build_dataset_values(
                            headers,
                            active_col_indices,
                            active_row_indices,
                            _read_cell_openpyxl
                        )
                    finally:
                        workbook.close()
    
                if len(headers) < 1:
                    return jsonify({'error': 'No columns found in Excel file'}), 400
    
                if len(values) < 1:
                    return jsonify({'error': 'No data columns found in Excel file'}), 400
    
                print(f"[EXCEL_PARSE] Successfully parsed {len(values)} columns (data sets) from {original_name}")
                print(f"[EXCEL_PARSE] Headers (Column Names): {headers}")
                print(f"[EXCEL_PARSE] Data Sets (Columns) Count: {len(values)}")
                print(f"[EXCEL_PARSE] Steps per Data Set: {row_count} (rows in Excel)")
                if parser_used == 'openpyxl' and pandas_error:
                    print(f"[EXCEL_PARSE] Pandas unavailable, used openpyxl fallback: {pandas_error}")
    
                return jsonify({
                    'success': True,
                    'file_id': file_id,
                    'file_name': original_name,
                    'sheet_name': sheet_name,
                    'headers': headers,
                    'values': values,
                    'total_rows': row_count,
                    'parsing_mode': 'columns',
                    'data_sets': len(values),
                    'field_count': len(headers),
                    'steps_per_set': row_count,
                    'parser_used': parser_used,
                    'available_sheets': available_sheets
                }), 200
    
            except Exception as parse_error:
                print(f"[EXCEL_PARSE_ERROR] Failed to parse {original_name}: {str(parse_error)}")
                return jsonify({'error': f'Failed to parse Excel file: {str(parse_error)}'}), 400
    
        except Exception as e:
            print(f"[ERROR] Parse Excel file failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/excel-files/<int:file_id>', methods=['DELETE'])
    def delete_excel_file(file_id):
        """Delete an uploaded Excel file"""
        try:
            # Get user email from JWT
            user_email = get_current_user_email()
            if not user_email:
                return jsonify({'error': 'Authentication required'}), 401
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
    
            # Get file info and verify ownership
            cursor.execute("""
                SELECT file_path, original_name, uploaded_by
                FROM [Values]
                WHERE id = ? AND status = 'Active'
            """, (file_id,))
    
            file_row = cursor.fetchone()
    
            if not file_row:
                conn.close()
                return jsonify({'error': 'File not found'}), 404
    
            file_path, original_name, uploaded_by = file_row
    
            # Verify ownership
            if uploaded_by != user_email:
                conn.close()
                return jsonify({'error': 'Access denied'}), 403
    
            # Mark file as inactive in database
            cursor.execute("""
                UPDATE [Values]
                SET status = 'Inactive'
                WHERE id = ?
            """, (file_id,))
    
            conn.commit()
    
            # Try to delete physical file if it exists
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
                    print(f"[EXCEL_DELETE] Physical file deleted: {file_path}")
            except Exception as file_error:
                print(f"[WARNING] Failed to delete physical file {file_path}: {str(file_error)}")
                # Continue anyway since database record is marked inactive
    
            conn.close()
    
            print(f"[EXCEL_DELETE] File deleted: {original_name} (ID: {file_id}) by {user_email}")
    
            return jsonify({
                'success': True,
                'message': 'File deleted successfully',
                'file_id': file_id
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Delete Excel file failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    

    @bp.route('/api/testcases/<testcase_name>/mapped-excel', methods=['GET'])
    def get_mapped_excel_sheet(testcase_name):
        """Get the mapped Excel sheet name for a test case"""
        try:
            actor = get_current_user()
            # URL decode the testcase_name
            testcase_name = unquote(testcase_name).strip()
            print(f"[GET_EXCEL] Fetching mapped Excel for test case: '{testcase_name}'")
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)

            testcase_id = request.args.get('testcaseId', type=int)
            testcase = _find_testcase_for_mapping(cursor, testcase_name, testcase_id=testcase_id, actor=actor)

            # If still not found, list all test case names for debugging
            if not testcase:
                cursor.execute("SELECT TOP 20 id, name FROM [dbo].[TestCases]")
                all_cases = cursor.fetchall()
                print(f"[GET_EXCEL] No test case found for '{testcase_name}'")
                print(f"[GET_EXCEL] Available test cases: {[(tc[1]) for tc in all_cases]}")

            if testcase:
                testcase_id = testcase[0]
                actual_testcase_name = testcase[1]
                cursor.execute("""
                    SELECT em.excel_file_id, em.sheet_name, em.data_sets, v.original_name, v.file_path
                    FROM [dbo].[ExcelMapping] em
                    LEFT JOIN [dbo].[Values] v ON v.id = em.excel_file_id
                    WHERE em.testcase_id = ?
                """, (testcase_id,))
                mapping_row = cursor.fetchone()
                if mapping_row:
                    excel_file_id = mapping_row[0]
                    mapped_sheet_name = mapping_row[1] or ''
                    data_sets = mapping_row[2] if mapping_row[2] is not None else 0
                    mapped_file = mapping_row[3] or ''
                    mapped_file_path = mapping_row[4] if len(mapping_row) > 4 else None
                    available_sheets = [sheet['name'] for sheet in _get_excel_sheets_metadata(mapped_file_path)]
                    print(f"[GET_EXCEL] [OK] Found mapping: file_id='{excel_file_id}', sheet='{mapped_sheet_name}'")
                else:
                    print(f"[GET_EXCEL] [FAIL] No Excel mapping found for testcase_id: {testcase_id}")
                    conn.close()
                    return jsonify({'excelSheetName': '', 'found': False, 'dataSets': 0}), 200
                
                # Also attempt to detect configured value sets stored in the test steps (non-placeholder literal values)
                configured_values_list = []
                try:
                    # Attempt to resolve project/module for table name
                    cursor_meta = get_db_connection().cursor()
                    cursor_meta.execute("""
                        SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                               COALESCE(m.module_name, 'Unknown') as module_name
                        FROM [dbo].[TestCases] tc
                        LEFT JOIN [dbo].[Modules] m ON tc.module_id = m.id
                        LEFT JOIN [dbo].[Projects] p1 ON tc.project_id = p1.id
                        LEFT JOIN [dbo].[Projects] p2 ON m.project_id = p2.id
                        WHERE tc.id = ?
                    """, (testcase_id,))
                    meta = cursor_meta.fetchone()
                    if meta:
                        proj_name = meta[0]
                        mod_name = meta[1]
                        try:
                            step_rows = fetch_teststeps_for_testcase(cursor_meta, int(testcase_id))
                            if not step_rows:
                                table_name = generate_unique_table_name(proj_name, mod_name, actual_testcase_name)
                                step_rows = fetch_legacy_teststeps_table(cursor_meta, table_name)
                            # If there are literal values (without placeholders) assume at least one configured dataset
                            for r in step_rows:
                                val = (r.get('values') if isinstance(r, dict) else None) or ''
                                if isinstance(val, str) and ('{{' not in val and '}}' not in val):
                                    configured_values_list = ['configured']
                                    break
                        except Exception as step_err:
                            print(f"[GET_EXCEL] Could not read test steps for configured values: {step_err}")
                    cursor_meta.close()
                except Exception as cfg_err:
                    print(f"[GET_EXCEL] Error detecting configured values: {cfg_err}")
    
                excel_sheet_to_return = mapped_sheet_name if (mapped_sheet_name and mapped_sheet_name.strip() != '') else mapped_file
                conn.close()
                return jsonify({
                    'excelSheetName': excel_sheet_to_return,
                    'found': True,
                    'dataSets': data_sets,
                    'configuredValues': configured_values_list,
                    'excelFileId': excel_file_id,
                    'availableSheets': available_sheets
                }), 200
            else:
                print(f"[GET_EXCEL] [FAIL] No test case found with name: '{testcase_name}'")
                conn.close()
                return jsonify({'excelSheetName': '', 'found': False, 'dataSets': 0}), 200
                
        except Exception as e:
            print(f"[ERROR] Failed to get mapped Excel sheet: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e), 'found': False}), 500
    
    @bp.route('/api/testcases/<testcase_name>/mapped-excel', methods=['POST'])
    def update_mapped_excel_sheet(testcase_name):
        """Update the mapped Excel sheet name for a test case"""
        try:
            actor = get_current_user()
            # URL decode the testcase_name
            testcase_name = unquote(testcase_name).strip()
            print(f"[UPDATE_EXCEL] Received POST request for testcase_name: '{testcase_name}'")
            
            data = request.get_json() or {}
            testcase_id = data.get('testcaseId') if isinstance(data, dict) else None
            excel_file_id = data.get('excelFileId')
            sheet_name = data.get('sheetName') or data.get('excelSheetName') or ''
            data_sets = data.get('dataSets')
            
            print(f"[UPDATE_EXCEL] Updating test case '{testcase_name}' with Excel file_id: '{excel_file_id}', sheet: '{sheet_name}'")
            
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
            if not table_exists(cursor, 'TestCases'):
                conn.close()
                return jsonify({'error': "Table [dbo].[TestCases] does not exist or is not accessible."}), 500
            
            existing_testcase = _find_testcase_for_mapping(cursor, testcase_name, testcase_id=testcase_id, actor=actor)

            if not existing_testcase:
                print(f"[UPDATE_EXCEL] Test case '{testcase_name}' not found; refusing to recreate it from Excel mapping")
                conn.close()
                return jsonify({'error': 'Test case not found'}), 404

            actual_testcase_id = existing_testcase[0]
            actual_testcase_name = existing_testcase[1]
            print(f"[UPDATE_EXCEL] [OK] Test case found with id: {actual_testcase_id}, actual name: '{actual_testcase_name}'")
    
            actual_testcase_id = existing_testcase[0]
            if not excel_file_id or not sheet_name:
                conn.close()
                return jsonify({'error': 'excelFileId and sheetName are required'}), 400
    
            # Resolve file name for legacy compatibility columns on TestCases
            cursor.execute("""
                SELECT original_name
                FROM [dbo].[Values]
                WHERE id = ? AND status = 'Active'
            """, (excel_file_id,))
            file_row = cursor.fetchone()
            mapped_excel_file_name = file_row[0] if file_row and file_row[0] else None
            if not mapped_excel_file_name:
                conn.close()
                return jsonify({'error': f'Active Excel file not found for id {excel_file_id}'}), 400
    
            # Upsert mapping (one per testcase)
            cursor.execute("""
                IF EXISTS (SELECT 1 FROM [dbo].[ExcelMapping] WHERE testcase_id = ?)
                BEGIN
                    UPDATE [dbo].[ExcelMapping]
                    SET excel_file_id = ?, sheet_name = ?, data_sets = ?, updated_at = GETDATE()
                    WHERE testcase_id = ?
                END
                ELSE
                BEGIN
                    INSERT INTO [dbo].[ExcelMapping] (testcase_id, excel_file_id, sheet_name, data_sets)
                    VALUES (?, ?, ?, ?)
                END
            """, (actual_testcase_id, excel_file_id, sheet_name, data_sets, actual_testcase_id, actual_testcase_id, excel_file_id, sheet_name, data_sets))
            # Keep legacy columns in sync because local execution flow still reads from TestCases.
            cursor.execute("""
                UPDATE [dbo].[TestCases]
                SET mapped_excel_file_name = ?, mapped_excel_sheet_name = ?
                WHERE id = ?
            """, (mapped_excel_file_name, sheet_name, actual_testcase_id))
            conn.commit()
            
            # Verify the update - use case-insensitive query
            cursor.execute("""
                SELECT em.testcase_id, em.excel_file_id, em.sheet_name
                FROM [dbo].[ExcelMapping] em
                WHERE em.testcase_id = ?
            """, (actual_testcase_id,))
            
            verify_result = cursor.fetchone()
            if verify_result:
                verified_id = verify_result[0]
                verified_file_id = verify_result[1]
                verified_sheet = verify_result[2]
                print(f"[UPDATE_EXCEL] [OK] Verification - Test case ID: {verified_id}, File ID: '{verified_file_id}', Sheet: '{verified_sheet}'")
            else:
                print(f"[UPDATE_EXCEL] [FAIL] Verification - Could not find test case after update")
            
            conn.close()
            
            return jsonify({'success': True, 'message': 'Excel mapping updated successfully', 'excelFileId': excel_file_id, 'sheetName': sheet_name}), 200
                
        except Exception as e:
            print(f"[ERROR] Failed to update mapped Excel sheet: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases/<testcase_name>/mapped-excel', methods=['DELETE'])
    def delete_mapped_excel_sheet(testcase_name):
        """Delete the mapped Excel sheet mapping for a test case"""
        try:
            actor = get_current_user()
            # URL decode the testcase_name
            testcase_name = unquote(testcase_name).strip()
            print(f"[DELETE_EXCEL] Received DELETE request for testcase_name: '{testcase_name}'")
            
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_excel_mapping_infrastructure(conn)
            if not table_exists(cursor, 'TestCases'):
                conn.close()
                return jsonify({'success': False, 'error': "Table [dbo].[TestCases] does not exist or is not accessible."}), 500
            
            testcase_id = request.args.get('testcaseId', type=int)
            existing_testcase = _find_testcase_for_mapping(cursor, testcase_name, testcase_id=testcase_id, actor=actor)

            if not existing_testcase:
                print(f"[DELETE_EXCEL] Test case '{testcase_name}' not found")
                conn.close()
                return jsonify({'success': False, 'error': 'Test case not found'}), 404
            
            actual_testcase_id = existing_testcase[0]
            actual_testcase_name = existing_testcase[1]
            
            print(f"[DELETE_EXCEL] [OK] Test case found with id: {actual_testcase_id}, actual name: '{actual_testcase_name}'")
            
            # Delete mapping
            cursor.execute("""
                DELETE FROM [dbo].[ExcelMapping] WHERE testcase_id = ?
            """, (actual_testcase_id,))
            
            rows_affected = cursor.rowcount
            print(f"[DELETE_EXCEL] Rows affected: {rows_affected}")
            cursor.execute("""
                UPDATE [dbo].[TestCases]
                SET mapped_excel_file_name = NULL, mapped_excel_sheet_name = NULL
                WHERE id = ?
            """, (actual_testcase_id,))
            conn.commit()
            
            # Verify the deletion
            cursor.execute("""
                SELECT testcase_id FROM [dbo].[ExcelMapping] WHERE testcase_id = ?
            """, (actual_testcase_id,))
            
            verify_result = cursor.fetchone()
            if verify_result:
                print(f"[DELETE_EXCEL] [FAIL] Verification - Excel mapping still exists for testcase_id: '{actual_testcase_id}'")
            else:
                print(f"[DELETE_EXCEL] [OK] Verification - Excel mapping removed for testcase_id: '{actual_testcase_id}'")
            
            conn.close()
            
            return jsonify({'success': True, 'message': 'Excel mapping deleted successfully'}), 200
                
        except Exception as e:
            print(f"[ERROR] Failed to delete mapped Excel sheet: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500

    return bp
