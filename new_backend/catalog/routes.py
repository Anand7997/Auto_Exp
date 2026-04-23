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

from catalog.design_routes import register_reusable_design_routes
from catalog.design_service import (
    ensure_reusable_design_schema,
    record_governed_object_version,
    sync_impacted_testcases_for_governed_objects,
)
from ai.ai_authoring_service import ai_suggest_impacted_tests
from ai.service import AIServiceError
from common.auth_context import get_current_user, get_current_user_email, is_preflight_request, require_auth
from common.db import get_db_connection as shared_get_db_connection
from common.runtime_helpers import resolve_testcase_storage_metadata


def create_catalog_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('catalog', __name__)
    workspace_schema_ready = False

    # In-memory staging for page objects (not persisted to DB)
    PAGE_OBJECTS_STAGING = {}

    def _current_actor():
        actor = get_current_user()
        if not actor:
            raise PermissionError("Authentication required")
        return actor

    def _build_ai_impact_payload(page_name: str, changed_objects: list[dict]) -> dict:
        return {
            "page_name": page_name,
            "changed_objects": [
                {
                    "object_name": item.get("object_name"),
                    "old_object_name": item.get("old_object_name") or item.get("object_name"),
                    "old_xpath": item.get("old_xpath"),
                    "new_xpath": item.get("new_xpath") or item.get("xpath"),
                    "affected_testcase_count": len(item.get("affected_testcases") or []),
                    "module_usage_count": item.get("module_usage_count"),
                }
                for item in changed_objects
            ],
        }

    def _maybe_ai_impact_suggestion(page_name: str, changed_objects: list[dict], payload: dict) -> tuple[dict, str | None]:
        if not changed_objects:
            return {}, None
        wants_ai = bool(payload.get("include_ai_impact") or payload.get("ai_impact") or payload.get("ai_suggest_impact"))
        if not wants_ai:
            return {}, None
        try:
            return ai_suggest_impacted_tests(
                page_name=page_name,
                changed_objects=changed_objects,
                selected_model=str(payload.get("selected_model") or "") or None,
            ), None
        except AIServiceError as exc:
            return {}, str(exc)
        except Exception as exc:
            return {}, str(exc)

    def _is_admin(actor=None) -> bool:
        actor = actor or get_current_user()
        return bool(actor and actor.role == "Admin")

    def ensure_workspace_catalog_schema(conn) -> None:
        nonlocal workspace_schema_ready
        if workspace_schema_ready:
            return

        cursor = conn.cursor()
        statements = [
            """
            IF OBJECT_ID('Projects', 'U') IS NOT NULL AND COL_LENGTH('Projects', 'owner_email') IS NULL
                ALTER TABLE Projects ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('Modules', 'U') IS NOT NULL AND COL_LENGTH('Modules', 'owner_email') IS NULL
                ALTER TABLE Modules ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('TestCases', 'U') IS NOT NULL AND COL_LENGTH('TestCases', 'owner_email') IS NULL
                ALTER TABLE TestCases ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('TestSuites', 'U') IS NOT NULL AND COL_LENGTH('TestSuites', 'owner_email') IS NULL
                ALTER TABLE TestSuites ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('CustomTestSuites', 'U') IS NOT NULL AND COL_LENGTH('CustomTestSuites', 'owner_email') IS NULL
                ALTER TABLE CustomTestSuites ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('pages_master', 'U') IS NOT NULL AND COL_LENGTH('pages_master', 'owner_email') IS NULL
                ALTER TABLE pages_master ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('pages_master', 'U') IS NOT NULL AND COL_LENGTH('pages_master', 'browser_url') IS NULL
                ALTER TABLE pages_master ADD browser_url NVARCHAR(1000) NULL
            """,
            """
            IF OBJECT_ID('pages', 'U') IS NOT NULL AND COL_LENGTH('pages', 'owner_email') IS NULL
                ALTER TABLE pages ADD owner_email NVARCHAR(255) NULL
            """,
            """
            IF OBJECT_ID('Modules', 'U') IS NOT NULL AND OBJECT_ID('Projects', 'U') IS NOT NULL
            BEGIN
                UPDATE m
                SET owner_email = p.owner_email
                FROM Modules m
                INNER JOIN Projects p ON p.id = m.project_id
                WHERE m.owner_email IS NULL AND p.owner_email IS NOT NULL
            END
            """,
            """
            IF OBJECT_ID('TestCases', 'U') IS NOT NULL
            BEGIN
                UPDATE tc
                SET owner_email = COALESCE(tc.owner_email, m.owner_email, p.owner_email)
                FROM TestCases tc
                LEFT JOIN Modules m ON m.id = tc.module_id
                LEFT JOIN Projects p ON p.id = tc.project_id
                WHERE tc.owner_email IS NULL
                  AND (m.owner_email IS NOT NULL OR p.owner_email IS NOT NULL)
            END
            """,
            """
            IF OBJECT_ID('TestSuites', 'U') IS NOT NULL AND OBJECT_ID('Modules', 'U') IS NOT NULL
            BEGIN
                UPDATE ts
                SET owner_email = m.owner_email
                FROM TestSuites ts
                INNER JOIN Modules m ON m.id = ts.module_id
                WHERE ts.owner_email IS NULL AND m.owner_email IS NOT NULL
            END
            """,
            """
            IF OBJECT_ID('pages', 'U') IS NOT NULL AND OBJECT_ID('pages_master', 'U') IS NOT NULL
            BEGIN
                UPDATE p
                SET owner_email = pm.owner_email
                FROM pages p
                INNER JOIN pages_master pm ON pm.page_name = p.page_name
                WHERE p.owner_email IS NULL AND pm.owner_email IS NOT NULL
            END
            """,
            """
            IF OBJECT_ID('Projects', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_Projects_OwnerEmail' AND object_id = OBJECT_ID('Projects')
            )
                CREATE INDEX IX_Projects_OwnerEmail ON Projects(owner_email)
            """,
            """
            IF OBJECT_ID('Modules', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_Modules_OwnerEmail_ProjectId' AND object_id = OBJECT_ID('Modules')
            )
                CREATE INDEX IX_Modules_OwnerEmail_ProjectId ON Modules(owner_email, project_id)
            """,
            """
            IF OBJECT_ID('TestCases', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_TestCases_OwnerEmail_ProjectModule' AND object_id = OBJECT_ID('TestCases')
            )
                CREATE INDEX IX_TestCases_OwnerEmail_ProjectModule ON TestCases(owner_email, project_id, module_id)
            """,
            """
            IF OBJECT_ID('TestSuites', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_TestSuites_OwnerEmail_ModuleId' AND object_id = OBJECT_ID('TestSuites')
            )
                CREATE INDEX IX_TestSuites_OwnerEmail_ModuleId ON TestSuites(owner_email, module_id)
            """,
            """
            IF OBJECT_ID('CustomTestSuites', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_CustomTestSuites_OwnerEmail' AND object_id = OBJECT_ID('CustomTestSuites')
            )
                CREATE INDEX IX_CustomTestSuites_OwnerEmail ON CustomTestSuites(owner_email)
            """,
            """
            IF OBJECT_ID('pages_master', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_pages_master_OwnerEmail' AND object_id = OBJECT_ID('pages_master')
            )
                CREATE INDEX IX_pages_master_OwnerEmail ON pages_master(owner_email)
            """,
            """
            IF OBJECT_ID('pages', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_pages_OwnerEmail_PageName' AND object_id = OBJECT_ID('pages')
            )
                CREATE INDEX IX_pages_OwnerEmail_PageName ON pages(owner_email, page_name)
            """,
        ]

        for statement in statements:
            cursor.execute(statement)

        conn.commit()
        workspace_schema_ready = True

    def _owned_row(cursor, table_name: str, id_column: str, record_id, select_columns: str = "*", actor=None):
        actor = actor or _current_actor()
        query = f"SELECT {select_columns} FROM {table_name} WHERE {id_column} = ?"
        params = [record_id]
        if not _is_admin(actor):
            query += " AND owner_email = ?"
            params.append(actor.email)
        cursor.execute(query, params)
        return cursor.fetchone()

    def _page_staging_key(page_name: str) -> str:
        actor = _current_actor()
        return f"{actor.email.lower()}::{page_name.strip()}"

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401
        if not workspace_schema_ready:
            conn = None
            try:
                conn = get_db_connection()
                ensure_workspace_catalog_schema(conn)
                ensure_reusable_design_schema(conn)
            finally:
                if conn:
                    conn.close()
    
    def ensure_extension_xpaths_table(conn) -> bool:
        """Ensure dbo.ExtensionXpaths and required columns/indexes exist."""
        cursor = conn.cursor()
    
        if not table_exists(cursor, 'ExtensionXpaths'):
            cursor.execute("""
                CREATE TABLE [dbo].[ExtensionXpaths] (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    element_name NVARCHAR(255) NOT NULL,
                    xpath NVARCHAR(MAX) NOT NULL,
                    page_name NVARCHAR(255) NULL,
                    created_at DATETIME DEFAULT GETDATE(),
                    session_id NVARCHAR(255) NULL,
                    user_email NVARCHAR(255) NULL
                )
            """)
        cursor.execute("""
            IF COL_LENGTH('dbo.ExtensionXpaths', 'xpath') IS NOT NULL AND COL_LENGTH('dbo.ExtensionXpaths', 'xpath') <> -1
            BEGIN
                ALTER TABLE [dbo].[ExtensionXpaths] ALTER COLUMN xpath NVARCHAR(MAX) NOT NULL;
            END
        """)
    
        cursor.execute("""
            IF COL_LENGTH('dbo.ExtensionXpaths', 'page_url') IS NULL
                ALTER TABLE [dbo].[ExtensionXpaths] ADD page_url NVARCHAR(1000) NULL
        """)
    
        cursor.execute("""
            IF COL_LENGTH('dbo.ExtensionXpaths', 'page_domain') IS NULL
                ALTER TABLE [dbo].[ExtensionXpaths] ADD page_domain NVARCHAR(255) NULL
        """)
    
        cursor.execute("""
            IF COL_LENGTH('dbo.ExtensionXpaths', 'user_email') IS NULL
                ALTER TABLE [dbo].[ExtensionXpaths] ADD user_email NVARCHAR(255) NULL
        """)
    
        cursor.execute("""
            UPDATE [dbo].[ExtensionXpaths]
            SET user_email = 'extension_user'
            WHERE user_email IS NULL OR LTRIM(RTRIM(user_email)) = ''
        """)
    
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'IX_ExtensionXpaths_SessionId'
                  AND object_id = OBJECT_ID(N'[dbo].[ExtensionXpaths]')
            )
                CREATE INDEX IX_ExtensionXpaths_SessionId ON [dbo].[ExtensionXpaths](session_id)
        """)
    
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'IX_ExtensionXpaths_SessionId_CreatedAt'
                  AND object_id = OBJECT_ID(N'[dbo].[ExtensionXpaths]')
            )
                CREATE INDEX IX_ExtensionXpaths_SessionId_CreatedAt ON [dbo].[ExtensionXpaths](session_id, created_at DESC)
        """)
    
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'IX_ExtensionXpaths_UserEmail_CreatedAt'
                  AND object_id = OBJECT_ID(N'[dbo].[ExtensionXpaths]')
            )
                CREATE INDEX IX_ExtensionXpaths_UserEmail_CreatedAt ON [dbo].[ExtensionXpaths](user_email, created_at DESC)
        """)
    
        conn.commit()
        return True
    
    def create_extension_xpaths_table():
        """Create ExtensionXpaths table if it doesn't exist"""
        try:
            conn = get_db_connection()
            ensure_extension_xpaths_table(conn)
    
            conn.commit()
            conn.close()
            print("[SUCCESS] ExtensionXpaths table created/verified")
        except Exception as e:
            print(f"[ERROR] Error creating ExtensionXpaths table: {str(e)}")
    
    def resolve_extension_user_email(data: dict | None = None) -> str:
        user_email = (
            get_current_user_email()
            or request.headers.get('X-User-Email')
            or (data or {}).get('user_email')
            or (data or {}).get('created_by')
            or 'extension_user'
        )
        user_email = str(user_email).strip()
        return user_email or 'extension_user'

    # ExtensionXpaths API endpoints
    @bp.route('/api/extension-xpaths', methods=['POST'])
    def store_extension_xpaths():
        """Store xpaths from extension to database - handles both single and batch xpaths"""
        try:
            print("[DEBUG] /api/extension-xpaths POST endpoint called")
            print(f"[DEBUG] Request method: {request.method}")
            print(f"[DEBUG] Request headers: {dict(request.headers)}")
            print(f"[DEBUG] Request data: {request.data}")
            print(f"[DEBUG] Request data type: {type(request.data)}")
            print(f"[DEBUG] Request data length: {len(request.data) if request.data else 0}")
    
            data = request.get_json()
            print(f"[DEBUG] Parsed JSON data: {data}")
            print(f"[DEBUG] Data type: {type(data)}")
            print(f"[DEBUG] Data keys: {list(data.keys()) if data and isinstance(data, dict) else 'Not a dict'}")
    
            # Add more detailed logging
            print(f"[DEBUG] Data keys: {list(data.keys()) if data else 'None'}")
            if data:
                for key, value in data.items():
                    print(f"[DEBUG] {key}: {value}")
    
            if not data:
                print("[ERROR] No data provided in request")
                return jsonify({'error': 'No data provided'}), 400
    
            # Handle both 'xpath' and 'xpaths' keys for flexibility
            xpaths_data = data.get('xpaths', [])
            print(f"[DEBUG] xpaths_data from 'xpaths' key: {xpaths_data}")
    
            if not xpaths_data and 'xpath' in data:
                # Single XPath case
                single_xpath = data.get('xpath', '')
                print(f"[DEBUG] Single xpath found: {single_xpath}")
                if single_xpath:
                    xpaths_data = [{
                        'element_name': data.get('element_name') or data.get('elementName') or data.get('object_name') or 'Captured Element',
                        'xpath': single_xpath,
                        'page_name': data.get('page_name', 'Unknown Page')
                    }]
                    print(f"[DEBUG] Created xpaths_data from single xpath: {xpaths_data}")
    
            session_id = data.get('session_id')
            user_email = resolve_extension_user_email(data)
            print(f"[DEBUG] session_id: {session_id}")
            print(f"[DEBUG] user_email: {user_email}")
    
            if not xpaths_data:
                print("[WARNING] No xpaths provided in request after processing")
                return jsonify({'error': 'No xpaths provided'}), 400
    
            print(f"[INFO] Storing {len(xpaths_data)} XPaths to database for session {session_id}")
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_extension_xpaths_table(conn)
    
            stored_xpaths = []
            for xpath_item in xpaths_data:
                # Handle both dict and string formats
                if isinstance(xpath_item, str):
                    element_name = 'Captured Element'
                    xpath = xpath_item
                    page_name = 'Unknown Page'
                    page_url = 'Unknown URL'
                    page_domain = 'Unknown Domain'
                else:
                    element_name = xpath_item.get('element_name') or xpath_item.get('elementName') or xpath_item.get('object_name') or 'Captured Element'
                    xpath = xpath_item.get('xpath', '')
                    page_name = xpath_item.get('page_name', 'Unknown Page')
                    page_url = xpath_item.get('page_url', 'Unknown URL')
                    page_domain = xpath_item.get('page_domain', 'Unknown Domain')
    
                # Extract element name from xpath if it's a text-based selector
                if xpath and xpath.strip():
                    # Check for pattern: //tag[contains(text(), "text")]
                    import re
                    match = re.search(r'//(\w+)\[contains\(text\(\),\s*"([^"]+)"\)\]', xpath)
                    if match:
                        tag_name = match.group(1)
                        text_content = match.group(2)
                        # Use the extracted text as element name if it's meaningful
                        if text_content and len(text_content.strip()) > 0:
                            element_name = text_content.strip()
                            print(f"[DEBUG] Extracted element name from xpath: '{element_name}'")
    
                if element_name and xpath and xpath.strip():
                    print(f"[DEBUG] Storing XPath: {xpath[:100]}... with element_name: '{element_name}'")
                    try:
                        # ? Use OUTPUT clause to get inserted data in one query
                        cursor.execute("""
                            DECLARE @NewId INT;
                            INSERT INTO [dbo].[ExtensionXpaths] (element_name, xpath, page_name, page_url, page_domain, session_id, user_email)
                            OUTPUT inserted.id, inserted.element_name, inserted.xpath, inserted.page_name, inserted.page_url, inserted.page_domain, inserted.created_at, inserted.session_id, inserted.user_email
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (element_name, xpath, page_name, page_url, page_domain, session_id, user_email))
                        
                        row = cursor.fetchone()
                        if row:
                            stored_xpaths.append({
                                'id': row[0],
                                'element_name': row[1],
                                'xpath': row[2],
                                'page_name': row[3],
                                'page_url': row[4],
                                'page_domain': row[5],
                                'created_at': format_timestamp(row[6]) if row[6] else None,
                                'session_id': row[7],
                                'user_email': row[8]
                            })
                            print(f"[SUCCESS] Stored XPath with ID {row[0]}")
                        else:
                            print(f"[WARNING] Could not get inserted row data")
                    except Exception as insert_error:
                        print(f"[ERROR] Failed to store individual xpath: {str(insert_error)}")
                        traceback.print_exc()
    
            conn.commit()
            conn.close()
    
            print(f"[SUCCESS] Stored {len(stored_xpaths)} XPaths to database")
    
            return jsonify({
                'success': True,
                'message': f'Successfully stored {len(stored_xpaths)} xpaths',
                'stored_count': len(stored_xpaths),
                'stored_xpaths': stored_xpaths,
                'session_id': session_id,
                'user_email': user_email
            }), 201
    
        except Exception as e:
            print(f"[ERROR] Store extension xpaths failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    
            @bp.route('/api/testcases/<testcase_name>/mapped-excel/debug', methods=['GET'])
            def get_mapped_excel_debug(testcase_name):
                """Debug endpoint: return mapped file info, file path and sheet names/row counts"""
                try:
                    testcase_name = unquote(testcase_name).strip()
                    print(f"[DEBUG_EXCEL] Fetching debug info for test case: '{testcase_name}'")
                    conn = get_db_connection()
                    cursor = conn.cursor()
    
                    # Ensure the mapped_excel_file_name column exists
                    cursor.execute("""
                        IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'mapped_excel_file_name')
                        ALTER TABLE TestCases ADD mapped_excel_file_name NVARCHAR(255)
                    """)
    
                    cursor.execute("""
                        SELECT id, mapped_excel_file_name
                        FROM TestCases
                        WHERE name = ?
                    """, (testcase_name,))
                    result = cursor.fetchone()
    
                    # case-insensitive fallback
                    if not result:
                        cursor.execute("""
                            SELECT id, mapped_excel_file_name
                            FROM TestCases
                            WHERE LOWER(name) = LOWER(?)
                        """, (testcase_name,))
                        result = cursor.fetchone()
    
                    if not result:
                        conn.close()
                        print(f"[DEBUG_EXCEL] No test case found for '{testcase_name}'")
                        return jsonify({'excelSheetName': '', 'found': False, 'dataSets': 0}), 200
    
                    mapped_file = result[1] or ''
                    print(f"[DEBUG_EXCEL] Mapped value for '{testcase_name}': '{mapped_file}'")
    
                    # Try to locate the file record in Values table
                    cursor2 = get_db_connection().cursor()
                    file_row = None
                    try:
                        cursor2.execute("""
                            SELECT id, file_path, original_name FROM [Values]
                            WHERE original_name = ? AND status = 'Active'
                            ORDER BY id DESC
                        """, (mapped_file,))
                        file_row = cursor2.fetchone()
                    except Exception as e:
                        print(f"[DEBUG_EXCEL] Error querying Values table: {e}")
    
                    file_id = None
                    file_path = None
                    sheet_names = []
                    sheet_row_counts = {}
                    data_sets = 0
    
                    if file_row:
                        file_id = file_row[0]
                        file_path = file_row[1]
                        print(f"[DEBUG_EXCEL] Found Values entry id={file_id}, path={file_path}")
                        try:
                            import pandas as pd
                            if file_path and os.path.exists(file_path):
                                xls = pd.ExcelFile(file_path)
                                sheet_names = xls.sheet_names
                                for s in sheet_names:
                                    try:
                                        df = xls.parse(s, header=0)
                                        row_count = len(df)
                                        sheet_row_counts[s] = row_count
                                        data_sets += row_count
                                    except Exception as e:
                                        print(f"[DEBUG_EXCEL] Could not parse sheet {s}: {e}")
                            else:
                                print(f"[DEBUG_EXCEL] File path does not exist: {file_path}")
                        except Exception as e:
                            print(f"[DEBUG_EXCEL] Pandas parse error: {e}")
    
                    cursor2.close()
                    cursor.close()
                    conn.close()
    
                    return jsonify({
                        'excelSheetName': mapped_file,
                        'found': True,
                        'dataSets': data_sets,
                        'file_id': file_id,
                        'file_path': file_path,
                        'sheet_names': sheet_names,
                        'sheet_row_counts': sheet_row_counts
                    }), 200
    
                except Exception as e:
                    print(f"[ERROR] Failed to get mapped Excel debug info: {str(e)}")
                    import traceback
                    traceback.print_exc()
                    return jsonify({'error': str(e), 'found': False}), 500
    
    @bp.route('/api/extension-xpaths', methods=['GET'])
    def get_extension_xpaths():
        """Get extension xpaths from database without deleting anything - with session_id filtering"""
        try:
            session_id = request.args.get('session_id')
            user_email = resolve_extension_user_email()
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_extension_xpaths_table(conn)
    
            # Always isolate by user, optionally narrow by session_id.
            if session_id:
                print(f"[DEBUG] Fetching XPaths for user_email: {user_email}, session_id: {session_id}")
                query = """
                    SELECT id, element_name, xpath, page_name, page_url, page_domain, created_at, session_id, user_email
                    FROM [dbo].[ExtensionXpaths]
                    WHERE user_email = ? AND session_id = ?
                    ORDER BY created_at ASC
                """
                params = [user_email, session_id]
            else:
                print(f"[DEBUG] Fetching all XPaths for user_email: {user_email}")
                query = """
                    SELECT id, element_name, xpath, page_name, page_url, page_domain, created_at, session_id, user_email
                    FROM [dbo].[ExtensionXpaths]
                    WHERE user_email = ?
                    ORDER BY created_at DESC
                """
                params = [user_email]
    
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            xpaths = []
            for row in rows:
                xpaths.append({
                    'id': row[0],
                    'element_name': row[1],
                    'xpath': row[2],
                    'page_name': row[3],
                    'page_url': row[4],
                    'page_domain': row[5],
                    'created_at': format_timestamp(row[6]) if row[6] else None,
                    'session_id': row[7],
                    'user_email': row[8]
                })
    
            conn.close()
    
            print(f"[INFO]  Returning {len(xpaths)} xpaths from database")
    
            return jsonify({
                'xpaths': xpaths,
                'total_count': len(xpaths),
                'user_email': user_email
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Get extension xpaths failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/extension-xpaths/reset', methods=['POST', 'DELETE'])
    def reset_extension_xpaths():
        """Reset/delete extension xpaths - only when user clicks the reset button"""
        try:
            data = request.get_json() if request.method == 'POST' else {}
            session_id = data.get('session_id') if data else request.args.get('session_id')
            user_email = resolve_extension_user_email(data)
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_extension_xpaths_table(conn)
    
            # Delete xpaths for current user, optionally narrowed by session_id
            delete_query = "DELETE FROM [dbo].[ExtensionXpaths] WHERE user_email = ?"
            params = [user_email]
    
            
            if session_id:
                delete_query += " AND session_id = ?"
                params.append(session_id)
    
            cursor.execute(delete_query, params)
            deleted_count = cursor.rowcount
            conn.commit()
            conn.close()
    
            print(f"[INFO] Reset: Deleted {deleted_count} xpaths for user {user_email}" +
                  (f" and session {session_id}" if session_id else ""))
    
            return jsonify({
                'success': True,
                'message': f'Successfully deleted {deleted_count} xpaths',
                'deleted_count': deleted_count
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Reset extension xpaths failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # NEW SESSION-SPECIFIC ENDPOINT - For fetching XPaths from a specific session
    @bp.route('/api/extension-xpaths/session/<session_id>', methods=['GET'])
    def get_extension_xpaths_by_session(session_id: str):
        """Get extension xpaths for a specific session from database"""
        try:
            user_email = resolve_extension_user_email()
            print(f"[INFO] Getting XPaths for user: {user_email}, session: {session_id}")
            
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_extension_xpaths_table(conn)
    
            query = """
                SELECT id, element_name, xpath, page_name, created_at, session_id, user_email
                FROM [dbo].[ExtensionXpaths]
                WHERE session_id = ? AND user_email = ?
                ORDER BY created_at DESC
            """
    
            cursor.execute(query, (session_id, user_email))
    
            xpaths = []
            for row in cursor.fetchall():
                xpaths.append({
                    'id': row[0],
                    'element_name': row[1],
                    'xpath': row[2],
                    'page_name': row[3],
                    'created_at': format_timestamp(row[4]) if row[4] else None,
                    'session_id': row[5],
                    'user_email': row[6]
                })
    
            conn.close()
    
            print(f"[INFO] Found {len(xpaths)} XPaths for session {session_id}")
    
            return jsonify({
                'xpaths': xpaths,
                'total_count': len(xpaths),
                'session_id': session_id
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Get extension xpaths by session failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    
    @bp.route('/api/extension-xpaths/clear', methods=['DELETE'])
    def clear_extension_xpaths():
        """Clear extension xpaths from database"""
        try:
            session_id = request.args.get('session_id')
            user_email = resolve_extension_user_email()
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_extension_xpaths_table(conn)
    
            query = "DELETE FROM [dbo].[ExtensionXpaths] WHERE user_email = ?"
            params = [user_email]
    
    
            
            if session_id:
                query += " AND session_id = ?"
                params.append(session_id)
    
            
    
            cursor.execute(query, params)
            deleted_count = cursor.rowcount
    
            conn.commit()
            conn.close()
    
            return jsonify({
                'success': True,
                'message': f'Successfully cleared {deleted_count} xpaths',
                'deleted_count': deleted_count
            }), 200
    
        except Exception as e:
            print(f"[ERROR] Clear extension xpaths failed: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/pages/staging/<page_name>', methods=['GET', 'POST', 'DELETE'])
    def page_objects_staging(page_name: str):
        """
        Staging area for page objects per page_name.
        - GET: return staged rows
        - POST: replace staged rows with provided array of {object_name, xpath}
        - DELETE: clear staged rows
        """
        try:
            normalized = page_name.strip()
            staging_key = _page_staging_key(normalized)
            global PAGE_OBJECTS_STAGING
            if request.method == 'GET':
                return jsonify(PAGE_OBJECTS_STAGING.get(staging_key, []))
            if request.method == 'POST':
                data = request.get_json() or {}
                objects = data.get('objects', [])
                # ensure array of dicts with the two fields
                cleaned = []
                for o in objects:
                    obj = {
                        'object_name': (o.get('object_name') or '').strip(),
                        'xpath': (o.get('xpath') or '').strip()
                    }
                    cleaned.append(obj)
                PAGE_OBJECTS_STAGING[staging_key] = cleaned
                return jsonify({'message': 'staged', 'count': len(cleaned)})
            # DELETE
            PAGE_OBJECTS_STAGING.pop(staging_key, None)
            return jsonify({'message': 'cleared'})
        except Exception as e:
            print(f"[ERROR] staging page objects: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Pages API
    @bp.route('/api/pages', methods=['POST'])
    def save_page_objects():
        """Save page objects - delegate to bulk insert for CORS compatibility"""
        return bulk_insert_page_objects()
    
    @bp.route('/api/page-names', methods=['GET'])
    def get_page_names():
        """Get all page names from pages_master table"""
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()

            query = "SELECT id, page_name, browser_url FROM pages_master"
            params = []
            if not _is_admin(actor):
                query += " WHERE owner_email = ?"
                params.append(actor.email)
            query += " ORDER BY page_name"

            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            pages = []
            for row in rows:
                pages.append({
                    'id': row[0],
                    'page_name': row[1],
                    'browser_url': row[2] or '',
                })
            
            conn.close()
            return jsonify(pages)
        except Exception as e:
            print(f"[ERROR] Get page names: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/page-names', methods=['POST'])
    def create_page_name():
        """Create a new page in pages_master table"""
        try:
            actor = _current_actor()
            data = request.get_json()
            page_name = data.get('page_name', '').strip()
            browser_url = data.get('browser_url', '').strip()
            
            if not page_name:
                return jsonify({'error': 'Page name is required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if page already exists
            cursor.execute("SELECT COUNT(*) FROM pages_master WHERE page_name = ?", (page_name,))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Page name already exists'}), 400
            
            # Insert new page
            cursor.execute(
                "INSERT INTO pages_master (page_name, browser_url, owner_email) VALUES (?, ?, ?)",
                (page_name, browser_url or None, actor.email),
            )
            conn.commit()
            
            # Get the inserted ID
            cursor.execute("SELECT @@IDENTITY")
            page_id = cursor.fetchone()[0]
            
            conn.close()
            return jsonify({
                'id': page_id,
                'page_name': page_name,
                'browser_url': browser_url,
                'message': 'Page created successfully'
            })
        except Exception as e:
            print(f"[ERROR] Create page name: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/page-names/<int:page_id>', methods=['PUT'])
    def update_page_name(page_id):
        """Update a page name in pages_master table"""
        try:
            actor = _current_actor()
            data = request.get_json()
            page_name = data.get('page_name', '').strip()
            browser_url = data.get('browser_url', '').strip()
            
            if not page_name:
                return jsonify({'error': 'Page name is required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if page exists
            row = _owned_row(cursor, "pages_master", "id", page_id, "page_name", actor)
            if not row:
                conn.close()
                return jsonify({'error': 'Page not found'}), 404
            
            old_name = row[0]
            
            # Check if new name already exists (excluding current page)
            cursor.execute("SELECT COUNT(*) FROM pages_master WHERE page_name = ? AND id != ?", (page_name, page_id))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Page name already exists'}), 400
            
            # Update page name
            cursor.execute(
                "UPDATE pages_master SET page_name = ?, browser_url = ? WHERE id = ?",
                (page_name, browser_url or None, page_id),
            )
            
            # Also update all objects in pages table that reference this page
            if _is_admin(actor):
                cursor.execute("UPDATE pages SET page_name = ? WHERE page_name = ?", (page_name, old_name))
            else:
                cursor.execute(
                    "UPDATE pages SET page_name = ? WHERE page_name = ? AND owner_email = ?",
                    (page_name, old_name, actor.email),
                )
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'id': page_id,
                'page_name': page_name,
                'browser_url': browser_url,
                'message': 'Page updated successfully'
            })
        except Exception as e:
            print(f"[ERROR] Update page name: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/page-names/<int:page_id>', methods=['DELETE'])
    def delete_page_name(page_id):
        """Delete a page and all its objects"""
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Get page name first
            row = _owned_row(cursor, "pages_master", "id", page_id, "page_name", actor)
            if not row:
                conn.close()
                return jsonify({'error': 'Page not found'}), 404
            
            page_name = row[0]
            
            # Delete all objects for this page
            if _is_admin(actor):
                cursor.execute("DELETE FROM pages WHERE page_name = ?", (page_name,))
            else:
                cursor.execute("DELETE FROM pages WHERE page_name = ? AND owner_email = ?", (page_name, actor.email))
            objects_deleted = cursor.rowcount
            
            # Delete the page itself
            cursor.execute("DELETE FROM pages_master WHERE id = ?", (page_id,))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'message': f'Page "{page_name}" and {objects_deleted} objects deleted successfully'
            })
        except Exception as e:
            print(f"[ERROR] Delete page name: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/pages/<page_name>', methods=['GET'])
    def get_page_objects(page_name):
        """Get all objects for a specific page"""
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()

            query = """
                SELECT id, object_name, xpath 
                FROM pages 
                WHERE page_name = ?
            """
            params = [page_name]
            if not _is_admin(actor):
                query += " AND owner_email = ?"
                params.append(actor.email)
            query += " ORDER BY object_name"
            cursor.execute(query, params)
            
            rows = cursor.fetchall()
            objects = []
            for row in rows:
                objects.append({
                    'id': row[0],
                    'object_name': row[1],
                    'xpath': row[2]
                })
            
            conn.close()
            return jsonify(objects)
        except Exception as e:
            print(f"[ERROR] Get page objects: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/pages/bulk', methods=['POST'])
    def bulk_insert_page_objects():
        """Bulk insert/update objects for a page with auto-update of affected test steps"""
    
        try:
            actor = _current_actor()
            data = request.get_json()
            page_name = data.get('page_name', '').strip()
            objects = data.get('objects', [])
            has_browser_url_field = 'browser_url' in data
            browser_url = data.get('browser_url', '').strip()

            if not page_name:
                return jsonify({'error': 'Page name is required'}), 400

            if not objects and not has_browser_url_field:
                return jsonify({'error': 'Objects array is required'}), 400
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_pages_timestamp_columns(cursor)

            page_query = "SELECT id FROM pages_master WHERE page_name = ?"
            page_params = [page_name]
            if not _is_admin(actor):
                page_query += " AND owner_email = ?"
                page_params.append(actor.email)
            cursor.execute(page_query, page_params)
            if not cursor.fetchone():
                conn.close()
                return jsonify({'error': 'Page not found'}), 404

            cursor.execute(
                "UPDATE pages_master SET browser_url = ? WHERE page_name = ?" + ("" if _is_admin(actor) else " AND owner_email = ?"),
                (browser_url or None, page_name) if _is_admin(actor) else (browser_url or None, page_name, actor.email),
            )
    
            # Validate objects and track changes for auto-update
            valid_objects = []
            updated_objects = []
            inserted_objects = []
    
            for obj in objects:
                object_name = obj.get('object_name', '').strip()
                xpath = obj.get('xpath', '').strip()
                if object_name and xpath:
                    # Check if object already exists
                    lookup_query = """
                        SELECT id, xpath FROM pages
                        WHERE page_name = ? AND object_name = ?
                    """
                    lookup_params = [page_name, object_name]
                    if not _is_admin(actor):
                        lookup_query += " AND owner_email = ?"
                        lookup_params.append(actor.email)
                    cursor.execute(lookup_query, lookup_params)
    
                    existing = cursor.fetchone()
                    if existing:
                        existing_id, old_xpath = existing
                        if old_xpath != xpath:
                            # Update existing object
                            cursor.execute("""
                                UPDATE pages
                                SET xpath = ?, updated_at = GETUTCDATE()
                                WHERE id = ?
                            """, (xpath, existing_id))
                            updated_objects.append({
                                'id': existing_id,
                                'page_name': page_name,
                                'object_name': object_name,
                                'old_xpath': old_xpath,
                                'new_xpath': xpath
                            })
                    else:
                        # Insert new object
                        valid_objects.append((page_name, object_name, xpath, actor.email))
                        inserted_objects.append({
                            'object_name': object_name,
                            'xpath': xpath
                        })
    
            # Insert new objects
            if valid_objects:
                cursor.executemany("""
                    INSERT INTO pages (page_name, object_name, xpath, owner_email)
                    VALUES (?, ?, ?, ?)
                """, valid_objects)

                for inserted_obj in inserted_objects:
                    cursor.execute(
                        """
                        SELECT TOP 1 id
                        FROM pages
                        WHERE page_name = ? AND object_name = ?
                        ORDER BY id DESC
                        """,
                        (page_name, inserted_obj['object_name']),
                    )
                    inserted_row = cursor.fetchone()
                    if inserted_row:
                        record_governed_object_version(
                            conn,
                            object_id=inserted_row.id,
                            actor_email=actor.email,
                            is_admin=_is_admin(actor),
                            change_type='created',
                        )
    
            # AUTO-UPDATE AFFECTED TEST STEPS for updated objects
            total_updated_steps = 0
            affected_testcases = []
            composed_sync_summary = []
    
            if updated_objects:
                print(f"[AUTO-UPDATE] Processing {len(updated_objects)} updated objects for auto-update")
    
                for updated_obj in updated_objects:
                    object_name = updated_obj['object_name']
                    new_xpath = updated_obj['new_xpath']
                    old_xpath = updated_obj['old_xpath']
    
                    try:
                        # Get all test cases and their table names
                        testcase_query = """
                            SELECT tc.name, tc.testcase_id,
                                   COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                                   COALESCE(m.module_name, 'Unknown') as module_name
                            FROM TestCases tc
                            LEFT JOIN Modules m ON tc.module_id = m.id
                            LEFT JOIN Projects p1 ON tc.project_id = p1.id
                            LEFT JOIN Projects p2 ON m.project_id = p2.id
                        """
                        testcase_params = []
                        if not _is_admin(actor):
                            testcase_query += " WHERE tc.owner_email = ?"
                            testcase_params.append(actor.email)
                        cursor.execute(testcase_query, testcase_params)
    
                        testcases = cursor.fetchall()
    
                        for tc_row in testcases:
                            tc_name = tc_row[0]
                            tc_id = tc_row[1]
                            project_name = tc_row[2]
                            module_name = tc_row[3]
    
                            # Generate table name for this test case
                            table_name = generate_unique_table_name(project_name, module_name, tc_name)
    
                            try:
                                # Check if table exists and has steps with this element name
                                cursor.execute(f"""
                                    SELECT COUNT(*) FROM [{table_name}]
                                    WHERE element_name = ?
                                """, (object_name,))
    
                                count_result = cursor.fetchone()
                                if count_result and count_result[0] > 0:
                                    steps_count = count_result[0]
    
                                    # Update XPath + element_name for all matching steps
                                    cursor.execute(f"""
                                        UPDATE [{table_name}]
                                        SET xpath = ?, element_name = ?
                                        WHERE element_name = ?
                                    """, (new_xpath, object_name, object_name))
    
                                    total_updated_steps += steps_count
                                    affected_testcases.append({
                                        'testcase_name': tc_name,
                                        'table_name': table_name,
                                        'steps_updated': steps_count,
                                        'object_name': object_name
                                    })
    
                                    print(f"[AUTO-UPDATE] Updated {steps_count} steps in {tc_name} for object {object_name}")
    
                            except Exception as table_error:
                                print(f"[WARNING] Could not update test steps in table {table_name}: {str(table_error)}")
                                continue
    
                    except Exception as query_error:
                        print(f"[ERROR] Failed to query test cases for auto-update: {str(query_error)}")

                for updated_obj in updated_objects:
                    record_governed_object_version(
                        conn,
                        object_id=updated_obj['id'],
                        actor_email=actor.email,
                        is_admin=_is_admin(actor),
                        change_type='updated',
                    )

                composed_sync_summary = sync_impacted_testcases_for_governed_objects(
                    conn,
                    page_name=page_name,
                    object_names=[updated_obj['object_name'] for updated_obj in updated_objects],
                    actor_email=actor.email,
                    is_admin=_is_admin(actor),
                )

            conn.commit()
            conn.close()
    
            response_data = {
                'message': f'Successfully processed {len(valid_objects)} insertions and {len(updated_objects)} updates for page "{page_name}"',
                'inserted_count': len(valid_objects),
                'updated_count': len(updated_objects),
                'browser_url': browser_url,
                'auto_updated_steps': total_updated_steps,
                'affected_testcases': affected_testcases,
                'auto_synced_compositions': composed_sync_summary,
            }
            if updated_objects:
                changed_objects = []
                for updated_obj in updated_objects:
                    impacted_for_object = [
                        item for item in affected_testcases
                        if item.get('object_name') == updated_obj.get('object_name')
                    ]
                    changed_objects.append({
                        **updated_obj,
                        "affected_testcases": impacted_for_object,
                    })
                response_data['ai_impact_request'] = _build_ai_impact_payload(page_name, changed_objects)
                ai_impact, ai_error = _maybe_ai_impact_suggestion(page_name, changed_objects, data)
                if ai_impact:
                    response_data['ai_impact_suggestion'] = ai_impact
                if ai_error:
                    response_data['ai_impact_error'] = ai_error
    
            if updated_objects:
                response_data['message'] += f'. Auto-updated {total_updated_steps} test steps across {len(affected_testcases)} test cases.'
    
            print(f"[BULK SAVE] Inserted: {len(valid_objects)}, Updated: {len(updated_objects)}, Auto-updated steps: {total_updated_steps}")
    
            return jsonify(response_data)
        except Exception as e:
            print(f"[ERROR] Bulk insert/update page objects: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/pages/<int:object_id>', methods=['PUT'])
    def update_page_object(object_id):
        """Update a specific page object with timestamp tracking and auto-update affected test steps"""
    
        conn = None
        try:
            actor = _current_actor()
            data = request.get_json()
            object_name = data.get('object_name', '').strip()
            xpath = data.get('xpath', '').strip()
    
            if not object_name or not xpath:
                return jsonify({'error': 'Object name and xpath are required'}), 400
    
            conn = get_db_connection()
            cursor = conn.cursor()
            ensure_pages_timestamp_columns(cursor)
    
            # Check if object exists and get old values
            result = _owned_row(cursor, "pages", "id", object_id, "object_name, xpath, page_name", actor)
            if not result:
                return jsonify({'error': 'Object not found'}), 404
    
            old_object_name = result[0]
            old_xpath = result[1]
            page_name = result[2]
    
            # Update object with timestamp
            cursor.execute("""
                UPDATE pages
                SET object_name = ?, xpath = ?, updated_at = GETUTCDATE()
                WHERE id = ?
            """, (object_name, xpath, object_id))
    
            # AUTO-UPDATE AFFECTED TEST STEPS
            # Find all test steps that use the old object name and update their XPath
            updated_steps_count = 0
            updated_testcases = []
            composed_sync_summary = []
    
            try:
                # Get all test cases and their table names
                testcase_query = """
                    SELECT tc.name, tc.testcase_id,
                           COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                """
                testcase_params = []
                if not _is_admin(actor):
                    testcase_query += " WHERE tc.owner_email = ?"
                    testcase_params.append(actor.email)
                cursor.execute(testcase_query, testcase_params)
    
                testcases = cursor.fetchall()
                print(f"[AUTO-UPDATE] Found {len(testcases)} test cases to check for updates")
    
                for tc_row in testcases:
                    tc_name = tc_row[0]
                    tc_id = tc_row[1]
                    project_name = tc_row[2]
                    module_name = tc_row[3]
    
                    # Generate table name for this test case
                    table_name = generate_unique_table_name(project_name, module_name, tc_name)
    
                    try:
                        # Check if table exists and has steps with the old element name
                        cursor.execute(f"""
                            SELECT COUNT(*) FROM [{table_name}]
                            WHERE element_name = ?
                        """, (old_object_name,))
    
                        count_result = cursor.fetchone()
                        if count_result and count_result[0] > 0:
                            steps_count = count_result[0]
    
                            # Update XPath + element_name for all matching steps.
                            # element_name update is required when object names are edited.
                            ensure_xpath_column_max(cursor, table_name, nullable=True)
                            cursor.execute(f"""
                                UPDATE [{table_name}]
                                SET xpath = ?, element_name = ?
                                WHERE element_name = ?
                            """, (xpath, object_name, old_object_name))
    
                            updated_steps_count += steps_count
                            updated_testcases.append({
                                'testcase_name': tc_name,
                                'table_name': table_name,
                                'steps_updated': steps_count
                            })
    
                            print(f"[AUTO-UPDATE] Updated {steps_count} steps in {tc_name} (table: {table_name})")
    
                    except Exception as table_error:
                        print(f"[WARNING] Could not update test steps in table {table_name}: {str(table_error)}")
                        continue
    
            except Exception as query_error:
                print(f"[ERROR] Failed to query test cases for auto-update: {str(query_error)}")
                # Don't fail the entire operation if auto-update fails
                updated_steps_count = 0
                updated_testcases = []

            record_governed_object_version(
                conn,
                object_id=object_id,
                actor_email=actor.email,
                is_admin=_is_admin(actor),
                change_type='updated',
            )

            composed_sync_summary = sync_impacted_testcases_for_governed_objects(
                conn,
                page_name=page_name,
                object_names=[object_name],
                actor_email=actor.email,
                is_admin=_is_admin(actor),
            )

            conn.commit()
    
            try:
                print(f"[AUDIT] Updated object {object_id}: {page_name}.{old_object_name} -> {object_name}")
                print(f"[AUDIT] XPath changed: {old_xpath[:60]}... -> {xpath[:60]}...")
                print(f"[AUTO-UPDATE] Updated {updated_steps_count} test steps across {len(updated_testcases)} test cases")
            except Exception as encode_err:
                print(f"[AUDIT] Updated object {object_id} (encoding issues in display)")

            changed_objects = [{
                "id": object_id,
                "page_name": page_name,
                "object_name": object_name,
                "old_object_name": old_object_name,
                "old_xpath": old_xpath,
                "new_xpath": xpath,
                "affected_testcases": updated_testcases,
            }]
            response_data = {
                'id': object_id,
                'object_name': object_name,
                'xpath': xpath,
                'page_name': page_name,
                'old_xpath': old_xpath,
                'old_object_name': old_object_name,
                'updated_at': format_timestamp(datetime.utcnow()),
                'auto_updated_steps': updated_steps_count,
                'affected_testcases': updated_testcases,
                'auto_synced_compositions': composed_sync_summary,
                'ai_impact_request': _build_ai_impact_payload(page_name, changed_objects),
                'message': f'Object updated successfully. Auto-updated {updated_steps_count} test steps.'
            }
            ai_impact, ai_error = _maybe_ai_impact_suggestion(page_name, changed_objects, data)
            if ai_impact:
                response_data['ai_impact_suggestion'] = ai_impact
            if ai_error:
                response_data['ai_impact_error'] = ai_error

            return jsonify(response_data)
        except Exception as e:
            print(f"[ERROR] Update page object: {str(e)}")
            return jsonify({'error': str(e)}), 500
        finally:
            # Ensure connection is always closed
            if conn:
                try:
                    conn.close()
                except Exception as close_error:
                    print(f"[WARNING] Error closing database connection: {str(close_error)}")
    
    # ===== NEW ENDPOINT: Get page object changes =====
    @bp.route('/api/page-objects/changes', methods=['GET'])
    def get_page_objects_changes():
        """
        Get page objects that were modified after a specific timestamp.
        This enables automatic XPath refresh in test steps.
        
        Query parameter: since_timestamp (ISO format, e.g., 2024-01-15T10:30:00)
        """
        try:
            actor = _current_actor()
            since_timestamp = request.args.get('since_timestamp', '')
            
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Ensure updated_at and created_at columns exist
            ensure_pages_timestamp_columns(cursor)
            conn.commit()
    
            # Query objects modified after timestamp
            if since_timestamp:
                try:
                    # Parse ISO format timestamp
                    sync_time = datetime.fromisoformat(since_timestamp.replace('Z', '+00:00'))
                    cursor.execute("""
                        SELECT 
                            id,
                            page_name,
                            object_name,
                            xpath,
                            updated_at
                        FROM pages
                        WHERE (updated_at > ? OR created_at > ?)
                    """ + ("" if _is_admin(actor) else " AND owner_email = ?") + """
                        ORDER BY updated_at DESC
                    """, (sync_time, sync_time) if _is_admin(actor) else (sync_time, sync_time, actor.email))
                except ValueError:
                    print(f"[WARNING] Invalid timestamp format: {since_timestamp}")
                    cursor.execute("SELECT id, page_name, object_name, xpath, updated_at FROM pages WHERE 1 = 0")
            else:
                # If no timestamp, get recently modified (last 1 hour)
                cursor.execute("""
                    SELECT 
                        id,
                        page_name,
                        object_name,
                        xpath,
                        updated_at
                    FROM pages
                    WHERE (updated_at > DATEADD(HOUR, -1, GETUTCDATE())
                    OR created_at > DATEADD(HOUR, -1, GETUTCDATE()))
                """ + ("" if _is_admin(actor) else " AND owner_email = ?") + """
                    ORDER BY updated_at DESC
                """, () if _is_admin(actor) else (actor.email,))
    
            rows = cursor.fetchall()
            conn.close()
    
            changes = []
            for row in rows:
                changes.append({
                    'id': row[0],
                    'page_name': row[1],
                    'object_name': row[2],
                    'xpath': row[3],
                    'updated_at': format_timestamp(row[4]) if row[4] else None,
                })
    
            print(f"[API] Found {len(changes)} page object changes since {since_timestamp}")
    
            return jsonify({
                'timestamp': format_timestamp(datetime.utcnow()),
                'changes': changes,
                'total_changes': len(changes)
            })
    
        except Exception as e:
            print(f"[ERROR] Get page object changes: {str(e)}")
            return jsonify({'error': str(e), 'changes': []}), 500
    
    
    @bp.route('/api/pages/<int:object_id>', methods=['DELETE'])
    def delete_page_object(object_id):
        """Delete a specific page object"""
    
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Check if object exists
            row = _owned_row(cursor, "pages", "id", object_id, "object_name", actor)
            if not row:
                conn.close()
                return jsonify({'error': 'Object not found'}), 404
    
            object_name = row[0];

            record_governed_object_version(
                conn,
                object_id=object_id,
                actor_email=actor.email,
                is_admin=_is_admin(actor),
                change_type='deleted',
            )

            # Delete object
            cursor.execute("DELETE FROM pages WHERE id = ?", (object_id,))
            conn.commit()
            conn.close();
    
            return jsonify({'message': f'Object "{object_name}" deleted successfully'})
        except Exception as e:
            print(f"[ERROR] Delete page object: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/page-objects/dropdown', methods=['GET'])
    def get_page_objects_for_dropdown():
        """Get all page objects formatted for dropdown usage in test steps"""
    
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
    
            actor = _current_actor()
            cursor.execute(
                """
                SELECT page_name, object_name, xpath
                FROM pages
                """ + ("" if _is_admin(actor) else " WHERE owner_email = ?") + """
                ORDER BY page_name, object_name
                """,
                () if _is_admin(actor) else (actor.email,),
            )

            rows = cursor.fetchall()
            cursor.execute(
                """
                SELECT page_name, browser_url
                FROM pages_master
                WHERE COALESCE(LTRIM(RTRIM(browser_url)), '') <> ''
                """ + ("" if _is_admin(actor) else " AND owner_email = ?") + """
                ORDER BY page_name
                """,
                () if _is_admin(actor) else (actor.email,),
            )
            browser_rows = cursor.fetchall()
    
            # Group objects by page
            pages_data = {}
            all_objects = []
    
            for row in rows:
                page_name = row[0]
                object_name = row[1]
                xpath = row[2]
    
                # Add to all objects list for flat dropdown
                all_objects.append({
                    'page_name': page_name,
                    'object_name': object_name,
                    'xpath': xpath,
                    'display_name': f"{page_name} - {object_name}",
                    'browser_url': '',
                    'is_browser': False,
                })
    
                # Group by page for hierarchical dropdown
                if page_name not in pages_data:
                    pages_data[page_name] = []
    
                pages_data[page_name].append({
                    'object_name': object_name,
                    'xpath': xpath,
                    'browser_url': '',
                    'is_browser': False,
                })

            for row in browser_rows:
                page_name = row[0]
                browser_url = row[1] or ''
                browser_item = {
                    'page_name': page_name,
                    'object_name': 'BROWSER',
                    'xpath': '',
                    'display_name': f"{page_name} - BROWSER",
                    'browser_url': browser_url,
                    'is_browser': True,
                }
                all_objects.append(browser_item)

                if page_name not in pages_data:
                    pages_data[page_name] = []
                pages_data[page_name].append({
                    'object_name': 'BROWSER',
                    'xpath': '',
                    'browser_url': browser_url,
                    'is_browser': True,
                })
    
            conn.close()
    
            return jsonify({
                'all_objects': all_objects,
                'pages_data': pages_data
            })
        except Exception as e:
            print(f"[ERROR] Get page objects for dropdown: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Projects API
    @bp.route('/api/projects', methods=['GET'])
    def get_projects():
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create Projects table if not exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='Projects' AND xtype='U'")
            table_exists = cursor.fetchone()[0] > 0
           
            if not table_exists:
                cursor.execute("""
                    CREATE TABLE Projects (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        name NVARCHAR(255) NOT NULL,
                        description NVARCHAR(500),
                        status NVARCHAR(50) DEFAULT 'Active',
                        created_date DATETIME DEFAULT GETUTCDATE(),
                        owner_email NVARCHAR(255) NULL
                    )
                """)
                conn.commit()
            
            query = "SELECT id, name, description, status, created_date FROM Projects"
            params = []
            if not _is_admin(actor):
                query += " WHERE owner_email = ?"
                params.append(actor.email)
            cursor.execute(query, params)
            projects = []
            for row in cursor.fetchall():
                projects.append({
                    'id': row[0],
                    'name': row[1],
                    'description': row[2],
                    'status': row[3],
                    'created_date': format_timestamp(row[4]) if row[4] else None
                })
            
            conn.close()
            return jsonify(projects)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/projects', methods=['POST'])
    def create_project():
        try:
            actor = _current_actor()
            data = request.get_json()
            if not data or not data.get('name'):
                return jsonify({'error': 'Project name is required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if project with same name already exists
            cursor.execute("SELECT COUNT(*) FROM Projects WHERE name = ?", (data['name'],))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Project with this name already exists'}), 409
            
            cursor.execute("""
                INSERT INTO Projects (name, description, status, owner_email)
                VALUES (?, ?, ?, ?)
            """, (
                data['name'],
                data.get('description', ''),
                data.get('status', 'Active'),
                actor.email,
            ))
            
            project_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
            conn.commit()
            
            # Return the created project
            cursor.execute("SELECT id, name, description, status, created_date FROM Projects WHERE id = ?", (project_id,))
            row = cursor.fetchone()
            project = {
                'id': row[0],
                'name': row[1],
                'description': row[2],
                'status': row[3],
                'created_date': format_timestamp(row[4]) if row[4] else None
            }
            
            conn.close()
            return jsonify(project), 201
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/projects/<int:project_id>', methods=['PUT'])
    def update_project(project_id):
        try:
            data = request.get_json()
            if not data or not data.get('name'):
                return jsonify({'error': 'Project name is required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if project exists
            if not _owned_row(cursor, "Projects", "id", project_id, "id"):
                conn.close()
                return jsonify({'error': 'Project not found'}), 404
            
            # Check if another project with same name exists (excluding current)
            cursor.execute("SELECT COUNT(*) FROM Projects WHERE name = ? AND id != ?", (data['name'], project_id))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Another project with this name already exists'}), 409
            
            cursor.execute("""
                UPDATE Projects 
                SET name = ?, description = ?
                WHERE id = ?
            """, (
                data['name'],
                data.get('description', ''),
                project_id
            ))
            
            conn.commit()
            
            # Return the updated project
            cursor.execute("SELECT id, name, description, status, created_date FROM Projects WHERE id = ?", (project_id,))
            row = cursor.fetchone()
            project = {
                'id': row[0],
                'name': row[1],
                'description': row[2],
                'status': row[3],
                'created_date': format_timestamp(row[4]) if row[4] else None
            }
            
            conn.close()
            return jsonify(project)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/projects/<int:project_id>', methods=['DELETE'])
    def delete_project(project_id):
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if project exists and get project name
            project_result = _owned_row(cursor, "Projects", "id", project_id, "name")
            if not project_result:
                conn.close()
                return jsonify({'error': 'Project not found'}), 404
            
            project_name = project_result[0]
            print(f"[CASCADE DELETE] Starting cascade deletion for project: {project_name} (ID: {project_id})")
            
            deletion_summary = {
                'project_name': project_name,
                'modules_deleted': 0,
                'test_suites_deleted': 0,
                'test_cases_deleted': 0,
                'test_steps_tables_deleted': 0,
                'execution_results_preserved': 0
            }
            
            # Check if Modules table exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='Modules' AND xtype='U'")
            modules_table_exists = cursor.fetchone()[0] > 0
            
            if modules_table_exists:
                # Get all modules in this project
                cursor.execute("SELECT id, module_name FROM Modules WHERE project_id = ?", (project_id,))
                modules = cursor.fetchall()
                
                for module_id, module_name in modules:
                    print(f"[CASCADE DELETE] Processing module: {module_name} (ID: {module_id})")
                    
                    # Check if TestSuites table exists
                    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='TestSuites' AND xtype='U'")
                    test_suites_table_exists = cursor.fetchone()[0] > 0
                    
                    if test_suites_table_exists:
                        # Get all test suites in this module
                        cursor.execute("SELECT id, suite_name FROM TestSuites WHERE module_id = ?", (module_id,))
                        test_suites = cursor.fetchall()
                        
                        for suite_id, suite_name in test_suites:
                            print(f"[CASCADE DELETE] Processing test suite: {suite_name} (ID: {suite_id})")
                            deletion_summary['test_suites_deleted'] += 1
                        
                        # Delete all test suites in this module
                        cursor.execute("DELETE FROM TestSuites WHERE module_id = ?", (module_id,))
                    else:
                        print(f"[INFO] TestSuites table does not exist, skipping test suite deletion")
                    
                    deletion_summary['modules_deleted'] += 1
            else:
                print(f"[INFO] Modules table does not exist, skipping module deletion")
            
            # Check if TestCases table exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='TestCases' AND xtype='U'")
            test_cases_table_exists = cursor.fetchone()[0] > 0
            
            if test_cases_table_exists:
                # Get all test cases in this project
                cursor.execute("SELECT id, name, testcase_id FROM TestCases WHERE project_id = ?", (project_id,))
                test_cases = cursor.fetchall()
                
                for testcase_id, testcase_name, testcase_id_string in test_cases:
                    print(f"[CASCADE DELETE] Processing test case: {testcase_name} (ID: {testcase_id})")
                    
                    # Delete test steps table for this test case
                    # Get project and module info for generating unique table name
                    cursor.execute("""
                        SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                               COALESCE(m.module_name, 'Unknown') as module_name
                        FROM TestCases tc
                        LEFT JOIN Modules m ON tc.module_id = m.id
                        LEFT JOIN Projects p1 ON tc.project_id = p1.id
                        LEFT JOIN Projects p2 ON m.project_id = p2.id
                        WHERE tc.id = ?
                    """, (testcase_id,))
    
                    metadata = cursor.fetchone()
                    if metadata:
                        project_name = metadata[0]
                        module_name = metadata[1]
                        table_name = generate_unique_table_name(project_name, module_name, testcase_name)
                    else:
                        # Fallback to old naming
                        table_name = sanitize_table_name(testcase_name)
    
                    try:
                        cursor.execute(f"DROP TABLE IF EXISTS [{table_name}]")
                        deletion_summary['test_steps_tables_deleted'] += 1
                        print(f"[CASCADE DELETE] Dropped test steps table: {table_name}")
                    except Exception as e:
                        print(f"[WARNING] Could not drop table {table_name}: {str(e)}")
                    
                    # Count execution results but DON'T delete them (preserve reports)
                    try:
                        cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_name = ?", (testcase_name,))
                        results_count = cursor.fetchone()[0]
                        deletion_summary['execution_results_preserved'] += results_count
                        
                        # Also count by testcase_id if it exists
                        if testcase_id_string:
                            cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_id = ?", (testcase_id_string,))
                            additional_count = cursor.fetchone()[0]
                            deletion_summary['execution_results_preserved'] += additional_count
                        
                        print(f"[CASCADE DELETE] Preserving {results_count} execution results/reports for {testcase_name}")
                    except Exception as e:
                        print(f"[WARNING] Could not count execution results: {str(e)}")
                    
                    deletion_summary['test_cases_deleted'] += 1
                
                # Delete all test cases in this project
                cursor.execute("DELETE FROM TestCases WHERE project_id = ?", (project_id,))
            else:
                print(f"[INFO] TestCases table does not exist, skipping test case deletion")
            
            # Delete all modules in this project (if table exists)
            if modules_table_exists:
                cursor.execute("DELETE FROM Modules WHERE project_id = ?", (project_id,))
            
            # Finally, delete the project itself
            cursor.execute("DELETE FROM Projects WHERE id = ?", (project_id,))
            
            conn.commit()
            conn.close()
            
            print(f"[CASCADE DELETE SUCCESS] Project '{project_name}' and related data processed:")
            print(f"  - Modules: {deletion_summary['modules_deleted']} deleted")
            print(f"  - Test Suites: {deletion_summary['test_suites_deleted']} deleted")
            print(f"  - Test Cases: {deletion_summary['test_cases_deleted']} deleted")
            print(f"  - Test Steps Tables: {deletion_summary['test_steps_tables_deleted']} deleted")
            print(f"  - Execution Results: {deletion_summary['execution_results_preserved']} preserved (reports kept)")
            
            return jsonify({
                'message': 'Project and all related data deleted successfully',
                'deletion_summary': deletion_summary
            })
        except Exception as e:
            print(f"[CASCADE DELETE ERROR] {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Modules API
    @bp.route('/api/modules', methods=['GET'])
    def get_modules():
        try:
            actor = _current_actor()
            project_id = request.args.get('project_id')
            if not project_id:
                return jsonify({'error': 'project_id parameter is required'}), 400
                
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create Modules table if not exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='Modules' AND xtype='U'")
            table_exists = cursor.fetchone()[0] > 0
           
            if not table_exists:
                cursor.execute("""
                    CREATE TABLE Modules (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        project_id INT,
                        module_name NVARCHAR(255) NOT NULL,
                        description NVARCHAR(500),
                        created_at DATETIME DEFAULT GETDATE(),
                        owner_email NVARCHAR(255) NULL,
                        FOREIGN KEY (project_id) REFERENCES Projects(id)
                    )
                """)
                conn.commit()
            
            if not _owned_row(cursor, "Projects", "id", project_id, "id", actor):
                conn.close()
                return jsonify({'error': 'Project not found'}), 404

            query = "SELECT id, module_name, description, created_at FROM Modules WHERE project_id = ?"
            params = [project_id]
            if not _is_admin(actor):
                query += " AND owner_email = ?"
                params.append(actor.email)
            cursor.execute(query, params)
            modules = []
            for row in cursor.fetchall():
                modules.append({
                    'id': row[0],
                    'module_name': row[1],
                    'description': row[2],
                    'created_at': format_timestamp(row[3]) if row[3] else None
                })
            
            conn.close()
            return jsonify({'modules': modules})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/modules', methods=['POST'])
    def create_module():
        try:
            actor = _current_actor()
            data = request.get_json()
            if not data or not data.get('name') or not data.get('project_id'):
                return jsonify({'error': 'Module name and project_id are required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if project exists
            if not _owned_row(cursor, "Projects", "id", data['project_id'], "id", actor):
                conn.close()
                return jsonify({'error': 'Project not found'}), 404
            
            # Check if module with same name already exists in this project
            cursor.execute("SELECT COUNT(*) FROM Modules WHERE module_name = ? AND project_id = ?", 
                          (data['name'], data['project_id']))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Module with this name already exists in the project'}), 409
            
            cursor.execute("""
                INSERT INTO Modules (module_name, description, project_id, owner_email)
                VALUES (?, ?, ?, ?)
            """, (
                data['name'],
                data.get('description', ''),
                data['project_id'],
                actor.email,
            ))
            
            module_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
            conn.commit()
            
            # Return the created module
            cursor.execute("SELECT id, module_name, description, created_at FROM Modules WHERE id = ?", (module_id,))
            row = cursor.fetchone()
            module = {
                'id': row[0],
                'module_name': row[1],
                'description': row[2],
                'created_at': format_timestamp(row[3]) if row[3] else None
            }
            
            conn.close()
            return jsonify(module), 201
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/modules/<int:module_id>', methods=['PUT'])
    def update_module(module_id):
        try:
            data = request.get_json()
            if not data or not data.get('name'):
                return jsonify({'error': 'Module name is required'}), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if module exists
            result = _owned_row(cursor, "Modules", "id", module_id, "project_id")
            if not result:
                conn.close()
                return jsonify({'error': 'Module not found'}), 404
            
            project_id = result[0]
            
            # Check if another module with same name exists in same project (excluding current)
            cursor.execute("SELECT COUNT(*) FROM Modules WHERE module_name = ? AND project_id = ? AND id != ?", 
                          (data['name'], project_id, module_id))
            if cursor.fetchone()[0] > 0:
                conn.close()
                return jsonify({'error': 'Another module with this name already exists in the project'}), 409
            
            cursor.execute("""
                UPDATE Modules 
                SET module_name = ?, description = ?
                WHERE id = ?
            """, (
                data['name'],
                data.get('description', ''),
                module_id
            ))
            
            conn.commit()
            
            # Return the updated module
            cursor.execute("SELECT id, module_name, description, created_at FROM Modules WHERE id = ?", (module_id,))
            row = cursor.fetchone()
            module = {
                'id': row[0],
                'module_name': row[1],
                'description': row[2],
                'created_at': format_timestamp(row[3]) if row[3] else None
            }
            
            conn.close()
            return jsonify(module)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/modules/<int:module_id>', methods=['DELETE'])
    def delete_module(module_id):
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if module exists and get module name
            module_result = _owned_row(cursor, "Modules", "id", module_id, "module_name, project_id")
            if not module_result:
                conn.close()
                return jsonify({'error': 'Module not found'}), 404
            
            module_name, project_id = module_result
            print(f"[CASCADE DELETE] Starting cascade deletion for module: {module_name} (ID: {module_id})")
            
            deletion_summary = {
                'module_name': module_name,
                'test_suites_deleted': 0,
                'test_cases_deleted': 0,
                'test_steps_tables_deleted': 0,
                'execution_results_preserved': 0
            }
            
            # Check if TestSuites table exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='TestSuites' AND xtype='U'")
            test_suites_table_exists = cursor.fetchone()[0] > 0
            
            if test_suites_table_exists:
                # Get all test suites in this module
                cursor.execute("SELECT id, suite_name FROM TestSuites WHERE module_id = ?", (module_id,))
                test_suites = cursor.fetchall()
                
                for suite_id, suite_name in test_suites:
                    print(f"[CASCADE DELETE] Processing test suite: {suite_name} (ID: {suite_id})")
                    deletion_summary['test_suites_deleted'] += 1
                
                # Delete all test suites in this module
                cursor.execute("DELETE FROM TestSuites WHERE module_id = ?", (module_id,))
            else:
                print(f"[INFO] TestSuites table does not exist, skipping test suite deletion")
            
            # Check if TestCases table exists
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name='TestCases' AND xtype='U'")
            test_cases_table_exists = cursor.fetchone()[0] > 0
            
            if test_cases_table_exists:
                # Get all test cases that might be related to this module (check both module_id and project_id)
                # First check if TestCases table has module_id column
                cursor.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS 
                    WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'module_id'
                """)
                has_module_id = cursor.fetchone() is not None
                
                if has_module_id:
                    # If TestCases has module_id, use it
                    cursor.execute("SELECT id, name, testcase_id FROM TestCases WHERE module_id = ?", (module_id,))
                else:
                    # Otherwise, we need to find test cases by project_id (less precise but safer)
                    cursor.execute("SELECT id, name, testcase_id FROM TestCases WHERE project_id = ?", (project_id,))
                
                test_cases = cursor.fetchall()
                
                for testcase_id, testcase_name, testcase_id_string in test_cases:
                    print(f"[CASCADE DELETE] Processing test case: {testcase_name} (ID: {testcase_id})")
                    
                    # Delete test steps table for this test case
                    # Get project and module info to generate correct table name
                    cursor.execute("""
                        SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                               COALESCE(m.module_name, 'Unknown') as module_name
                        FROM TestCases tc
                        LEFT JOIN Modules m ON tc.module_id = m.id
                        LEFT JOIN Projects p1 ON tc.project_id = p1.id
                        LEFT JOIN Projects p2 ON m.project_id = p2.id
                        WHERE tc.id = ?
                    """, (testcase_id,))
    
                    metadata = cursor.fetchone()
                    if metadata:
                        project_name = metadata[0]
                        module_name = metadata[1]
                        table_name = generate_unique_table_name(project_name, module_name, testcase_name)
                    else:
                        # Fallback to old naming
                        table_name = sanitize_table_name(testcase_name)
    
                    try:
                        cursor.execute(f"DROP TABLE IF EXISTS [{table_name}]")
                        deletion_summary['test_steps_tables_deleted'] += 1
                        print(f"[CASCADE DELETE] Dropped test steps table: {table_name}")
                    except Exception as e:
                        print(f"[WARNING] Could not drop table {table_name}: {str(e)}")
                    
                    # Count execution results but DON'T delete them (preserve reports)
                    try:
                        cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_name = ?", (testcase_name,))
                        results_count = cursor.fetchone()[0]
                        deletion_summary['execution_results_preserved'] += results_count
                        
                        # Also count by testcase_id if it exists
                        if testcase_id_string:
                            cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_id = ?", (testcase_id_string,))
                            additional_count = cursor.fetchone()[0]
                            deletion_summary['execution_results_preserved'] += additional_count
                        
                        print(f"[CASCADE DELETE] Preserving {results_count} execution results/reports for {testcase_name}")
                    except Exception as e:
                        print(f"[WARNING] Could not count execution results: {str(e)}")
                    
                    deletion_summary['test_cases_deleted'] += 1
                
                # Delete all test cases related to this module
                if has_module_id:
                    cursor.execute("DELETE FROM TestCases WHERE module_id = ?", (module_id,))
                else:
                    # If no module_id column, we can't safely delete by module, so we skip this step
                    print("[WARNING] TestCases table doesn't have module_id column, skipping test case deletion by module")
            else:
                print(f"[INFO] TestCases table does not exist, skipping test case deletion")
            
            # Finally, delete the module itself
            cursor.execute("DELETE FROM Modules WHERE id = ?", (module_id,))
            
            conn.commit()
            conn.close()
            
            print(f"[CASCADE DELETE SUCCESS] Module '{module_name}' and related data processed:")
            print(f"  - Test Suites: {deletion_summary['test_suites_deleted']} deleted")
            print(f"  - Test Cases: {deletion_summary['test_cases_deleted']} deleted")
            print(f"  - Test Steps Tables: {deletion_summary['test_steps_tables_deleted']} deleted")
            print(f"  - Execution Results: {deletion_summary['execution_results_preserved']} preserved (reports kept)")
            
            return jsonify({
                'message': 'Module and all related data deleted successfully',
                'deletion_summary': deletion_summary
            })
        except Exception as e:
            print(f"[CASCADE DELETE ERROR] {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Test Suites API
    
    @bp.route('/api/custom-test-suites', methods=['GET'])
    def get_custom_test_suites():
        """Get all custom test suites created through the UI"""
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create CustomTestSuites table if not exists
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='CustomTestSuites' AND xtype='U')
                CREATE TABLE CustomTestSuites (
                    id NVARCHAR(50) PRIMARY KEY,
                    name NVARCHAR(255) NOT NULL,
                    description NVARCHAR(500),
                    icon NVARCHAR(50) DEFAULT 'Settings',
                    gradient NVARCHAR(100) DEFAULT 'from-gray-500 to-slate-500',
                    test_count INT DEFAULT 0,
                    last_run NVARCHAR(50) DEFAULT 'Never',
                    status NVARCHAR(20) DEFAULT 'active',
                    created_at DATETIME DEFAULT GETDATE(),
                    updated_at DATETIME DEFAULT GETDATE(),
                    owner_email NVARCHAR(255) NULL
                )
            """)
            
            # Create CustomTestSuiteTestCases table if not exists
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='CustomTestSuiteTestCases' AND xtype='U')
                CREATE TABLE CustomTestSuiteTestCases (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    suite_id NVARCHAR(50) NOT NULL,
                    testcase_id INT NOT NULL,
                    order_index INT DEFAULT 0,
                    added_at DATETIME DEFAULT GETDATE(),
                    FOREIGN KEY (suite_id) REFERENCES CustomTestSuites(id) ON DELETE CASCADE,
                    FOREIGN KEY (testcase_id) REFERENCES TestCases(id) ON DELETE CASCADE
                )
            """)
            
            query = """
                SELECT id, name, description, icon, gradient, test_count, last_run, status, created_at, updated_at 
                FROM CustomTestSuites
            """
            params = []
            if not _is_admin(actor):
                query += " WHERE owner_email = ?"
                params.append(actor.email)
            query += " ORDER BY created_at DESC"
            cursor.execute(query, params)
            
            test_suites = []
            for row in cursor.fetchall():
                test_suites.append({
                    'id': row[0],
                    'name': row[1],
                    'description': row[2],
                    'icon': row[3],
                    'gradient': row[4],
                    'testCount': row[5],
                    'lastRun': row[6],
                    'status': row[7],
                    'created_at': format_timestamp(row[8]) if row[8] else None,
                    'updated_at': format_timestamp(row[9]) if row[9] else None
                })
            
            conn.close()
            return jsonify({'test_suites': test_suites})
        except Exception as e:
            print(f"[ERROR] Get custom test suites: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/custom-test-suites', methods=['POST'])
    def create_custom_test_suite():
        """Create a new custom test suite"""
        try:
            actor = _current_actor()
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create tables if not exist (same as in GET)
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='CustomTestSuites' AND xtype='U')
                CREATE TABLE CustomTestSuites (
                    id NVARCHAR(50) PRIMARY KEY,
                    name NVARCHAR(255) NOT NULL,
                    description NVARCHAR(500),
                    icon NVARCHAR(50) DEFAULT 'Settings',
                    gradient NVARCHAR(100) DEFAULT 'from-gray-500 to-slate-500',
                    test_count INT DEFAULT 0,
                    last_run NVARCHAR(50) DEFAULT 'Never',
                    status NVARCHAR(20) DEFAULT 'active',
                    created_at DATETIME DEFAULT GETDATE(),
                    updated_at DATETIME DEFAULT GETDATE(),
                    owner_email NVARCHAR(255) NULL
                )
            """)
            
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='CustomTestSuiteTestCases' AND xtype='U')
                CREATE TABLE CustomTestSuiteTestCases (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    suite_id NVARCHAR(50) NOT NULL,
                    testcase_id INT NOT NULL,
                    order_index INT DEFAULT 0,
                    added_at DATETIME DEFAULT GETDATE(),
                    FOREIGN KEY (suite_id) REFERENCES CustomTestSuites(id) ON DELETE CASCADE,
                    FOREIGN KEY (testcase_id) REFERENCES TestCases(id) ON DELETE CASCADE
                )
            """)
            
            # Generate unique ID
            suite_id = f"suite-{int(time.time() * 1000)}"
            
            cursor.execute("""
                INSERT INTO CustomTestSuites (id, name, description, icon, gradient, test_count, last_run, status, owner_email)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                suite_id,
                data['name'],
                data.get('description', ''),
                data.get('icon', 'Settings'),
                data.get('gradient', 'from-gray-500 to-slate-500'),
                data.get('testCount', 0),
                data.get('lastRun', 'Never'),
                data.get('status', 'active'),
                actor.email,
            ))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'id': suite_id,
                'message': 'Custom test suite created successfully'
            })
        except Exception as e:
            print(f"[ERROR] Create custom test suite: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/custom-test-suites/<suite_id>', methods=['PUT'])
    def update_custom_test_suite(suite_id):
        """Update a custom test suite"""
        try:
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()

            if not _owned_row(cursor, "CustomTestSuites", "id", suite_id, "id"):
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404
            
            cursor.execute("""
                UPDATE CustomTestSuites 
                SET name = ?, description = ?, test_count = ?, updated_at = GETDATE()
                WHERE id = ?
            """, (
                data['name'],
                data.get('description', ''),
                data.get('testCount', 0),
                suite_id
            ))
            
            conn.commit()
            conn.close()
            
            return jsonify({'message': 'Custom test suite updated successfully'})
        except Exception as e:
            print(f"[ERROR] Update custom test suite: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/custom-test-suites/<suite_id>', methods=['DELETE'])
    def delete_custom_test_suite(suite_id):
        """Delete a custom test suite and all its test case assignments"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if suite exists
            suite_result = _owned_row(cursor, "CustomTestSuites", "id", suite_id, "name")
            if not suite_result:
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404
            
            suite_name = suite_result[0]
            
            # Delete test case assignments (will be handled by CASCADE)
            cursor.execute("DELETE FROM CustomTestSuiteTestCases WHERE suite_id = ?", (suite_id,))
            
            # Delete the suite
            cursor.execute("DELETE FROM CustomTestSuites WHERE id = ?", (suite_id,))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'message': f'Test suite "{suite_name}" deleted successfully'
            })
        except Exception as e:
            print(f"[ERROR] Delete custom test suite: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/custom-test-suites/<suite_id>/test-cases', methods=['GET'])
    def get_custom_test_suite_test_cases(suite_id):
        """Get all test cases assigned to a custom test suite"""
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()

            if not _owned_row(cursor, "CustomTestSuites", "id", suite_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404
            
            query = """
                SELECT tc.id, tc.testcase_id, tc.name, tc.description, tc.project_id, tc.module_id, 
                       tc.created_date, tc.status, tc.priority, cstc.order_index,
                       p.name as project_name, m.module_name as module_name
                FROM CustomTestSuiteTestCases cstc
                INNER JOIN TestCases tc ON cstc.testcase_id = tc.id
                LEFT JOIN Projects p ON tc.project_id = p.id
                LEFT JOIN Modules m ON tc.module_id = m.id
                WHERE cstc.suite_id = ?
                ORDER BY cstc.order_index, cstc.added_at
            """
            params = [suite_id]
            if not _is_admin(actor):
                query = query.replace("WHERE cstc.suite_id = ?", "WHERE cstc.suite_id = ? AND tc.owner_email = ?")
                params.append(actor.email)
            cursor.execute(query, params)
            
            test_cases = []
            for row in cursor.fetchall():
                test_cases.append({
                    'id': row[0],
                    'testcase_id': row[1],
                    'name': row[2],
                    'description': row[3],
                    'project_id': row[4],
                    'module_id': row[5],
                    'created_date': format_timestamp(row[6]) if row[6] else None,
                    'status': row[7],
                    'priority': row[8],
                    'order_index': row[9],
                    'project_name': row[10] or 'Unknown Project',
                    'module_name': row[11] or 'Unknown Module',
                    'isInSuite': True
                })
            
            conn.close()
            return jsonify({'test_cases': test_cases})
        except Exception as e:
            print(f"[ERROR] Get custom test suite test cases: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/custom-test-suites/<suite_id>/test-cases', methods=['POST'])
    def save_custom_test_suite_test_cases(suite_id):
        """Save test cases for a custom test suite"""
        try:
            actor = _current_actor()
            data = request.json
            test_cases = data.get('test_cases', [])
            
            conn = get_db_connection()
            cursor = conn.cursor()

            if not _owned_row(cursor, "CustomTestSuites", "id", suite_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404

            if not _is_admin(actor):
                for test_case in test_cases:
                    if not _owned_row(cursor, "TestCases", "id", test_case['id'], "id", actor=actor):
                        conn.close()
                        return jsonify({'error': 'One or more test cases are not accessible'}), 403
            
            # Clear existing test case assignments
            cursor.execute("DELETE FROM CustomTestSuiteTestCases WHERE suite_id = ?", (suite_id,))
            
            # Add new test case assignments
            for index, test_case in enumerate(test_cases):
                cursor.execute("""
                    INSERT INTO CustomTestSuiteTestCases (suite_id, testcase_id, order_index)
                    VALUES (?, ?, ?)
                """, (suite_id, test_case['id'], index))
            
            # Update test count in the suite
            cursor.execute("""
                UPDATE CustomTestSuites 
                SET test_count = ?, updated_at = GETDATE()
                WHERE id = ?
            """, (len(test_cases), suite_id))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'message': 'Test cases saved successfully',
                'test_count': len(test_cases)
            })
        except Exception as e:
            print(f"[ERROR] Save custom test suite test cases: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Original Test Suites API (for module-based suites)
    
    @bp.route('/api/test-suites', methods=['GET'])
    def get_test_suites():
        try:
            actor = _current_actor()
            module_id = request.args.get('module_id')
            if not module_id:
                return jsonify({'error': 'module_id parameter is required'}), 400
                
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create TestSuites table if not exists
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='TestSuites' AND xtype='U')
                CREATE TABLE TestSuites (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    module_id INT,
                    suite_name NVARCHAR(255) NOT NULL,
                    suite_type NVARCHAR(50) NOT NULL CHECK (suite_type IN ('smoke', 'sanity', 'regression')),
                    description NVARCHAR(500),
                    executor_type NVARCHAR(50) DEFAULT 'selenium',
                    created_at DATETIME DEFAULT GETDATE(),
                    owner_email NVARCHAR(255) NULL,
                    FOREIGN KEY (module_id) REFERENCES Modules(id)
                )
            """)
            
            if not _owned_row(cursor, "Modules", "id", module_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Module not found'}), 404

            query = "SELECT id, suite_name, suite_type, description, created_at, executor_type FROM TestSuites WHERE module_id = ?"
            params = [module_id]
            if not _is_admin(actor):
                query += " AND owner_email = ?"
                params.append(actor.email)
            cursor.execute(query, params)
            test_suites = []
            for row in cursor.fetchall():
                test_suites.append({
                    'id': row[0],
                    'suite_name': row[1],
                    'suite_type': row[2],
                    'description': row[3],
                    'created_at': format_timestamp(row[4]) if row[4] else None,
                    'executor_type': row[5]
                })
            
            conn.close()
            return jsonify({'test_suites': test_suites})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/test-suites', methods=['POST'])
    def create_test_suite():
        try:
            actor = _current_actor()
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Create TestSuites table if not exists
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='TestSuites' AND xtype='U')
                CREATE TABLE TestSuites (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    module_id INT,
                    suite_name NVARCHAR(255) NOT NULL,
                    suite_type NVARCHAR(50) NOT NULL CHECK (suite_type IN ('smoke', 'sanity', 'regression')),
                    description NVARCHAR(500),
                    executor_type NVARCHAR(50) DEFAULT 'selenium',
                    created_at DATETIME DEFAULT GETDATE(),
                    owner_email NVARCHAR(255) NULL,
                    FOREIGN KEY (module_id) REFERENCES Modules(id)
                )
            """)

            if not _owned_row(cursor, "Modules", "id", data['module_id'], "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Module not found'}), 404
            
            cursor.execute("""
                INSERT INTO TestSuites (module_id, suite_name, suite_type, description, executor_type, owner_email)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (data['module_id'], data['suite_name'], data['suite_type'], data['description'], data.get('executor_type', 'selenium'), actor.email))
            
            conn.commit()
            suite_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
            conn.close()
            
            return jsonify({'id': suite_id, 'message': 'Test suite created successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/test-suites/<int:suite_id>', methods=['PUT'])
    def update_test_suite(suite_id):
        try:
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()

            if not _owned_row(cursor, "TestSuites", "id", suite_id, "id"):
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404
            
            cursor.execute("""
                UPDATE TestSuites 
                SET suite_name = ?, suite_type = ?, description = ?, executor_type = ?
                WHERE id = ?
            """, (data['suite_name'], data['suite_type'], data['description'], data.get('executor_type', 'selenium'), suite_id))
            
            conn.commit()
            conn.close()
            
            return jsonify({'message': 'Test suite updated successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/test-suites/<int:suite_id>', methods=['DELETE'])
    def delete_test_suite(suite_id):
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if test suite exists and get suite info
            suite_result = _owned_row(cursor, "TestSuites", "id", suite_id, "suite_name, module_id")
            if not suite_result:
                conn.close()
                return jsonify({'error': 'Test suite not found'}), 404
            
            suite_name, module_id = suite_result
            print(f"[CASCADE DELETE] Starting cascade deletion for test suite: {suite_name} (ID: {suite_id})")
            
            deletion_summary = {
                'suite_name': suite_name,
                'execution_results_preserved': 0
            }
            
            # Count execution results but DON'T delete them (preserve reports)
            # Note: selenium_results has testsuitename field that we can use
            try:
                cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testsuitename = ?", (suite_name,))
                results_count = cursor.fetchone()[0]
                deletion_summary['execution_results_preserved'] = results_count;
                
                print(f"[CASCADE DELETE] Preserving {results_count} execution results/reports for test suite: {suite_name}")
            except Exception as e:
                print(f"[WARNING] Could not count execution results: {str(e)}")
            
            # Delete the test suite itself
            cursor.execute("DELETE FROM TestSuites WHERE id = ?", (suite_id,))
            
            conn.commit()
            conn.close()
            
            print(f"[CASCADE DELETE SUCCESS] Test suite '{suite_name}' deleted:")
            print(f"  - Execution Results: {deletion_summary['execution_results_preserved']} preserved (reports kept)")
            
            return jsonify({
                'message': 'Test suite and all related data deleted successfully',
                'deletion_summary': deletion_summary
            })
        except Exception as e:
            print(f"[CASCADE DELETE ERROR] {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Test Steps Migration API
    @bp.route('/api/migrate-test-steps', methods=['POST'])
    def migrate_test_steps_api():
        """API endpoint to migrate test steps from one test case to another"""
        try:
            data = request.json
            source_testcase = data.get('source_testcase_name')
            target_testcase = data.get('target_testcase_name')
            
            if not source_testcase or not target_testcase:
                return jsonify({
                    'success': False,
                    'error': 'Both source_testcase_name and target_testcase_name are required'
                }), 400
            
            conn = get_db_connection()
            
            # Perform migration
            success = migrate_test_steps(source_testcase, target_testcase, conn)
            
            if success:
                conn.commit()
                conn.close()
                return jsonify({
                    'success': True,
                    'message': f'Successfully migrated test steps from {source_testcase} to {target_testcase}'
                })
            else:
                conn.close()
                return jsonify({
                    'success': False,
                    'error': f'Failed to migrate test steps from {source_testcase} to {target_testcase}'
                }), 500
                
        except Exception as e:
            print(f"[ERROR] Migration API error: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    # Test Cases API
    @bp.route('/api/testcases', methods=['GET'])
    def get_testcases_by_suite():
        try:
            actor = _current_actor()
            suite_type = request.args.get('suite_type')
            module_id = request.args.get('module_id')
            project_id = request.args.get('project_id')
            
            if suite_type:
                conn = get_db_connection()
                cursor = conn.cursor()
                
                # Update TestCases table to include suite_type and module_id
                cursor.execute("""
                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'suite_type')
                    ALTER TABLE TestCases ADD suite_type NVARCHAR(50)
                """)
                
                cursor.execute("""
                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'module_id')
                    ALTER TABLE TestCases ADD module_id INT
                """)
                
                 # Build dynamic query based on available filters with JOINs to get project and module names
                query = """
                    SELECT tc.id, tc.testcase_id, tc.name, tc.description, tc.priority, tc.status, tc.created_date,
                           COALESCE(p1.name, p2.name, 'Unknown Project') as project_name, 
                           COALESCE(m.module_name, 'Unknown Module') as module_name
                    FROM TestCases tc 
                    LEFT JOIN Modules m ON tc.module_id = m.id 
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id 
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.suite_type = ?
                """
                params = [suite_type]

                if module_id and not _owned_row(cursor, "Modules", "id", module_id, "id", actor=actor):
                    conn.close()
                    return jsonify({'error': 'Module not found'}), 404
                if project_id and not module_id and not _owned_row(cursor, "Projects", "id", project_id, "id", actor=actor):
                    conn.close()
                    return jsonify({'error': 'Project not found'}), 404
                
                if module_id:
                    query += " AND tc.module_id = ?"
                    params.append(module_id)
                elif project_id:
                    query += " AND tc.project_id = ?"
                    params.append(project_id)
                if not _is_admin(actor):
                    query += " AND tc.owner_email = ?"
                    params.append(actor.email)
    
                query += " ORDER BY tc.id ASC"
                cursor.execute(query, params)
                testcases = []
                for row in cursor.fetchall():
                    testcases.append({
                        'id': row[0],
                        'testcase_id': row[1],
                        'name': row[2],
                        'description': row[3],
                        'priority': row[4],
                        'status': row[5],
                        'created_date': format_timestamp(row[6]) if row[6] else None,
                        'project_name': row[7],  # Already handled by COALESCE in SQL
                        'module_name': row[8]   # Already handled by COALESCE in SQL
                    })
                
                conn.close()
                return jsonify({'test_cases': testcases})
            else:
                return jsonify({'error': 'suite_type parameter is required'}), 400
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases/bulk', methods=['GET'])
    def get_testcases_bulk():
        """Optimized endpoint to fetch test cases from multiple suite types in a single query"""
        try:
            actor = _current_actor()
            suite_types_param = request.args.get('suite_types')  # Comma-separated list
            module_id = request.args.get('module_id')
            project_id = request.args.get('project_id')
            
            if not suite_types_param:
                return jsonify({'error': 'suite_types parameter is required (comma-separated list)'}), 400
            
            # Parse suite types
            suite_types = [s.strip() for s in suite_types_param.split(',')]
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Update TestCases table to include suite_type and module_id if needed
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'suite_type')
                ALTER TABLE TestCases ADD suite_type NVARCHAR(50)
            """)
            
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'module_id')
                ALTER TABLE TestCases ADD module_id INT
            """)
            
            # Build dynamic query with IN clause for multiple suite types
            placeholders = ','.join(['?' for _ in suite_types])
            query = f"""
                SELECT DISTINCT tc.id, tc.testcase_id, tc.name, tc.description, tc.priority, tc.status, tc.created_date,
                       COALESCE(p1.name, p2.name, 'Unknown Project') as project_name, 
                       COALESCE(m.module_name, 'Unknown Module') as module_name
                FROM TestCases tc 
                LEFT JOIN Modules m ON tc.module_id = m.id 
                LEFT JOIN Projects p1 ON tc.project_id = p1.id 
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.suite_type IN ({placeholders})
            """
            params = suite_types.copy()

            if module_id and not _owned_row(cursor, "Modules", "id", module_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Module not found'}), 404
            if project_id and not module_id and not _owned_row(cursor, "Projects", "id", project_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Project not found'}), 404
            
            if module_id:
                query += " AND tc.module_id = ?"
                params.append(module_id)
            elif project_id:
                query += " AND tc.project_id = ?"
                params.append(project_id)
            if not _is_admin(actor):
                query += " AND tc.owner_email = ?"
                params.append(actor.email)
            
            query += " ORDER BY tc.id ASC"
            
            print(f"[BULK_TESTCASES] Executing query: {query}")
            print(f"[BULK_TESTCASES] Parameters: {params}")
            
            cursor.execute(query, params)
            testcases = []
            for row in cursor.fetchall():
                testcases.append({
                    'id': row[0],
                    'testcase_id': row[1],
                    'name': row[2],
                    'description': row[3],
                    'priority': row[4],
                    'status': row[5],
                    'created_date': format_timestamp(row[6]) if row[6] else None,
                    'project_name': row[7],  # Already handled by COALESCE in SQL
                    'module_name': row[8]   # Already handled by COALESCE in SQL
                })
            
            conn.close()
            print(f"[BULK_TESTCASES] Found {len(testcases)} unique test cases across {len(suite_types)} suite types")
            return jsonify({'test_cases': testcases, 'suite_types_queried': suite_types})
            
        except Exception as e:
            print(f"[BULK_TESTCASES_ERROR] {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases/<int:project_id>', methods=['GET'])
    def get_testcases(project_id):
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
            if not table_exists(cursor, 'TestCases'):
                conn.close()
                return jsonify([])

            if not _owned_row(cursor, "Projects", "id", project_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Project not found'}), 404
    
            query = "SELECT id, name, description, priority, status, created_date FROM [dbo].[TestCases] WHERE project_id = ?"
            params = [project_id]
            if not _is_admin(actor):
                query += " AND owner_email = ?"
                params.append(actor.email)
            cursor.execute(query, params)
            testcases = []
            for row in cursor.fetchall():
                testcases.append({
                    'id': row[0],
                    'name': row[1],
                    'description': row[2],
                    'priority': row[3],
                    'status': row[4],
                    'created_date': format_timestamp(row[5]) if row[5] else None
                })
            
            conn.close()
            return jsonify(testcases)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases', methods=['POST'])
    def create_testcase():
        try:
            actor = _current_actor()
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()
    
            if not table_exists(cursor, 'TestCases'):
                conn.close()
                return jsonify({'error': "Table [dbo].[TestCases] does not exist or is not accessible. Contact DBA/admin."}), 500
            
            # Get module and project information
            module_id = data.get('module_id')
            project_name = data.get('project_name', 'DefaultProj')
            module_name = data.get('module_name', 'DefaultMod')
            project_id = None
            
            if module_id:
                # Get actual module and project names
                cursor.execute("""
                    SELECT m.module_name, p.name as project_name, p.id as project_id 
                    FROM Modules m 
                    INNER JOIN Projects p ON m.project_id = p.id 
                    WHERE m.id = ?
                """ + ("" if _is_admin(actor) else " AND m.owner_email = ?"), (module_id,) if _is_admin(actor) else (module_id, actor.email))
                result = cursor.fetchone()
                if result:
                    module_name = result[0]
                    project_name = result[1]
                    project_id = result[2]
                else:
                    conn.close()
                    return jsonify({'error': 'Module not found'}), 404

            duplicate_params = [data['name'], module_id, module_id, project_id, project_id]
            duplicate_query = """
                SELECT TOP 1 id
                FROM [dbo].[TestCases]
                WHERE name = ?
                  AND ((module_id = ?) OR (module_id IS NULL AND ? IS NULL))
                  AND ((project_id = ?) OR (project_id IS NULL AND ? IS NULL))
            """

            cursor.execute(duplicate_query, duplicate_params)
            existing_testcase = cursor.fetchone()
            if existing_testcase:
                conn.close()
                return jsonify({'error': 'A test case with this name already exists in the selected module'}), 409
            
            # Generate testcase_id
            generated_testcase_id = generate_testcase_id(project_name, module_name, data['name'], conn)
            
             # Insert test case with generated ID, project_id and module_id
            cursor.execute("""
                INSERT INTO [dbo].[TestCases] (testcase_id, suite_type, project_id, module_id, name, description, priority, status, owner_email)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (generated_testcase_id, data['suite_type'], project_id, module_id, data['name'], data['description'], data.get('priority', 'Medium'), data.get('status', 'Active'), actor.email))
            
            # Use SCOPE_IDENTITY for the current insert scope and cast to INT
            # so Flask can always serialize the response payload.
            testcase_id = cursor.execute("SELECT CAST(SCOPE_IDENTITY() AS INT)").fetchone()[0]
            conn.commit()
            
            # Best effort: create test steps table if DB user has DDL permissions.
            # A failure here should not block test case metadata creation.
            test_steps_table_created = False
            table_name = generate_unique_table_name(project_name, module_name, data['name'])
            print(f"Creating table: {table_name}")
            escaped_table_name = table_name.replace(']', ']]')
            try:
                cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name = ? AND xtype = 'U'", (table_name,))
                table_already_exists = cursor.fetchone()[0] > 0
                if table_already_exists:
                    cursor.execute(f"DELETE FROM [dbo].[{escaped_table_name}]")
                    print(f"[CREATE] Cleared stale test steps table before reuse: {table_name}")
                else:
                    cursor.execute(f"""
                        CREATE TABLE [dbo].[{escaped_table_name}] (
                            id INT IDENTITY(1,1) PRIMARY KEY,
                            tc_id NVARCHAR(MAX),
                            step_no INT,
                            test_step_description NVARCHAR(MAX),
                            element_name NVARCHAR(MAX),
                            action_type NVARCHAR(MAX),
                            xpath NVARCHAR(MAX),
                            [values] NVARCHAR(MAX),
                            expected_result NVARCHAR(MAX),
                            actual_result NVARCHAR(MAX),
                            status NVARCHAR(20) DEFAULT 'Not Executed',
                            page NVARCHAR(MAX) NULL
                        )
                    """)
                conn.commit()
                test_steps_table_created = True
            except Exception as table_err:
                print(f"[WARNING] Could not create test steps table '{table_name}': {table_err}")
            ensure_test_steps_columns_unlimited(cursor, table_name)
    
            conn.close()
            
            print(f"[SUCCESS] Created test case '{data['name']}' with table: {table_name}")
            response_payload = {
                'id': testcase_id,
                'message': 'Test case created successfully',
                'test_steps_table': table_name,
                'test_steps_table_created': test_steps_table_created
            }
            if not test_steps_table_created:
                response_payload['warning'] = 'Test case created, but test steps table was not created due to insufficient DB permissions.'
            return jsonify(response_payload), 201
        except Exception as e:
            print(f"[ERROR] Error creating test case: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases/<int:testcase_id>', methods=['PUT'])
    def update_testcase(testcase_id):
        try:
            actor = _current_actor()
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # First get the current test case to check if name is changing
            current_testcase = _owned_row(cursor, "TestCases", "id", testcase_id, "name, testcase_id", actor=actor)
            
            if not current_testcase:
                return jsonify({'error': 'Test case not found'}), 404
            
            old_name = current_testcase[0]
            old_testcase_id = current_testcase[1]
            new_name = data['name']
            
            # If name changed, regenerate testcase_id
            new_testcase_id = old_testcase_id
            if old_name != new_name:
                # Get project and module info for regeneration
                module_id = data.get('module_id')
                project_name = data.get('project_name', 'DefaultProj')
                module_name = data.get('module_name', 'DefaultMod')
                
                if module_id:
                    cursor.execute("""
                        SELECT m.module_name, p.name as project_name 
                        FROM Modules m 
                        INNER JOIN Projects p ON m.project_id = p.id 
                        WHERE m.id = ?
                    """ + ("" if _is_admin(actor) else " AND m.owner_email = ?"), (module_id,) if _is_admin(actor) else (module_id, actor.email))
                    result = cursor.fetchone()
                    if result:
                        module_name = result[0]
                        project_name = result[1]
                
                new_testcase_id = generate_testcase_id(project_name, module_name, new_name, conn)
            else:
                # Ensure the 'page' column exists in the test case table
                # Get project and module info for generating unique table name
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.id = ?
                """, (testcase_id,))
    
                metadata = cursor.fetchone()
                if metadata:
                    project_name = metadata[0]
                    module_name = metadata[1]
                    table_name = generate_unique_table_name(project_name, module_name, old_name)
                else:
                    # Fallback to old naming for backward compatibility
                    table_name = sanitize_table_name(old_name)
    
                ensure_page_column_exists(cursor, table_name)
            
            # Update the test case
            cursor.execute("""
                UPDATE TestCases 
                SET testcase_id = ?, name = ?, description = ?, priority = ?, suite_type = ?
                WHERE id = ?
            """, (new_testcase_id, new_name, data['description'], data.get('priority', 'Medium'), data.get('suite_type'), testcase_id))
            
            # If name changed, rename the table
            if old_name != new_name:
                # Get project and module info for generating unique table names
                project_name = None
                module_name = None
    
                # Get project and module info from the testcase
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.id = ?
                """, (testcase_id,))
    
                metadata = cursor.fetchone()
                if metadata:
                    project_name = metadata[0]
                    module_name = metadata[1]
    
                if project_name and module_name:
                    old_table_name = generate_unique_table_name(project_name, module_name, old_name)
                    new_table_name = generate_unique_table_name(project_name, module_name, new_name)
    
                    print(f"Renaming table from {old_table_name} to {new_table_name}")
    
                    # Check if old table exists
                    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (old_table_name,))
                    if cursor.fetchone()[0] > 0:
                        # Check if new table name already exists
                        cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (new_table_name,))
                        if cursor.fetchone()[0] > 0:
                            # If new table name exists, generate a unique name
                            counter = 1
                            unique_table_name = f"{new_table_name}_{counter}"
                            while True:
                                cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (unique_table_name,))
                                if cursor.fetchone()[0] == 0:
                                    new_table_name = unique_table_name
                                    break
                                counter += 1
                                unique_table_name = f"{new_table_name}_{counter}"
                            print(f"New table name already exists, using unique name: {new_table_name}")

                        # Rename the table
                        cursor.execute("EXEC sp_rename ?, ?", (old_table_name, new_table_name))
                        print(f"[SUCCESS] Renamed table from {old_table_name} to {new_table_name}")
                    else:
                        print(f"[WARNING] Old table {old_table_name} does not exist, skipping rename")
                else:
                    print(f"[WARNING] Could not get project/module info for table rename")
            
            conn.commit()
            conn.close()
            
            print(f"[SUCCESS] Updated test case '{new_name}' with ID: {testcase_id}")
            return jsonify({'message': 'Test case updated successfully'})
        except Exception as e:
            print(f"[ERROR] Error updating test case: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/testcases/<int:testcase_id>', methods=['DELETE'])
    def delete_testcase(testcase_id):
        try:
            actor = _current_actor()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Get test case details first
            testcase = _owned_row(cursor, "TestCases", "id", testcase_id, "id", actor=actor)
            
            if not testcase:
                return jsonify({'error': 'Test case not found'}), 404

            testcase_storage = resolve_testcase_storage_metadata(cursor, testcase_id)
            if not testcase_storage:
                conn.close()
                return jsonify({'error': 'Test case not found'}), 404

            testcase_name = testcase_storage['name']
            testcase_id_string = testcase_storage['testcase_id']
            project_name = testcase_storage['project_name']
            module_name = testcase_storage['module_name']
            table_name = testcase_storage['table_name']
            
            print(f"[DELETE] Starting deletion of test case: {testcase_name} (ID: {testcase_id_string})")
            print(f"[DELETE] Project: {project_name}, Module: {module_name}")
            
            # 1. Drop the test case table (test steps)
            cursor.execute(f"DROP TABLE IF EXISTS [{table_name}]")
            print(f"[DELETE] Dropped test steps table: {table_name}")

            # 2. Delete Excel mapping metadata tied to this testcase.
            excel_mappings_deleted = 0
            if table_exists(cursor, 'ExcelMapping'):
                cursor.execute("DELETE FROM [dbo].[ExcelMapping] WHERE testcase_id = ?", (testcase_id,))
                excel_mappings_deleted = cursor.rowcount
                print(f"[DELETE] Deleted {excel_mappings_deleted} Excel mapping rows")

            # 3. Delete reusable design composition metadata tied to this testcase.
            composition_deleted = 0
            if table_exists(cursor, 'TestCaseCompositions'):
                cursor.execute("DELETE FROM [dbo].[TestCaseCompositions] WHERE testcase_id = ?", (testcase_id,))
                composition_deleted = cursor.rowcount
                print(f"[DELETE] Deleted {composition_deleted} reusable composition rows")
            
            # 4. Delete from selenium_results table (test execution results)
            if _is_admin(actor):
                cursor.execute("DELETE FROM selenium_results WHERE testcase_name = ?", (testcase_name,))
            else:
                cursor.execute("DELETE FROM selenium_results WHERE testcase_name = ? AND user_email = ?", (testcase_name, actor.email))
            selenium_results_deleted = cursor.rowcount
            print(f"[DELETE] Deleted {selenium_results_deleted} execution results from selenium_results")
            
            # 5. Delete from selenium_results by testcase_id as well (in case both are stored)
            additional_deleted = 0
            if testcase_id_string:
                if _is_admin(actor):
                    cursor.execute("DELETE FROM selenium_results WHERE testcase_id = ?", (testcase_id_string,))
                else:
                    cursor.execute("DELETE FROM selenium_results WHERE testcase_id = ? AND user_email = ?", (testcase_id_string, actor.email))
                additional_deleted = cursor.rowcount
                print(f"[DELETE] Deleted {additional_deleted} additional execution results by testcase_id")
            
            # 6. Delete from TestCases table (main record)
            cursor.execute("DELETE FROM TestCases WHERE id = ?", (testcase_id,))
            print(f"[DELETE] Deleted main test case record from TestCases table")
            
            # 7. RENUMBER remaining test cases in the same project-module to fill gaps
            renumber_info = {'total_renumbered': 0, 'renumbering_details': []}
            if project_name and module_name and testcase_id_string:
                print(f"[DELETE] Starting renumbering process for {project_name}-{module_name}")
                renumber_info = renumber_testcases_after_deletion(cursor, project_name, module_name, testcase_id_string)
            
            conn.commit()
            conn.close()
            
            total_execution_results_deleted = selenium_results_deleted + additional_deleted
            
            print(f"[SUCCESS] Completely deleted test case '{testcase_name}' and all related data:")
            print(f"  - Test steps table: {table_name}")
            print(f"  - Execution results: {total_execution_results_deleted} records")
            print(f"  - Main record: TestCases table")
            print(f"  - Renumbered test cases: {renumber_info['total_renumbered']}")
            
            return jsonify({
                'message': 'Test case deleted successfully with automatic renumbering',
                'details': {
                    'testcase_name': testcase_name,
                    'testcase_id': testcase_id_string,
                    'excel_mappings_deleted': excel_mappings_deleted,
                    'reusable_compositions_deleted': composition_deleted,
                    'execution_results_deleted': total_execution_results_deleted,
                    'renumbering': renumber_info
                }
            })
        except Exception as e:
            print(f"[ERROR] Error deleting test case: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Test Steps API
    @bp.route('/api/teststeps/<testcase_name>', methods=['GET'])
    def get_teststeps(testcase_name):
        try:
            testcase_name = unquote(testcase_name).strip()
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Get project and module info for the testcase to generate correct table name
            # Handle multiple testcases with same name by checking query parameters
            project_name_param = request.args.get('project_name')
            module_name_param = request.args.get('module_name')
    
            if project_name_param and module_name_param:
                # Specific project/module requested
                cursor.execute("""
                    SELECT tc.id, COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.name = ? AND COALESCE(p1.name, p2.name, 'Unknown') = ? AND COALESCE(m.module_name, 'Unknown') = ?
                """, (testcase_name, project_name_param, module_name_param))
    
                metadata = cursor.fetchone()
                if metadata:
                    table_name = generate_unique_table_name(project_name_param, module_name_param, testcase_name)
                else:
                    return jsonify({'error': f'Test case "{testcase_name}" not found in project "{project_name_param}" and module "{module_name_param}"'}), 404
            else:
                # No specific project/module - check if multiple exist
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.name = ?
                """, (testcase_name,))
    
                metadata_list = cursor.fetchall()
                if not metadata_list:
                    return jsonify({'error': f'Test case "{testcase_name}" not found'}), 404
    
                if len(metadata_list) > 1:
                    # Multiple testcases with same name - return error asking for clarification
                    return jsonify({
                        'error': f'Multiple test cases found with name "{testcase_name}". Please specify project_name and module_name as query parameters.',
                        'available_options': [{'project': row[0], 'module': row[1]} for row in metadata_list]
                    }), 400
    
                # Single testcase found
                metadata = metadata_list[0]
                project_name = metadata[0]
                module_name = metadata[1]
                table_name = generate_unique_table_name(project_name, module_name, testcase_name)
    
            ensure_test_step_metadata_columns(cursor, table_name)
            cursor.execute(f"SELECT id, tc_id, step_no, test_step_description, element_name, action_type, xpath, [values], page, assertion_type, secondary_action, secondary_value FROM [{table_name}] ORDER BY step_no")
    
            steps = []
            for row in cursor.fetchall():
                steps.append({
                    'id': row[0],
                    'tc_id': row[1],
                    'step_no': row[2],
                    'test_step_description': row[3],
                    'element_name': row[4],
                    'action_type': row[5],
                    'xpath': row[6],
                    'values': row[7],
                    'page': row[8],
                    'assertion_type': row[9],
                    'secondary_action': row[10],
                    'secondary_value': row[11]
                })
    
            conn.close()
            return jsonify(steps)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/teststeps/<testcase_name>', methods=['POST'])
    def create_teststep(testcase_name):
        try:
            testcase_name = unquote(testcase_name).strip()
            data = request.json
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Get project and module info for the testcase to generate correct table name
            # Handle multiple testcases with same name by checking request data
            project_name_param = data.get('project_name')
            module_name_param = data.get('module_name')
    
            if project_name_param and module_name_param:
                # Specific project/module provided
                cursor.execute("""
                    SELECT tc.id, COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.name = ? AND COALESCE(p1.name, p2.name, 'Unknown') = ? AND COALESCE(m.module_name, 'Unknown') = ?
                """, (testcase_name, project_name_param, module_name_param))
    
                metadata = cursor.fetchone()
                if metadata:
                    table_name = generate_unique_table_name(project_name_param, module_name_param, testcase_name)
                else:
                    return jsonify({'error': f'Test case "{testcase_name}" not found in project "{project_name_param}" and module "{module_name_param}"'}), 404
            else:
                # No specific project/module - check if multiple exist
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.name = ?
                """, (testcase_name,))
    
                metadata_list = cursor.fetchall()
                if not metadata_list:
                    return jsonify({'error': f'Test case "{testcase_name}" not found'}), 404
    
                if len(metadata_list) > 1:
                    # Multiple testcases with same name - return error asking for clarification
                    return jsonify({
                        'error': f'Multiple test cases found with name "{testcase_name}". Please provide project_name and module_name in the request.',
                        'available_options': [{'project': row[0], 'module': row[1]} for row in metadata_list]
                    }), 400
    
                # Single testcase found
                metadata = metadata_list[0]
                project_name = metadata[0]
                module_name = metadata[1]
                table_name = generate_unique_table_name(project_name, module_name, testcase_name)
    
            print(f"Saving test step to table: {table_name}")
            # Check if table exists before insert
            cursor.execute(f"""
                SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'
            """, (table_name,))
            if cursor.fetchone()[0] == 0:
                return jsonify({'error': f"Test steps table '{table_name}' does not exist."}), 400
    
            # Get the proper testcase_id from TestCases table
            cursor.execute("SELECT testcase_id FROM TestCases WHERE name = ?", (testcase_name,))
            testcase_result = cursor.fetchone()
            proper_testcase_id = testcase_result[0] if testcase_result else testcase_name
            print(f"Using testcase_id: {proper_testcase_id} for test case: {testcase_name}")
    
            ensure_test_step_metadata_columns(cursor, table_name)
            cursor.execute(f"""
                INSERT INTO [{table_name}] (tc_id, step_no, test_step_description, element_name, action_type, xpath, [values], page, assertion_type, secondary_action, secondary_value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                proper_testcase_id, data['step_no'], data['test_step_description'],
                data['element_name'], data['action_type'], data.get('xpath', ''), data.get('values', ''), data.get('page', None),
                data.get('assertion_type', None), data.get('secondary_action', None), data.get('secondary_value', None)
            ))
            step_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
            conn.commit()
            conn.close()
            print(f"[SUCCESS] Test step saved with ID: {step_id}")
            return jsonify({'id': step_id, 'message': 'Test step created successfully'})
        except Exception as e:
            print(f"[ERROR] Error saving test step: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/teststeps/<testcase_name>/bulk', methods=['POST'])
    def create_teststeps_bulk(testcase_name):
        try:
            testcase_name = unquote(testcase_name).strip()
            data = request.json
            steps = data.get('steps', [])
            if not steps:
                return jsonify({'error': 'No test steps provided'}), 400
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Get project and module info for the testcase to generate correct table name
            # First try to find by exact testcase name (may return multiple if duplicates exist)
            cursor.execute("""
                SELECT tc.id, COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                       COALESCE(m.module_name, 'Unknown') as module_name
                FROM TestCases tc
                LEFT JOIN Modules m ON tc.module_id = m.id
                LEFT JOIN Projects p1 ON tc.project_id = p1.id
                LEFT JOIN Projects p2 ON m.project_id = p2.id
                WHERE tc.name = ?
                ORDER BY tc.id
            """, (testcase_name,))
    
            testcase_records = cursor.fetchall()
    
            if not testcase_records:
                return jsonify({'error': f'Test case "{testcase_name}" not found'}), 404
    
            if len(testcase_records) > 1:
                # Multiple testcases with same name - need project/module context from request
                project_name = data.get('project_name')
                module_name = data.get('module_name')
    
                if not project_name or not module_name:
                    return jsonify({
                        'error': f'Multiple test cases found with name "{testcase_name}". Please provide project_name and module_name in the request.'
                    }), 400
    
                # Find the matching record
                matching_record = None
                for record in testcase_records:
                    if record[1] == project_name and record[2] == module_name:
                        matching_record = record
                        break
    
                if not matching_record:
                    return jsonify({
                        'error': f'Test case "{testcase_name}" not found in project "{project_name}" and module "{module_name}"'
                    }), 404
    
                table_name = generate_unique_table_name(project_name, module_name, testcase_name)
            else:
                # Single testcase found
                record = testcase_records[0]
                project_name = record[1]
                module_name = record[2]
                table_name = generate_unique_table_name(project_name, module_name, testcase_name)
    
            # Ensure table exists - create it if it doesn't
            cursor.execute(f"""
                SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'
            """, (table_name,))
            if cursor.fetchone()[0] == 0:
                print(f"Table {table_name} doesn't exist, creating it...")
                cursor.execute(f"""
                    CREATE TABLE [{table_name}] (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        tc_id NVARCHAR(MAX),
                        step_no INT,
                        test_step_description NVARCHAR(MAX),
                        element_name NVARCHAR(MAX),
                        action_type NVARCHAR(MAX),
                        xpath NVARCHAR(MAX),
                        [values] NVARCHAR(MAX),
                        expected_result NVARCHAR(MAX),
                        actual_result NVARCHAR(MAX),
                        status NVARCHAR(20) DEFAULT 'Not Executed',
                        page NVARCHAR(MAX) NULL,
                        assertion_type NVARCHAR(MAX) NULL,
                        secondary_action NVARCHAR(MAX) NULL,
                        secondary_value NVARCHAR(MAX) NULL
                    )
                """)
                print(f"[SUCCESS] Created table {table_name}")
    
            print(f"Bulk saving {len(steps)} test steps to table: {table_name}")
            # Check if table exists, if not create it
            cursor.execute(f"""
                SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'
            """, (table_name,))
            if cursor.fetchone()[0] == 0:
                print(f"Table {table_name} doesn't exist, creating it...")
                cursor.execute(f"""
                    CREATE TABLE [{table_name}] (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        tc_id NVARCHAR(MAX),
                        step_no INT,
                        test_step_description NVARCHAR(MAX),
                        element_name NVARCHAR(MAX),
                        action_type NVARCHAR(MAX),
                        xpath NVARCHAR(MAX),
                        [values] NVARCHAR(MAX),
                        expected_result NVARCHAR(MAX),
                        actual_result NVARCHAR(MAX),
                        status NVARCHAR(20) DEFAULT 'Not Executed',
                        page NVARCHAR(MAX) NULL,
                        assertion_type NVARCHAR(MAX) NULL,
                        secondary_action NVARCHAR(MAX) NULL,
                        secondary_value NVARCHAR(MAX) NULL
                    )
                """)
                print(f"[SUCCESS] Created table {table_name}")
            else:
                ensure_test_step_metadata_columns(cursor, table_name)
            ensure_test_steps_columns_unlimited(cursor, table_name)
    
            # Get the proper testcase_id from TestCases table
            cursor.execute("SELECT testcase_id FROM TestCases WHERE name = ?", (testcase_name,))
            testcase_result = cursor.fetchone()
            proper_testcase_id = testcase_result[0] if testcase_result else testcase_name
            print(f"Using testcase_id: {proper_testcase_id} for test case: {testcase_name}")
    
            # Clear existing steps if requested
            if data.get('clear_existing', False):
                cursor.execute(f"DELETE FROM [{table_name}]")
                print(f"[DELETE] Cleared existing steps from {table_name}")
            # Insert steps in bulk
            inserted_count = 0
            for step in steps:
                cursor.execute(f"""
                    INSERT INTO [{table_name}] (tc_id, step_no, test_step_description, element_name, action_type, xpath, [values], page, assertion_type, secondary_action, secondary_value)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    proper_testcase_id,
                    step['step_no'],
                    step['test_step_description'],
                    step['element_name'],
                    step['action_type'],
                    step.get('xpath', ''),
                    step.get('values', ''),
                    step.get('page', None),
                    step.get('assertion_type', None),
                    step.get('secondary_action', None),
                    step.get('secondary_value', None)
                ))
                inserted_count += 1
            conn.commit()
            conn.close()
            print(f"[SUCCESS] Bulk saved {inserted_count} test steps")
            return jsonify({'message': f'Successfully saved {inserted_count} test steps', 'count': inserted_count})
        except Exception as e:
            print(f"[ERROR] Error bulk saving test steps: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    def ensure_page_column_exists(cursor, table_name):
        """Ensure the 'page' column exists in the given test step table."""
        cursor.execute(f"""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? AND COLUMN_NAME = 'page')
            ALTER TABLE [{table_name}] ADD page NVARCHAR(MAX) NULL
        """, (table_name,))

    def ensure_test_step_metadata_columns(cursor, table_name):
        """Ensure optional test-step metadata columns exist for newer UIs."""
        ensure_page_column_exists(cursor, table_name)
        cursor.execute(f"""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? AND COLUMN_NAME = 'assertion_type')
            ALTER TABLE [{table_name}] ADD assertion_type NVARCHAR(MAX) NULL
        """, (table_name,))
        cursor.execute(f"""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? AND COLUMN_NAME = 'secondary_action')
            ALTER TABLE [{table_name}] ADD secondary_action NVARCHAR(MAX) NULL
        """, (table_name,))
        cursor.execute(f"""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? AND COLUMN_NAME = 'secondary_value')
            ALTER TABLE [{table_name}] ADD secondary_value NVARCHAR(MAX) NULL
        """, (table_name,))
    
    def ensure_test_steps_columns_unlimited(cursor, table_name):
        """Ensure test step text columns are NVARCHAR(MAX) to avoid length caps."""
        escaped_table_name = table_name.replace(']', ']]')
        for column_name in [
            'test_step_description',
            'element_name',
            'action_type',
            'values',
            'expected_result',
            'actual_result',
            'page',
            'assertion_type',
            'secondary_action',
            'secondary_value'
        ]:
            cursor.execute(f"""
                IF EXISTS (
                    SELECT 1
                    FROM sys.columns
                    WHERE object_id = OBJECT_ID(N'[dbo].[{escaped_table_name}]')
                      AND name = '{column_name}'
                      AND max_length <> -1
                )
                ALTER TABLE [dbo].[{escaped_table_name}] ALTER COLUMN [{column_name}] NVARCHAR(MAX) NULL
            """)
    
    # Debug endpoint to see what test cases exist
    @bp.route('/api/debug-testcases', methods=['GET'])
    def debug_testcases():
        """Debug endpoint to see all test cases and their IDs"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Get all test cases
            cursor.execute("""
                SELECT id, testcase_id, name, project_id, module_id, created_date, status
                FROM TestCases 
                ORDER BY testcase_id
            """)
            
            testcases = cursor.fetchall()
            
            result = []
            for row in testcases:
                result.append({
                    'id': row[0],
                    'testcase_id': row[1],
                    'name': row[2],
                    'project_id': row[3],
                    'module_id': row[4],
                    'created_date': str(row[5]) if row[5] else None,
                    'status': row[6]
                })
            
            conn.close()
            
            return jsonify({
                'success': True,
                'testcases': result,
                'count': len(result)
            })
            
        except Exception as e:
            print(f"[ERROR] Debug error: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/api/debug-id-generation', methods=['POST'])
    def debug_id_generation():
        """Debug endpoint to see what ID would be generated for a test case"""
        try:
            data = request.json
            project_name = data.get('project_name', 'IRCTC')
            module_name = data.get('module_name', 'Train')
            testcase_name = data.get('testcase_name', 'TestCase')
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Sanitize components (same as generate_testcase_id)
            proj_part = sanitize_id_component(project_name)
            mod_part = sanitize_id_component(module_name)
            tc_part = sanitize_id_component(testcase_name)
            
            # Get the exact prefix that will be searched
            exact_prefix = f"{proj_part}_{mod_part}_"
            
            # Get existing IDs
            cursor.execute("""
                SELECT testcase_id FROM TestCases 
                WHERE testcase_id LIKE ?
                ORDER BY testcase_id
            """, (f"{exact_prefix}%_TC%",))
            
            all_matching_ids = cursor.fetchall()
            
            # Filter to ensure exact project-module match
            existing_ids = []
            import re
            for row in all_matching_ids:
                tc_id = row[0]
                if tc_id.startswith(exact_prefix):
                    remaining = tc_id[len(exact_prefix):]
                    if re.match(r'^.+_TC\d+$', remaining):
                        existing_ids.append(row)
            
            # Extract TC numbers
            existing_numbers = []
            for row in existing_ids:
                tc_id = row[0]
                match = re.search(r'_TC(\d+)$', tc_id)
                if match:
                    tc_num = int(match.group(1))
                    existing_numbers.append(tc_num)
            
            # Find next available number
            if existing_numbers:
                existing_numbers.sort()
                next_num = 1
                for num in existing_numbers:
                    if num == next_num:
                        next_num += 1
                    else:
                        break
            else:
                next_num = 1
            
            # Generate the ID
            generated_id = f"{proj_part}_{mod_part}_{tc_part}_TC{next_num:03d}"
            
            conn.close()
            
            return jsonify({
                'success': True,
                'debug_info': {
                    'project_name': project_name,
                    'module_name': module_name,
                    'testcase_name': testcase_name,
                    'sanitized_project': proj_part,
                    'sanitized_module': mod_part,
                    'sanitized_testcase': tc_part,
                    'exact_prefix': exact_prefix,
                    'all_matching_ids': [row[0] for row in all_matching_ids],
                    'filtered_existing_ids': [row[0] for row in existing_ids],
                    'existing_numbers': existing_numbers,
                    'next_available_number': next_num,
                    'generated_id': generated_id
                }
            })
            
        except Exception as e:
            print(f"[ERROR] Debug ID generation error: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/fix-testcase-ids', methods=['POST'])
    def fix_testcase_ids():
        """Utility endpoint to fix tc_id values in existing test step tables"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Get all test cases
            cursor.execute("SELECT id, testcase_id, name FROM TestCases WHERE testcase_id IS NOT NULL")
            testcases = cursor.fetchall()
            
            fixed_count = 0
            results = []
            
            for testcase in testcases:
                testcase_db_id, proper_testcase_id, testcase_name = testcase
    
                # Get project and module info for generating unique table name
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.id = ?
                """, (testcase_db_id,))
    
                metadata = cursor.fetchone()
                if metadata:
                    project_name = metadata[0]
                    module_name = metadata[1]
                    table_name = generate_unique_table_name(project_name, module_name, testcase_name)
                else:
                    # Fallback to old naming
                    table_name = sanitize_table_name(testcase_name)
                
                try:
                    # Check if table exists
                    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (table_name,))
                    if cursor.fetchone()[0] == 0:
                        results.append({
                            'testcase_name': testcase_name,
                            'status': 'skipped',
                            'reason': 'table_not_found'
                        })
                        continue
                    
                    # Check if there are steps with incorrect tc_id
                    cursor.execute(f"""
                        SELECT COUNT(*) FROM [{table_name}] 
                        WHERE tc_id != ? AND tc_id IS NOT NULL
                    """, (proper_testcase_id,))
                    
                    incorrect_count = cursor.fetchone()[0]
                    
                    if incorrect_count > 0:
                        # Update all tc_id values to the proper testcase_id
                        cursor.execute(f"""
                            UPDATE [{table_name}] 
                            SET tc_id = ?
                            WHERE tc_id != ? OR tc_id IS NULL
                        """, (proper_testcase_id, proper_testcase_id))
                        
                        fixed_count += 1
                        results.append({
                            'testcase_name': testcase_name,
                            'table_name': table_name,
                            'proper_testcase_id': proper_testcase_id,
                            'status': 'fixed',
                            'steps_updated': incorrect_count
                        })
                        print(f"[FIX] Updated {incorrect_count} steps in {table_name} with proper tc_id: {proper_testcase_id}")
                    else:
                        results.append({
                            'testcase_name': testcase_name,
                            'status': 'already_correct',
                            'proper_testcase_id': proper_testcase_id
                        })
                        
                except Exception as table_error:
                    results.append({
                        'testcase_name': testcase_name,
                        'status': 'error',
                        'error': str(table_error)
                    })
                    print(f"[ERROR] Failed to fix {testcase_name}: {str(table_error)}")
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': f'Fixed tc_id values for {fixed_count} test cases',
                'total_testcases': len(testcases),
                'fixed_count': fixed_count,
                'results': results
            })
            
        except Exception as e:
            print(f"[ERROR] Error fixing testcase IDs: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/renumber-testcases', methods=['POST'])
    def renumber_testcases_endpoint():
        """Manually renumber test cases in a specific project-module"""
        try:
            data = request.get_json()
            project_name = data.get('project_name')
            module_name = data.get('module_name')
            
            if not project_name or not module_name:
                return jsonify({
                    'success': False,
                    'error': 'project_name and module_name are required'
                }), 400
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            print(f"[RENUMBER API] Manual renumbering requested for {project_name}-{module_name}")
            
            # Call the renumbering function
            renumber_info = renumber_testcases_after_deletion(cursor, project_name, module_name, "")
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': f'Successfully renumbered {renumber_info["total_renumbered"]} test cases',
                'details': renumber_info
            })
            
        except Exception as e:
            print(f"[ERROR] Manual renumbering error: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/api/populate-missing-testcase-metadata', methods=['POST'])
    def populate_missing_testcase_metadata():
        """Populate missing project_id and module_id in TestCases table by parsing testcase_id"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            print("[POPULATE_METADATA] Starting population of missing project_id and module_id...")
            
            # Get all TestCases that have testcase_id but missing project_id or module_id
            cursor.execute("""
                SELECT id, name, testcase_id, project_id, module_id
                FROM TestCases
                WHERE testcase_id IS NOT NULL 
                AND testcase_id != ''
                AND (project_id IS NULL OR module_id IS NULL)
            """)
            
            testcases_to_fix = cursor.fetchall()
            
            fix_summary = {
                'total_testcases_checked': len(testcases_to_fix),
                'project_ids_populated': 0,
                'module_ids_populated': 0,
                'fixes_applied': []
            }
            
            for testcase in testcases_to_fix:
                testcase_db_id, testcase_name, testcase_id, current_project_id, current_module_id = testcase
                
                print(f"[POPULATE_METADATA] Processing testcase: {testcase_name} (ID: {testcase_id})")
                
                # Parse project and module names from testcase_id
                # Format: projectname_modulename_testcasename_TC001
                if testcase_id and '_TC' in testcase_id:
                    # Remove the _TC### part to get the base
                    base_id = testcase_id.rsplit('_TC', 1)[0]
                    # Split by underscores and assume first two parts are project and module
                    parts = base_id.split('_')
                    if len(parts) >= 2:
                        project_name_from_id = parts[0]
                        module_name_from_id = parts[1]
                        
                        print(f"[POPULATE_METADATA] Parsed from ID: Project='{project_name_from_id}', Module='{module_name_from_id}'")
                        
                        populated_project_id = current_project_id
                        populated_module_id = current_module_id
                        
                        # Find or create project if missing
                        if not current_project_id:
                            cursor.execute("SELECT id FROM Projects WHERE name = ?", (project_name_from_id,))
                            project_result = cursor.fetchone()
                            if project_result:
                                populated_project_id = project_result[0]
                                print(f"[POPULATE_METADATA] Found existing project: {project_name_from_id} (ID: {populated_project_id})")
                            else:
                                # Create new project
                                cursor.execute("""
                                    INSERT INTO Projects (name, description, status)
                                    VALUES (?, ?, ?)
                                """, (project_name_from_id, f"Auto-created from testcase_id parsing", "Active"))
                                populated_project_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
                                print(f"[POPULATE_METADATA] Created new project: {project_name_from_id} (ID: {populated_project_id})")
                            
                            fix_summary['project_ids_populated'] += 1
                        
                        # Find or create module if missing
                        if not current_module_id and populated_project_id:
                            cursor.execute("SELECT id FROM Modules WHERE module_name = ? AND project_id = ?", (module_name_from_id, populated_project_id))
                            module_result = cursor.fetchone()
                            if module_result:
                                populated_module_id = module_result[0]
                                print(f"[POPULATE_METADATA] Found existing module: {module_name_from_id} (ID: {populated_module_id})")
                            else:
                                # Create new module
                                cursor.execute("""
                                    INSERT INTO Modules (module_name, description, project_id)
                                    VALUES (?, ?, ?)
                                """, (module_name_from_id, f"Auto-created from testcase_id parsing", populated_project_id))
                                populated_module_id = cursor.execute("SELECT @@IDENTITY").fetchone()[0]
                                print(f"[POPULATE_METADATA] Created new module: {module_name_from_id} (ID: {populated_module_id})")
                            
                            fix_summary['module_ids_populated'] += 1
                        
                        # Update the testcase with the populated IDs
                        update_needed = False
                        if not current_project_id and populated_project_id:
                            update_needed = True
                        if not current_module_id and populated_module_id:
                            update_needed = True
                        
                        if update_needed:
                            cursor.execute("""
                                UPDATE TestCases 
                                SET project_id = COALESCE(project_id, ?), 
                                    module_id = COALESCE(module_id, ?)
                                WHERE id = ?
                            """, (populated_project_id, populated_module_id, testcase_db_id))
                            
                            fix_summary['fixes_applied'].append({
                                'testcase_name': testcase_name,
                                'testcase_id': testcase_id,
                                'project_name': project_name_from_id,
                                'module_name': module_name_from_id,
                                'populated_project_id': populated_project_id,
                                'populated_module_id': populated_module_id
                            })
                            
                            print(f"[POPULATE_METADATA] Updated testcase {testcase_name} with project_id={populated_project_id}, module_id={populated_module_id}")
                    else:
                        print(f"[POPULATE_METADATA] Could not parse project/module from testcase_id: {testcase_id}")
                else:
                    print(f"[POPULATE_METADATA] Invalid testcase_id format: {testcase_id}")
            
            conn.commit()
            conn.close()
            
            print(f"[SUCCESS] Metadata population completed. Projects: {fix_summary['project_ids_populated']}, Modules: {fix_summary['module_ids_populated']}")
            
            return jsonify({
                'success': True,
                'message': f'Successfully populated {fix_summary["project_ids_populated"]} project_ids and {fix_summary["module_ids_populated"]} module_ids',
                'fix_summary': fix_summary
            })
            
        except Exception as e:
            print(f"[ERROR] Error populating testcase metadata: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/fix-project-module-names', methods=['POST'])
    def fix_project_module_names():
        """Fix missing/incorrect project and module names in existing test execution results"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            print("[FIX_METADATA] Starting project/module name fix for execution results...")
            
            # Get all selenium_results that have missing or 'Unknown' project/module names
            cursor.execute("""
                SELECT DISTINCT sr.testcase_name
                FROM selenium_results sr
                WHERE sr.projectname IS NULL OR sr.projectname = '' OR sr.projectname = 'Unknown Project'
                   OR sr.modulename IS NULL OR sr.modulename = '' OR sr.modulename = 'Unknown Module'
            """)
            
            problem_testcases = cursor.fetchall()
            
            fix_summary = {
                'total_testcases_checked': len(problem_testcases),
                'total_results_updated': 0,
                'fixes_applied': []
            }
            
            for (testcase_name,) in problem_testcases:
                print(f"[FIX_METADATA] Processing testcase: {testcase_name}")
                
                # Get the correct project and module info from TestCases table
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown Project') as project_name,
                           COALESCE(m.module_name, 'Unknown Module') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.name = ?
                """, (testcase_name,))
                
                testcase_metadata = cursor.fetchone()
                
                if testcase_metadata:
                    correct_project_name = testcase_metadata[0]
                    correct_module_name = testcase_metadata[1]
                    
                    # Count how many results need updating
                    cursor.execute("""
                        SELECT COUNT(*) FROM selenium_results
                        WHERE testcase_name = ? AND (
                            projectname IS NULL OR projectname = '' OR projectname = 'Unknown Project' OR
                            modulename IS NULL OR modulename = '' OR modulename = 'Unknown Module'
                        )
                    """, (testcase_name,))
                    
                    results_to_update = cursor.fetchone()[0]
                    
                    if results_to_update > 0:
                        # Update the execution results with correct metadata
                        cursor.execute("""
                            UPDATE selenium_results 
                            SET projectname = ?, modulename = ?
                            WHERE testcase_name = ? AND (
                                projectname IS NULL OR projectname = '' OR projectname = 'Unknown Project' OR
                                modulename IS NULL OR modulename = '' OR modulename = 'Unknown Module'
                            )
                        """, (correct_project_name, correct_module_name, testcase_name))
                        
                        fix_summary['total_results_updated'] += results_to_update
                        fix_summary['fixes_applied'].append({
                            'testcase_name': testcase_name,
                            'correct_project_name': correct_project_name,
                            'correct_module_name': correct_module_name,
                            'results_updated': results_to_update
                        })
                        
                        print(f"[FIX_METADATA] Fixed {results_to_update} results for {testcase_name}: Project='{correct_project_name}', Module='{correct_module_name}'")
                else:
                    print(f"[FIX_METADATA] No metadata found in TestCases table for: {testcase_name}")
            
            conn.commit()
            conn.close()
            
            print(f"[SUCCESS] Project/Module name fix completed. Updated {fix_summary['total_results_updated']} results across {len(fix_summary['fixes_applied'])} test cases.")
            
            return jsonify({
                'success': True,
                'message': f'Successfully fixed project/module names for {fix_summary["total_results_updated"]} execution results',
                'fix_summary': fix_summary
            })
            
        except Exception as e:
            print(f"[ERROR] Error fixing project/module names: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    

    @bp.route('/api/testcases/filtered', methods=['GET'])
    def get_testcases_filtered():
        """Get test cases with optional suite_type and module_id filters"""
        try:
            actor = _current_actor()
            suite_type = request.args.get('suite_type')
            module_id = request.args.get('module_id')
    
            if not module_id:
                return jsonify({'error': 'module_id parameter is required'}), 400
    
            conn = get_db_connection()
            cursor = conn.cursor()

            if not _owned_row(cursor, "Modules", "id", module_id, "id", actor=actor):
                conn.close()
                return jsonify({'error': 'Module not found'}), 404
    
            # Build query based on parameters
            query = """
                SELECT id, testcase_id, name, description, project_id, module_id, created_date, status, priority, suite_type
                FROM TestCases
                WHERE module_id = ?
            """
            params = [module_id]
            if not _is_admin(actor):
                query += " AND owner_email = ?"
                params.append(actor.email)
    
            if suite_type:
                if suite_type.lower() == 'null':
                    # Handle NULL suite_type
                    query += " AND suite_type IS NULL"
                else:
                    query += " AND suite_type = ?"
                    params.append(suite_type)
    
            query += " ORDER BY id ASC"
    
            cursor.execute(query, params)
    
            testcases = []
            for row in cursor.fetchall():
                testcases.append({
                    'id': row[0],
                    'testcase_id': row[1],
                    'name': row[2],
                    'description': row[3],
                    'project_id': row[4],
                    'module_id': row[5],
                    'created_date': format_timestamp(row[6]) if row[6] else None,
                    'status': row[7],
                    'priority': row[8],
                    'suite_type': row[9]
                })
    
            conn.close()
    
            return jsonify({
                'test_cases': testcases,
                'total_count': len(testcases),
                'filters': {
                    'module_id': module_id,
                    'suite_type': suite_type
                }
            })
    
        except Exception as e:
            print(f"[ERROR] Get testcases filtered error: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/cleanup-orphaned-data', methods=['POST'])
    def cleanup_orphaned_data():
        """Clean up orphaned test execution data that no longer has corresponding test cases"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
    
            # Get all existing test case names from TestCases table
            cursor.execute("SELECT name FROM TestCases")
            existing_testcases = {row[0] for row in cursor.fetchall()}
    
            # Get all test case names from selenium_results
            cursor.execute("SELECT DISTINCT testcase_name FROM selenium_results WHERE testcase_name IS NOT NULL")
            results_testcases = {row[0] for row in cursor.fetchall()}
    
            # Find orphaned test case names (exist in results but not in TestCases)
            orphaned_testcases = results_testcases - existing_testcases
    
            deletion_details = {
                'total_deleted': 0,
                'orphaned_testcases': list(orphaned_testcases),
                'deleted_records': []
            }
    
            # Delete orphaned records
            for orphaned_testcase in orphaned_testcases:
                # Count records before deletion
                cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_name = ?", (orphaned_testcase,))
                record_count = cursor.fetchone()[0]
    
                # Delete the orphaned records
                cursor.execute("DELETE FROM selenium_results WHERE testcase_name = ?", (orphaned_testcase,))
    
                deletion_details['total_deleted'] += record_count
                deletion_details['deleted_records'].append({
                    'testcase_name': orphaned_testcase,
                    'records_deleted': record_count
                })
    
                print(f"[CLEANUP] Deleted {record_count} orphaned records for test case: {orphaned_testcase}")
    
            # Also clean up records where testcase_name is NULL or empty
            cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_name IS NULL OR testcase_name = ''")
            null_records = cursor.fetchone()[0]
    
            if null_records > 0:
                cursor.execute("DELETE FROM selenium_results WHERE testcase_name IS NULL OR testcase_name = ''")
                deletion_details['total_deleted'] += null_records
                deletion_details['deleted_records'].append({
                    'testcase_name': 'NULL/Empty records',
                    'records_deleted': null_records
                })
                print(f"[CLEANUP] Deleted {null_records} records with NULL/empty testcase_name")
    
            conn.commit()
            conn.close()
    
            print(f"[SUCCESS] Cleanup completed. Total deleted: {deletion_details['total_deleted']} records")
    
            return jsonify({
                'success': True,
                'message': f'Successfully cleaned up {deletion_details["total_deleted"]} orphaned records',
                'details': deletion_details
            })
    
        except Exception as e:
            print(f"[ERROR] Cleanup orphaned data error: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    register_reusable_design_routes(
        bp,
        get_db_connection=globals().get('get_db_connection', shared_get_db_connection),
        current_actor=_current_actor,
        is_admin=_is_admin,
    )


    return bp
