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


from common.auth_context import get_current_user, get_current_user_email, is_preflight_request


def create_ai_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('ai', __name__)

    def _is_admin(actor=None) -> bool:
        actor = actor or get_current_user()
        return bool(actor and actor.role == "Admin")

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
    
            # Read BRD files content
            brd_content = ""
            excel_files = []  # Initialize here to collect Excel file data
            for brd_file in brd_files:
                file_id = brd_file.get('id')
                if not file_id:
                    continue
    
                cursor.execute("""
                    SELECT file_path, original_name, file_type
                    FROM BRD
                    WHERE id = ? AND uploaded_by = ?
                """, (file_id, user_email))
    
                file_row = cursor.fetchone()
                if file_row:
                    file_path, original_name, file_type = file_row
    
                    if os.path.exists(file_path):
                        try:
                            # Read file content based on type
                            if file_type == 'pdf':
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
                            elif file_type == 'excel':
                                print(f"[EXCEL] Processing Excel file: {original_name}")
                                # Parse Excel file directly to extract test cases
                                try:
                                    import pandas as pd
                                    print(f"[EXCEL] Reading Excel file with pandas...")
                                    excel_data = pd.read_excel(file_path, sheet_name=None)  # Read all sheets
                                    print(f"[EXCEL] Successfully read {len(excel_data)} sheets from Excel file")
                                except Exception as excel_error:
                                    print(f"[EXCEL] Error reading Excel file: {str(excel_error)}")
                                    continue
    
                                # Store Excel data for direct processing instead of text conversion
                                excel_testcases = []
                                for sheet_name, df in excel_data.items():
                                    print(f"[EXCEL] Processing sheet: {sheet_name}")
                                    print(f"[EXCEL] Columns found: {list(df.columns)}")
    
                                    # Skip empty sheets
                                    if df.empty:
                                        print(f"[EXCEL] Skipping empty sheet: {sheet_name}")
                                        continue
    
                                    # Convert DataFrame to list of dicts for processing, skip header row
                                    # Since the first row contains headers like "Test Case Name", skip it
                                    sheet_data = df.to_dict('records')
                                    print(f"[EXCEL] Initial sheet_data length: {len(sheet_data)}")
                                    if sheet_data:
                                        print(f"[EXCEL] First row keys: {list(sheet_data[0].keys())}")
                                        print(f"[EXCEL] First row values: {sheet_data[0]}")
    
                                    # Temporarily disable header detection to debug
                                    print(f"[EXCEL] Temporarily disabling header detection for debugging")
                                    print(f"[EXCEL] Processing all {len(sheet_data)} rows including potential headers")
                                    # if sheet_data and len(sheet_data) > 0:
                                    #     # Check if first row looks like headers
                                    #     first_row = sheet_data[0]
                                    #     header_keywords = ['test case name', 'description', 'test steps']
                                    #     is_header = any(
                                    #         any(keyword in str(first_row.get(col, '')).lower() for keyword in header_keywords)
                                    #         for col in [tc_column, tc_desc_column, step_desc_column]
                                    #         if col in first_row
                                    #     )
    
                                    #     print(f"[EXCEL] Header detection - tc_column: {tc_column}, tc_desc_column: {tc_desc_column}, step_desc_column: {step_desc_column}")
                                    #     print(f"[EXCEL] Header keywords check: {header_keywords}")
                                    #     print(f"[EXCEL] Is header detected: {is_header}")
    
                                    #     if is_header:
                                    #         print(f"[EXCEL] Skipping header row")
                                    #         sheet_data = sheet_data[1:]
                                    #     else:
                                    #         print(f"[EXCEL] No header detected, processing all {len(sheet_data)} rows")
                                    # else:
                                    #     print(f"[EXCEL] No data rows found in sheet")
    
                                    # Identify columns more flexibly - handle both named and numeric columns
                                    tc_column = None
                                    tc_desc_column = None
                                    step_desc_column = None
                                    expected_result_column = None
    
                                    print(f"[EXCEL] Available columns: {list(df.columns)}")
    
                                    def _is_non_empty_cell(value):
                                        return value is not None and not pd.isna(value) and str(value).strip() != ''
    
                                    # First, try to find columns by name (for properly formatted Excel files)
                                    for col in df.columns:
                                        col_lower = str(col).lower().strip()
                                        # Keep this strict; matching bare 'tc' causes false positives
                                        if any(keyword in col_lower for keyword in ['testcase', 'test_case', 'test case', 'tc name', 'testcasename', 'test case name', 'test name', 'casename']):
                                            tc_column = col
                                            print(f"[EXCEL] Found test case column: '{col}' (col_lower: '{col_lower}')")
                                            break
    
                                    # Find test case description column
                                    for col in df.columns:
                                        col_lower = str(col).lower().strip()
                                        # Look for description column that doesn't contain step/action keywords
                                        if ('description' in col_lower or 'desc' in col_lower) and \
                                           not ('step' in col_lower or 'action' in col_lower):
                                            tc_desc_column = col
                                            print(f"[EXCEL] Found test case description column: '{col}'")
                                            break
    
                                    # Find test step description column
                                    for col in df.columns:
                                        col_lower = str(col).lower().strip()
                                        # Look for step/action columns, or description columns that might contain steps
                                        if (('step' in col_lower or 'action' in col_lower) and \
                                           ('description' in col_lower or 'desc' in col_lower or 'detail' in col_lower)) or \
                                           (col_lower == 'description' and tc_desc_column and col != tc_desc_column) or \
                                           ('test step' in col_lower) or \
                                           ('step' in col_lower and 'test' in col_lower):
                                            step_desc_column = col
                                            print(f"[EXCEL] Found test step description column: '{col}'")
                                            break
    
                                    # Find expected result column
                                    for col in df.columns:
                                        col_lower = str(col).lower().strip()
                                        if 'expected' in col_lower and ('result' in col_lower or 'outcome' in col_lower):
                                            expected_result_column = col
                                            print(f"[EXCEL] Found expected result column: '{col}'")
                                            break
    
                                    # Fallback: if columns not detected, assume positions based on user's format
                                    # User's format: Test Case Name | Description | Test Steps Description
                                    # This handles both named columns and numeric columns (0, 1, 2)
                                    if not tc_column and len(df.columns) >= 1:
                                        tc_column = df.columns[0]
                                        print(f"[EXCEL] Fallback: Assuming first column '{tc_column}' is test case column")
    
                                    if not tc_desc_column and len(df.columns) >= 2:
                                        tc_desc_column = df.columns[1]
                                        print(f"[EXCEL] Fallback: Assuming second column '{tc_desc_column}' is test case description column")
    
                                    if not step_desc_column and len(df.columns) >= 3:
                                        step_desc_column = df.columns[2]
                                        print(f"[EXCEL] Fallback: Assuming third column '{step_desc_column}' is test step description column")
    
                                    print(f"[EXCEL] Final column mapping: TC='{tc_column}', Desc='{tc_desc_column}', Steps='{step_desc_column}'")
    
                                    if not tc_column:
                                        print(f"[EXCEL] ERROR: No test case column found in sheet {sheet_name}. Available columns: {list(df.columns)}")
                                        continue
    
                                    if not step_desc_column:
                                        print(f"[EXCEL] ERROR: No test step description column found in sheet {sheet_name}. Available columns: {list(df.columns)}")
                                        continue
    
                                    # Group by test case - handle multi-row format where test case name only appears in first row
                                    testcase_groups = {}
                                    current_tc_name = None
                                    current_tc_rows = []
    
                                    print(f"[EXCEL] Processing {len(sheet_data)} rows for test case grouping")
    
                                    for row_idx, row in enumerate(sheet_data):
                                        print(f"[EXCEL] Processing row {row_idx}: {row}")
    
                                        # Temporarily disable empty row detection for debugging
                                        print(f"  [EXCEL] Temporarily disabling empty row detection")
                                        # # Skip completely empty rows (rows where all key columns are empty/NaN)
                                        # is_empty_row = True
                                        # for col in [tc_column, tc_desc_column, step_desc_column]:
                                        #     print(f"  [EXCEL] Checking column {col}: in row = {col in row}")
                                        #     if col and col in row:
                                        #         cell_value = row.get(col)
                                        #         print(f"    [EXCEL] Cell value: '{cell_value}' (type: {type(cell_value)})")
                                        #         # Be more lenient with empty cell detection
                                        #         cell_str = str(cell_value).strip() if cell_value is not None else ''
                                        #         is_valid_value = cell_str != '' and cell_str.lower() not in ['nan', 'none']
                                        #         print(f"    [EXCEL] Is valid value: {is_valid_value}")
                                        #         if is_valid_value:
                                        #             is_empty_row = False
                                        #             break
    
                                        # print(f"  [EXCEL] Row {row_idx} is_empty_row: {is_empty_row}")
                                        # if is_empty_row:
                                        #     print(f"[EXCEL] Skipping empty row {row_idx}")
                                        #     continue
    
                                        # Get the raw value from the test case column
                                        raw_tc_value = row.get(tc_column)
                                        print(f"[EXCEL] Row {row_idx} - TC column value: '{raw_tc_value}' (type: {type(raw_tc_value)})")
    
                                        # Check if it's a valid test case name (not NaN and not empty)
                                        is_valid_tc_name = (raw_tc_value is not None and
                                                           not (pd.isna(raw_tc_value)) and
                                                           str(raw_tc_value).strip() != '')
    
                                        print(f"[EXCEL] Row {row_idx} - is_valid_tc_name: {is_valid_tc_name}")
    
                                        if is_valid_tc_name:
                                            tc_name = str(raw_tc_value).strip()
                                            print(f"[EXCEL] Row {row_idx} - Found test case name: '{tc_name}'")
    
                                            # Save previous group if it exists
                                            if current_tc_name and current_tc_rows:
                                                if current_tc_name not in testcase_groups:
                                                    testcase_groups[current_tc_name] = []
                                                testcase_groups[current_tc_name].extend(current_tc_rows)
                                                print(f"[EXCEL] Saved previous group '{current_tc_name}' with {len(current_tc_rows)} rows")
    
                                            # Start new group
                                            current_tc_name = tc_name
                                            current_tc_rows = [row]
                                            print(f"[EXCEL] Started new test case group: '{tc_name}'")
                                        else:
                                            # Continue adding to current group if we have a current test case
                                            if current_tc_name:
                                                current_tc_rows.append(row)
                                                print(f"[EXCEL] Added row {row_idx} to existing test case group: '{current_tc_name}' (now {len(current_tc_rows)} rows)")
                                            else:
                                                print(f"[EXCEL] WARNING: Row {row_idx} has no test case name but no current group exists - skipping")
    
                                    # Don't forget the last group
                                    if current_tc_name and current_tc_rows:
                                        if current_tc_name not in testcase_groups:
                                            testcase_groups[current_tc_name] = []
                                        testcase_groups[current_tc_name].extend(current_tc_rows)
                                        print(f"[EXCEL] Saved final group '{current_tc_name}' with {len(current_tc_rows)} rows")
    
                                    print(f"[EXCEL] Final grouping result: {len(testcase_groups)} test cases")
                                    for tc_name, rows in testcase_groups.items():
                                        print(f"  - '{tc_name}': {len(rows)} rows")
    
                                    print(f"[EXCEL] Found {len(testcase_groups)} unique test cases in sheet {sheet_name}")
    
                                    # Process each test case in the same order they appear in Excel
                                    for tc_name, rows in testcase_groups.items():
                                        print(f"[EXCEL] Processing test case '{tc_name}' with {len(rows)} rows")
                                        for i, row in enumerate(rows):
                                            tc_val = str(row.get(tc_column, '')).strip() if tc_column else ''
                                            desc_val = str(row.get(tc_desc_column, '')).strip() if tc_desc_column else ''
                                            step_val = str(row.get(step_desc_column, '')).strip() if step_desc_column else ''
                                            print(f"  [EXCEL] Grouped row {i}: tc='{tc_val}', desc='{desc_val}', step='{step_val}'")
    
                                        # Debug: Check for duplicate steps within this test case
                                        all_steps_in_group = []
                                        for row in rows:
                                            step_val = row.get(step_desc_column)
                                            if _is_non_empty_cell(step_val):
                                                all_steps_in_group.append(str(step_val).strip())
    
                                        print(f"[EXCEL] Unique steps in '{tc_name}': {len(set(all_steps_in_group))} out of {len(all_steps_in_group)} total")
                                        if len(set(all_steps_in_group)) != len(all_steps_in_group):
                                            print(f"[EXCEL] WARNING: Duplicate steps detected in '{tc_name}'!")
                                            from collections import Counter
                                            step_counts = Counter(all_steps_in_group)
                                            duplicates = [step for step, count in step_counts.items() if count > 1]
                                            print(f"[EXCEL] Duplicate steps: {duplicates}")
    
                                        # Skip empty test case names
                                        if not tc_name or str(tc_name).lower() in ['nan', 'none', '']:
                                            continue
    
                                        testcase_data = {
                                            'name': tc_name,
                                            'description': '',
                                            'priority': 'Medium',  # Default priority
                                            'suite_type': 'regression',  # Default suite type
                                            'test_steps': []
                                        }
    
                                        # Extract test case description from the first row
                                        if tc_desc_column:
                                            desc_value = rows[0].get(tc_desc_column)
                                            if desc_value is not None and not pd.isna(desc_value) and str(desc_value).strip():
                                                testcase_data['description'] = str(desc_value).strip()
                                                print(f"[EXCEL] Test case description: '{testcase_data['description']}'")
                                            else:
                                                print(f"[EXCEL] No valid description found, using default")
    
                                        # Extract test steps from all rows
                                        step_no = 1
                                        max_steps_per_testcase = 50  # Safety limit to prevent runaway processing
    
                                        for i, row in enumerate(rows):
                                            if step_no > max_steps_per_testcase:
                                                print(f"[EXCEL] WARNING: Reached maximum steps limit ({max_steps_per_testcase}) for test case '{tc_name}', stopping processing")
                                                break
    
                                            # Primary source: mapped step column; fallback: description/other non-empty columns.
                                            raw_step_value = row.get(step_desc_column)
                                            step_source = f"step column '{step_desc_column}'"
                                            if not _is_non_empty_cell(raw_step_value):
                                                if tc_desc_column and _is_non_empty_cell(row.get(tc_desc_column)):
                                                    raw_step_value = row.get(tc_desc_column)
                                                    step_source = f"description column '{tc_desc_column}'"
                                                else:
                                                    for col in df.columns:
                                                        if col == tc_column:
                                                            continue
                                                        candidate = row.get(col)
                                                        if _is_non_empty_cell(candidate):
                                                            raw_step_value = candidate
                                                            step_source = f"fallback column '{col}'"
                                                            break
    
                                            is_valid_step = _is_non_empty_cell(raw_step_value)
                                            step_desc = str(raw_step_value).strip() if is_valid_step else ''
                                            print(f"[EXCEL] Row {i}: raw_step='{raw_step_value}', source={step_source}, is_valid={is_valid_step}, step_desc='{step_desc}'")
    
                                            # Check if step_desc is valid
                                            if step_desc and step_desc.lower() not in ['nan', 'none', '']:
    
                                                expected_result = ''
                                                if expected_result_column:
                                                    exp_value = row.get(expected_result_column, '')
                                                    if _is_non_empty_cell(exp_value):
                                                        expected_result = str(exp_value).strip()
    
                                                testcase_data['test_steps'].append({
                                                    'step_no': step_no,
                                                    'description': step_desc,
                                                    'expected_result': expected_result
                                                })
                                                print(f"[EXCEL] Added step {step_no}: '{step_desc}'")
                                                step_no += 1
                                            else:
                                                print(f"[EXCEL] Skipped step {step_no}: step_desc='{step_desc}', is_empty={not step_desc}, is_nan_like={step_desc.lower() in ['nan', 'none', '']}")
    
                                        # Only add test case if it has steps
                                        if testcase_data['test_steps']:
                                            # Remove duplicate steps (same description)
                                            seen_descriptions = set()
                                            deduplicated_steps = []
    
                                            for step in testcase_data['test_steps']:
                                                step_desc = step['description'].strip()
                                                if step_desc not in seen_descriptions:
                                                    seen_descriptions.add(step_desc)
                                                    deduplicated_steps.append(step)
                                                else:
                                                    print(f"[EXCEL] Removed duplicate step: '{step_desc}'")
    
                                            # Update step numbers after deduplication
                                            for i, step in enumerate(deduplicated_steps, 1):
                                                step['step_no'] = i
    
                                            testcase_data['test_steps'] = deduplicated_steps
    
                                            # Debug: Check for duplicates in final test steps
                                            step_descriptions = [step['description'] for step in testcase_data['test_steps']]
                                            unique_steps = len(set(step_descriptions))
                                            total_steps = len(step_descriptions)
                                            print(f"[EXCEL] Final test case '{tc_name}' has {total_steps} steps ({unique_steps} unique) after deduplication")
    
                                            excel_testcases.append(testcase_data)
                                            print(f"[EXCEL] Successfully added test case '{tc_name}' with {len(testcase_data['test_steps'])} steps")
                                        else:
                                            print(f"[EXCEL] Skipped test case '{tc_name}' - no valid steps found")
    
                                # Store Excel data for later processing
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
                            continue
    
            conn.close()
    
            # Check if we have Excel files with direct test case data
            print(f"[DEBUG] Excel files found: {len(excel_files)}")
            if excel_files:
                print(f"[EXCEL] Found {len(excel_files)} Excel files with direct test case data")
                # Use Excel data directly instead of AI generation
                all_testcases = []
                for excel_file in excel_files:
                    all_testcases.extend(excel_file['testcases'])
    
                if all_testcases:
                    print(f"[EXCEL] Using {len(all_testcases)} test cases directly from Excel files")
                    testcases = all_testcases
                else:
                    return jsonify({'error': 'No valid test cases found in Excel files. Please ensure your Excel has columns for Test Case names and Test Step descriptions.'}), 400
            else:
                # Use traditional BRD processing with AI for non-Excel files
                if not brd_content.strip():
                    return jsonify({'error': 'No readable content found in BRD files'}), 400
    
                ai_runtime = get_brd_runtime_config()
    
                prompt = f"""
                Based on the following Business Requirements Document (BRD) content, generate comprehensive test cases for software testing.
    
                BRD Content:
                {brd_content[:10000]}  # Limit content to avoid token limits
    
                Please generate test cases in the following JSON format:
                {{
                    "testcases": [
                        {{
                            "name": "Test case name (clear and descriptive)",
                            "description": "Detailed description of what this test case validates",
                            "priority": "High/Medium/Low",
                            "suite_type": "smoke/sanity/regression/general/automation/development",
                            "test_steps": [
                                {{
                                    "step_no": 1,
                                    "description": "Step description",
                                    "expected_result": "Expected outcome"
                                }}
                            ]
                        }}
                    ]
                }}
    
                Requirements:
                1. Generate 5-15 test cases depending on the complexity of the BRD
                2. Each test case should have a clear, descriptive name
                3. Include detailed descriptions
                4. Set appropriate priority levels (High for critical functionality, Medium for important features, Low for nice-to-have)
                5. Assign appropriate suite_type based on test nature:
                   - 'smoke': Critical path tests, basic functionality validation
                   - 'sanity': Quick validation of essential features
                   - 'regression': Comprehensive testing, integration tests
                   - 'general': Standard functional tests
                   - 'automation': Tests specifically for automation framework
                   - 'development': Tests for development phase validation
                6. Each test case should have 3-8 detailed test steps
                7. Focus on functional testing, edge cases, and error scenarios
                8. Ensure test cases are atomic and independent where possible
    
                Return only valid JSON, no additional text.
                """
    
                try:
                    ai_response = create_chat_completion(
                        "You are an expert QA engineer who creates comprehensive test cases from business requirements.",
                        prompt,
                        max_tokens=4000,
                        temperature=0.3,
                    )
    
                    # Check if response is None or empty
                    if not ai_response:
                        print("[ERROR] Groq API returned empty response")
                        raise Exception("Groq API returned an empty response")
    
                    ai_response = ai_response.strip()
    
                    # Handle potential empty response after stripping
                    if not ai_response:
                        print("[ERROR] Groq API returned only whitespace")
                        raise Exception("Groq API returned only whitespace")
    
                    print(f"[DEBUG] Raw AI response length: {len(ai_response)}")
                    print(f"[DEBUG] AI response starts with: {ai_response[:200]}...")
    
                    # Clean up the response to ensure it's valid JSON
                    if ai_response.startswith('```json'):
                        ai_response = ai_response[7:]
                    if ai_response.endswith('```'):
                        ai_response = ai_response[:-3]
                    ai_response = ai_response.strip()
    
                    # Final check for empty response after cleanup
                    if not ai_response:
                        print("[ERROR] Groq API response became empty after cleanup")
                        raise Exception("Groq API response became empty after cleanup")
    
                    # Try to parse JSON, with better error handling
                    try:
                        generated_data = json.loads(ai_response)
                        print("[SUCCESS] Successfully parsed JSON response from Groq API")
                    except json.JSONDecodeError as json_error:
                        print(f"[ERROR] JSON parsing failed: {str(json_error)}")
                        print(f"[DEBUG] Cleaned AI response: {ai_response[:500]}...")
    
                        # Try to extract JSON from response if it contains extra text
                        json_start = ai_response.find('{')
                        json_end = ai_response.rfind('}') + 1
                        if json_start != -1 and json_end > json_start:
                            try:
                                json_content = ai_response[json_start:json_end]
                                generated_data = json.loads(json_content)
                                print("[INFO] Successfully extracted JSON from response")
                            except json.JSONDecodeError as extract_error:
                                print(f"[ERROR] Failed to extract JSON: {str(extract_error)}")
                                print(f"[DEBUG] Extracted content: {json_content[:200]}...")
                                raise Exception(f"Failed to parse JSON response after extraction: {ai_response[:200]}...")
                        else:
                            print("[ERROR] No JSON structure found in response")
                            raise Exception(f"Invalid JSON response from Groq API - no JSON structure found: {ai_response[:200]}...")
    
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
    
            for tc_data in testcases:
                    # Generate testcase_id
                    testcase_id = generate_testcase_id(project_name, module_name, tc_data['name'], conn)
    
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
    
                    # Create test steps table and insert steps
                    table_name = generate_unique_table_name(project_name, module_name, tc_data['name'])
    
                    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (table_name,))
                    if cursor.fetchone()[0] == 0:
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
                                page NVARCHAR(MAX) NULL
                            )
                        """)
                    ensure_test_steps_columns_unlimited(cursor, table_name)
    
                    # Insert test steps
                    for step in tc_data.get('test_steps', []):
                        cursor.execute(f"""
                            INSERT INTO [{table_name}] (
                                tc_id, step_no, test_step_description, expected_result
                            )
                            VALUES (?, ?, ?, ?)
                        """, (
                            testcase_id,
                            step['step_no'],
                            step['description'],
                            step.get('expected_result', '')
                        ))
    
                    generated_testcases.append({
                        'id': tc_db_id,
                        'testcase_id': testcase_id,
                        'name': tc_data['name'],
                        'description': tc_data['description'],
                        'priority': tc_data['priority'],
                        'steps_count': len(tc_data.get('test_steps', []))
                    })
    
            conn.commit()
            conn.close()
    
            return jsonify({
                    'success': True,
                    'message': f'Successfully generated {len(generated_testcases)} test cases from BRD documents',
                    'generated_testcases': generated_testcases,
                    'brd_files_processed': len(brd_files)
                }), 200
    
        except Exception as e:
            print(f"[ERROR] Generate testcases from BRD failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': str(e)}), 500
    

    return bp
