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


def create_reporting_blueprint(**deps):
    globals().update(deps)
    bp = Blueprint('reporting', __name__)

    def _is_admin(actor=None) -> bool:
        actor = actor or get_current_user()
        return bool(actor and actor.role == "Admin")

    @bp.before_request
    def _enforce_auth():
        if is_preflight_request():
            return None
        if not get_current_user():
            return jsonify({"error": "Authentication required"}), 401

    @bp.route('/api/results', methods=['GET'])
    def get_all_results():
        try:
            actor = get_current_user()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Ensure selenium_results table exists
            create_selenium_results_table()
            
            query = """
                SELECT id, testcase_name, projectname, modulename, testsuitename, testcasename, status,
                       total_steps, passed_steps, failed_steps, skipped_steps, execution_time,
                       start_time, end_time, error_message, step_details, browser_info, created_date,
                       testcase_id, testrun_id, result_id, username, role, executor_type
                FROM selenium_results
            """
            params = []
            if not _is_admin(actor):
                query += " WHERE user_email = ?"
                params.append(actor.email)
            query += " ORDER BY created_date DESC"
            cursor.execute(query, params)
            
            results = []
            for row in cursor.fetchall():
                results.append({
                    'id': row[0],
                    'testcase_name': row[1],
                    'projectname': row[2],  # Add project name
                    'modulename': row[3],   # Add module name
                    'testsuitename': row[4], # Add test suite name
                    'testcasename': row[5],  # Add test case name
                    'execution_id': row[20] if row[20] else f"EXEC_{row[0]}",
                    'status': row[6],
                    'total_steps': row[7],
                    'passed_steps': row[8],
                    'failed_steps': row[9],
                    'skipped_steps': row[10],
                    'execution_time': row[11],
                    'start_time': format_timestamp(row[12]) if row[12] else None,
                    'end_time': format_timestamp(row[13]) if row[13] else None,
                    'error_message': row[14],
                    'step_details': row[15],  # Add step details
                    'browser_info': row[16],
                    'created_date': format_timestamp(row[17]) if row[17] else None,
                    'testcase_id': row[18],   # Add testcase_id
                    'testrun_id': row[19],    # Add testrun_id
                    'result_id': row[20],     # Add result_id
                    'username': row[21] or '',  # Add username
                    'role': row[22] or '',       # Add role
                    'executor_type': row[23] or 'selenium'  # Add executor_type
                })
            
            conn.close()
            return jsonify(results)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    # Results API (Updated to match old working version)
    @bp.route('/api/results/<testcase_name>', methods=['GET'])
    def get_results(testcase_name):
        try:
            print(f"[API] Getting results for testcase: {testcase_name}")
            actor = get_current_user()
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Add cache-busting and force fresh data
            query = """
                SELECT id, testcase_name, projectname, modulename, testsuitename, testcasename, status,
                       total_steps, passed_steps, failed_steps, skipped_steps, execution_time,
                       start_time, end_time, error_message, step_details, browser_info, created_date,
                       testcase_id, testrun_id, result_id, username, role, executor_type
                FROM selenium_results
                WHERE testcase_name = ?
            """
            params = [testcase_name]
            if not _is_admin(actor):
                query += " AND user_email = ?"
                params.append(actor.email)
            query += " ORDER BY created_date DESC"
            cursor.execute(query, params)
            
            results = []
            for row in cursor.fetchall():
                step_details = []
                try:
                    if row[15]:  # step_details index
                        step_details = json.loads(row[15])
                except:
                    step_details = []
                    
                results.append({
                    'id': row[0],  # Database ID
                    'testcase_id': row[18] if row[18] else 'TC001',  # Generated testcase ID
                    'testrun_id': row[19] if row[19] else 'TR001',  # Generated testrun ID
                    'result_id': row[20] if row[20] else 'R001',  # Generated result ID
                    'testcase_name': row[1],
                    'tc_id': row[18] if row[18] else 'TC001',  # For frontend compatibility
                    'test_mode': 'Automated',  # Added for frontend compatibility
                    'status': row[6],
                    'total_steps': row[7],
                    'passed_steps': row[8],
                    'failed_steps': row[9],
                    'skipped_steps': row[10],
                    'execution_time': row[11],
                    'test_data': f"Browser: {row[16]}" if row[16] else "Browser: Chrome",  # Added for frontend compatibility
                    'step_results': step_details,  # Frontend expects step_results, not step_details
                    'error_message': row[14],
                    'execution_date': format_timestamp(row[17]) if row[17] else None,  # Changed from 'created_date' to 'execution_date' for frontend compatibility
                    'username': row[21] or '',  # Add username
                    'role': row[22] or '',         # Add role
                    'executor_type': row[23] or 'selenium'  # Add executor_type
                })
            
            conn.close()
            
            print(f"[API] Returning {len(results)} results for {testcase_name}")
            
            # Create response with cache-busting headers
            response = jsonify(results)
            response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
            response.headers['X-Timestamp'] = str(int(time.time()))
            
            return response
        except Exception as e:
            print(f"[API_ERROR] Error getting results for {testcase_name}: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/execution-details/<execution_id>', methods=['GET'])
    def get_execution_details(execution_id: str):
        """Get detailed execution results by execution_id, result_id, or database ID"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if execution_id is a numeric database ID
            is_numeric_id = execution_id.isdigit()
            
            if is_numeric_id:
                # Query by database ID
                cursor.execute("""
                    SELECT
                        id,
                        testcase_id,
                        testrun_id,
                        result_id,
                        testcase_name,
                        testcase_id as tc_id,
                        testsuitename as test_mode,
                        status,
                        total_steps,
                        passed_steps,
                        failed_steps,
                        execution_time,
                        step_details as test_data,
                        error_message,
                        created_date as execution_date,
                        start_time,
                        end_time,
                        browser_info,
                        page,
                        username,
                        role,
                        executor_type
                    FROM selenium_results
                    WHERE id = ?
                    ORDER BY created_date DESC
                """, (int(execution_id),))
            else:
                # Query by result_id or execution_id
                cursor.execute("""
                    SELECT
                        id,
                        testcase_id,
                        testrun_id,
                        result_id,
                        testcase_name,
                        testcase_id as tc_id,
                        testsuitename as test_mode,
                        status,
                        total_steps,
                        passed_steps,
                        failed_steps,
                        execution_time,
                        step_details as test_data,
                        error_message,
                        created_date as execution_date,
                        start_time,
                        end_time,
                        browser_info,
                        page,
                        username,
                        role
                    FROM selenium_results
                    WHERE result_id = ? OR COALESCE(result_id, CONCAT('EXEC_', CAST(id AS NVARCHAR(10)))) = ?
                    ORDER BY created_date DESC
                """, (execution_id, execution_id))
            
            row = cursor.fetchone()
            if not row:
                conn.close()
                return jsonify({'error': 'Execution not found'}), 404
            
            # Parse step_details JSON if it exists
            step_results = []
            if row[12]:  # test_data/step_details
                try:
                    import json
                    step_data = json.loads(row[12])
                    if isinstance(step_data, list):
                        step_results = step_data
                    elif isinstance(step_data, dict) and 'steps' in step_data:
                        step_results = step_data['steps']
                except:
                    step_results = []
            
            result = {
                'id': row[0],
                'testcase_id': row[1] or '',
                'testrun_id': row[2] or '',
                'result_id': row[3] or '',
                'testcase_name': row[4],
                'tc_id': row[5] or '',
                'test_mode': row[6] or 'Regression',
                'status': row[7],
                'total_steps': row[8] or 0,
                'passed_steps': row[9] or 0,
                'failed_steps': row[10] or 0,
                'execution_time': row[11] or '0s',
                'test_data': row[12] or '',
                'step_results': step_results,
                'step_details': step_results,  # Alias for compatibility
                'error_message': row[13] or '',
                'execution_date': format_timestamp(row[14]) if row[14] else '',
                'start_time': format_timestamp(row[15]) if row[15] else '',
                'end_time': format_timestamp(row[16]) if row[16] else '',
                'browser_info': row[17] or '',
                'page': row[18] or '',
                'username': row[19] or '',
                'role': row[20] or ''
            }
            
            conn.close()
            return jsonify(result)
            
        except Exception as e:
            print(f"[ERROR] Error fetching execution details for {execution_id}: {str(e)}")
            return jsonify({
                'error': str(e)
            }), 500
    
    @bp.route('/api/execution-analysis/<execution_id>', methods=['GET'])
    def get_execution_analysis(execution_id: str):
        """Analyze execution using DB data with Allure fallback."""
        try:
            if not execution_log_analyzer:
                return jsonify({
                    'success': False,
                    'error': 'Execution analysis module is unavailable'
                }), 503
    
            analysis = execution_log_analyzer.analyze_execution_with_raw_logs(execution_id)
            if analysis.get('error'):
                return jsonify({
                    'success': False,
                    **analysis
                }), 404
    
            return jsonify({
                'success': True,
                **analysis
            })
        except Exception as e:
            print(f"[ERROR] Error analyzing execution {execution_id}: {str(e)}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    # Allure Integration API Endpoints
    @bp.route('/api/allure/status', methods=['GET'])
    def allure_status():
        """Check if Allure results are available"""
        try:
            # Get the project root directory (parent of new_backend)
            current_dir = os.getcwd()
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
            else:
                project_root = current_dir
                
            allure_results_path = os.path.join(project_root, 'allure-results-new')
            allure_report_path = os.path.join(project_root, 'allure-report')
            
            if not os.path.exists(allure_results_path):
                return jsonify({
                    'available': False,
                    'report_ready': False,
                    'message': 'No allure-results-new directory found'
                })
            
            # Check if there are any result files
            result_files = [f for f in os.listdir(allure_results_path) if f.endswith('.json')]
            
            # Check if report has been generated
            report_ready = os.path.exists(allure_report_path) and os.path.exists(os.path.join(allure_report_path, 'index.html'))
            
            return jsonify({
                'available': len(result_files) > 0,
                'report_ready': report_ready,
                'result_files': len(result_files),
                'report_url': f"http://{get_allure_report_host()}/allure-report/index.html" if report_ready else None,
                'path': allure_results_path
            })
        
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/allure/force-regenerate', methods=['POST'])
    def force_regenerate_allure():
        """Force regeneration of Allure report (bypasses timestamp check)"""
        try:
            print("[ALLURE] Force regenerating Allure report...")
    
            # Detect OS and use appropriate executable
            import platform
            is_windows = platform.system() == 'Windows'
            print(f"[ALLURE] Detected OS: {platform.system()}, is_windows: {is_windows}")
    
            # Get the project root directory (parent of new_backend)
            current_dir = os.getcwd()
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
            else:
                project_root = current_dir
    
            allure_results_path = os.path.join(project_root, 'allure-results-new')
            allure_report_path = os.path.join(project_root, 'allure-report')
    
            if not os.path.exists(allure_results_path):
                return jsonify({
                    'success': False,
                    'error': 'No test results available. Please run tests first.'
                }), 400
    
            # Check if there are any result files
            result_files = [f for f in os.listdir(allure_results_path) if f.endswith('.json')]
            if not result_files:
                return jsonify({
                    'success': False,
                    'error': 'No test results available. Please run tests first.'
                }), 400
    
            # Clean previous report (force regeneration)
            if os.path.exists(allure_report_path):
                shutil.rmtree(allure_report_path)
    
            # Create report directory
            os.makedirs(allure_report_path, exist_ok=True)
    
            # Try multiple possible Allure CLI locations
            # Prioritize local repo path first and choose executable based on OS
            if is_windows:
                local_allure_path = os.path.join(project_root, 'allure-2.24.0', 'bin', 'allure.bat')
                possible_allure_commands = [
                    local_allure_path,  # Local repo path first (now available)
                    r'C:\allure\allure-2.24.0\bin\allure.bat',
                    r'C:\allure\bin\allure.bat',
                    'allure.bat',
                    'allure'
                ]
            else:
                possible_allure_commands = [
                    local_allure_path,
                    'allure',  # Local repo path first (now available)
                    '/usr/local/bin/allure',
                    '/usr/bin/allure'
                    
                ]
    
            allure_cli_worked = False
    
            for allure_cmd in possible_allure_commands:
                try:
                    print(f"[ALLURE] Trying CLI: {allure_cmd}")
                    # Check if the executable exists and is executable
                    if os.path.exists(allure_cmd):
                        print(f"[ALLURE] Found executable at: {allure_cmd}")
                        # Check if it's executable (for Unix systems)
                        if not is_windows and not os.access(allure_cmd, os.X_OK):
                            print(f"[ALLURE] {allure_cmd} is not executable, trying with executable permissions")
                            try:
                                os.chmod(allure_cmd, 0o755)
                                print(f"[ALLURE] Made {allure_cmd} executable")
                            except Exception as perm_error:
                                print(f"[ALLURE] Could not make {allure_cmd} executable: {str(perm_error)}")
                                continue
                    else:
                        print(f"[ALLURE] Executable not found at: {allure_cmd}")
                        continue
    
                    # Run Allure generate command
                    result = subprocess.run([
                        allure_cmd, 'generate', allure_results_path,
                        '-o', allure_report_path, '--clean'
                    ], check=True, capture_output=True, text=True, timeout=30)
    
                    print(f"[SUCCESS] Auto-generated Allure report with: {allure_cmd}")
                    print(f"[OUTPUT] {result.stdout}")
                    allure_cli_worked = True
                    break
    
                except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as e:
                    print(f"[ALLURE] Auto-generation failed with {allure_cmd}: {str(e)}")
                    continue
    
            if not allure_cli_worked:
                print("[FALLBACK] All Allure CLI attempts failed, using HTML fallback")
                # Fall back to simple HTML report
                html_report = generate_html_report(allure_results_path, result_files)
                report_file = os.path.join(allure_report_path, 'index.html')
                with open(report_file, 'w', encoding='utf-8') as f:
                    f.write(html_report)
                print("[FALLBACK] Generated simple HTML report")
    
            print(f"[SUCCESS] Allure report force-regenerated at: {allure_report_path}")
    
            # Return the HTTP URL to serve the report
            report_url = f"http://{get_allure_report_host()}/allure-report/index.html"
    
            return jsonify({
                'success': True,
                'report_url': report_url,
                'message': 'Allure report force-regenerated successfully',
                'result_files_processed': len(result_files)
            })
            
        except Exception as e:
            print(f"[ERROR] Failed to force-regenerate Allure report: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    def find_allure_binary():
        cmds = ["allure", "/usr/local/bin/allure", "/usr/bin/allure"]
        for cmd in cmds:
            try:
                subprocess.run([cmd, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                return cmd
            except Exception:
                continue
        raise RuntimeError("Allure not installed")
    
    @bp.route('/api/allure/generate', methods=['POST'])
    def allure_generate():
        """Generate Allure report and return the URL"""
        try:
            print("[ALLURE] Generating Allure report...")
    
            # Check if allure-results directory exists
            current_dir = os.getcwd()
            # If running from new_backend directory, go up one level
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
            else:
                project_root = current_dir
            allure_results_path = os.path.join(project_root, 'allure-results-new')
    
            print(f"[DEBUG] Looking for allure results in: {allure_results_path}")
    
            if not os.path.exists(allure_results_path):
                return jsonify({
                    'success': False,
                    'error': f'No test results available in {allure_results_path}. Please run tests first.'
                }), 400
    
            # Check if there are any result files
            result_files = [f for f in os.listdir(allure_results_path) if f.endswith('.json')]
            if not result_files:
                return jsonify({
                    'success': False,
                    'error': 'No test results available. Please run tests first.'
                }), 400
    
            # Generate simple HTML report from JSON results
            allure_report_path = os.path.join(project_root, 'allure-report')
    
            # Clean previous report
            if os.path.exists(allure_report_path):
                shutil.rmtree(allure_report_path)
    
            # Create report directory
            os.makedirs(allure_report_path, exist_ok=True)
    
            # Use the new allure binary finder
            try:
                ALLURE_CMD = find_allure_binary()
                print(f"[INFO] Found Allure CLI: {ALLURE_CMD}")
                
                # Run Allure generate command
                result = subprocess.run([
                    ALLURE_CMD,
                    "generate",
                    allure_results_path,
                    "-o",
                    allure_report_path,
                    "--clean"
                ], check=True, capture_output=True, text=True, timeout=30)
    
                print(f"[SUCCESS] Allure CLI generated report successfully with: {ALLURE_CMD}")
                print(f"[OUTPUT] {result.stdout}")
                allure_cli_worked = True
    
            except RuntimeError as e:
                print(f"[ERROR] {str(e)}")
                allure_cli_worked = False
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                print(f"[ERROR] Failed to generate Allure report: {str(e)}")
                allure_cli_worked = False
    
            if not allure_cli_worked:
                print("[FALLBACK] All Allure CLI attempts failed, using HTML fallback")
                # Fall back to simple HTML report
                html_report = generate_html_report(allure_results_path, result_files)
                report_file = os.path.join(allure_report_path, 'index.html')
                with open(report_file, 'w', encoding='utf-8') as f:
                                    f.write(html_report)
                print("[FALLBACK] Generated simple HTML report")
    
            print(f"[SUCCESS] Allure report generated at: {allure_report_path}")
    
            # Return the HTTP URL to serve the report
            report_url = f"http://{get_allure_report_host()}/allure-report/index.html"
    
            return jsonify({
                'success': True,
                'report_url': report_url,
                'message': 'Allure report generated successfully'
            })
    
        except Exception as e:
            print(f"[ERROR] Allure generation failed: {str(e)}")
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/allure/open', methods=['POST'])
    def allure_open():
        """Generate and open Allure report in browser"""
        try:
            # Generate report first
            generate_response = allure_generate()
    
            if generate_response.status_code != 200:
                return generate_response
    
            # Get the report URL from the response
            response_data = generate_response.get_json()
            report_url = response_data.get('report_url')
    
            # Open in browser
            if report_url:
                import webbrowser
                webbrowser.open(report_url)
    
            return jsonify({
                'success': True,
                'message': 'Allure report opened in browser',
                'report_url': report_url
            })
    
        except Exception as e:
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/monitor/dashboard', methods=['GET'])
    def get_monitor_dashboard():
        """Get monitor dashboard with active streaming sessions"""
        try:
            current_user_email = get_current_user_email()
    
            # Get active streaming sessions for this user
            active_sessions = []
            for session_id, session in remote_viewing_sessions.items():
                if session.user_email == current_user_email and session.status == 'active':
                    active_sessions.append({
                        'session_id': session_id,
                        'testcase_name': session.testcase_name,
                        'novnc_url': session.novnc_url,
                        'execution_id': session.execution_id,
                        'execution_mode': session.execution_mode,
                        'created_at': format_timestamp(session.created_at),
                        'viewer_count': len(session.viewers)
                    })
    
            isolated_sessions = []
            for session_info in vnc_manager.list_active_sessions():
                if session_info.get('user_email') == current_user_email and session_info.get('status') == 'active':
                    isolated_sessions.append({
                        'session_id': session_info['session_id'],
                        'novnc_url': session_info['novnc_url'],
                        'display_id': session_info['display_num'],
                        'vnc_port': session_info['vnc_port'],
                        'novnc_port': session_info['novnc_port'],
                        'execution_id': session_info['execution_id'],
                        'start_time': format_timestamp(session_info['started_at'])
                    })
    
            return jsonify({
                'success': True,
                'active_sessions': active_sessions,
                'isolated_sessions': isolated_sessions,
                'total_active_streams': len(active_sessions) + len(isolated_sessions),
                'message': f'Found {len(active_sessions)} remote sessions and {len(isolated_sessions)} isolated streams'
            })
    
        except Exception as e:
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/api/monitor/recorded-videos', methods=['GET'])
    def get_recorded_videos():
        """Get list of recorded videos from noVNC sessions"""
        try:
            current_user_email = get_current_user_email()
    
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
    
            # For now, return empty list as video recording implementation would need additional setup
            # In a real implementation, this would query a videos table or scan a recordings directory
            recorded_videos = []
    
            return jsonify(recorded_videos)
    
        except Exception as e:
            print(f"[ERROR] Failed to get recorded videos: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @bp.route('/api/monitor/cleanup-sessions', methods=['POST'])
    def cleanup_monitor_sessions():
        """Clean up orphaned or inactive monitor sessions"""
        try:
            current_user_email = get_current_user_email()
    
            cleaned_sessions = []
            cleaned_isolated = []
    
            # Clean up remote viewing sessions
            for session_id in list(remote_viewing_sessions.keys()):
                session = remote_viewing_sessions[session_id]
                if session.user_email == current_user_email:
                    # Check if session is old or inactive
                    time_diff = (datetime.now(pytz.timezone('Asia/Kolkata')) - session.last_activity).total_seconds()
                    if time_diff > 3600:  # 1 hour timeout
                        try:
                            cleanup_isolated_session(session_id)
                            cleaned_sessions.append(session_id)
                            del remote_viewing_sessions[session_id]
                        except Exception as e:
                            print(f"[CLEANUP] Error cleaning session {session_id}: {str(e)}")
    
            # Clean up idle VNC sessions (>1 hour inactive)
            for session_info in vnc_manager.list_active_sessions():
                if session_info.get('user_email') == current_user_email:
                    time_diff = (datetime.now(pytz.timezone('Asia/Kolkata')) - session_info['started_at']).total_seconds()
                    if time_diff > 3600:  # 1 hour timeout
                        try:
                            cleanup_isolated_session(session_info['session_id'])
                            cleaned_isolated.append(session_info['session_id'])
                        except Exception as e:
                            print(f"[CLEANUP] Error cleaning isolated session {session_info['session_id']}: {str(e)}")
    
            return jsonify({
                'success': True,
                'cleaned_sessions': len(cleaned_sessions),
                'cleaned_isolated': len(cleaned_isolated),
                'message': f'Cleaned up {len(cleaned_sessions)} remote sessions and {len(cleaned_isolated)} isolated sessions'
            })
    
        except Exception as e:
            print(f"[ERROR] Failed to cleanup sessions: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    # Static file serving for Allure reports
    @bp.route('/allure-report/<path:filename>')
    def serve_allure_report(filename):
        """Serve Allure report files"""
        try:
            # Get the project root directory (parent of new_backend)
            current_dir = os.getcwd()
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
            else:
                project_root = current_dir
                
            allure_report_path = os.path.join(project_root, 'allure-report')

            # Path traversal protection
            resolved = os.path.realpath(os.path.join(allure_report_path, filename))
            if not resolved.startswith(os.path.realpath(allure_report_path) + os.sep) and resolved != os.path.realpath(allure_report_path):
                return jsonify({'error': 'Invalid path'}), 400

            response = send_from_directory(allure_report_path, filename)
            
            # Add proper headers for different file types
            if filename.endswith('.html'):
                response.headers['Content-Type'] = 'text/html; charset=utf-8'
                response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                response.headers['Pragma'] = 'no-cache'
                response.headers['Expires'] = '0'
            elif filename.endswith('.js'):
                response.headers['Content-Type'] = 'application/javascript'
            elif filename.endswith('.css'):
                response.headers['Content-Type'] = 'text/css'
            elif filename.endswith('.json'):
                response.headers['Content-Type'] = 'application/json'
                response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                response.headers['Pragma'] = 'no-cache'
                response.headers['Expires'] = '0'
            elif filename.endswith('.csv'):
                response.headers['Content-Type'] = 'text/csv'
                response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                response.headers['Pragma'] = 'no-cache'
                response.headers['Expires'] = '0'
            
            return response
        except Exception as e:
            return jsonify({'error': f'File not found: {str(e)}'}), 404
    
    # Remote Viewing API Endpoints

    @bp.route('/allure-results/<path:filename>')
    def serve_allure_results(filename):
        """Serve Allure result files and attachments (screenshots)"""
        try:
            # Get the working directory - should be the project root
            current_dir = os.getcwd()
            # If running from new_backend directory, go up one level
            if current_dir.endswith('new_backend'):
                project_root = os.path.dirname(current_dir)
            else:
                project_root = current_dir
            allure_results_path = os.path.join(project_root, 'allure-results-new')

            # Path traversal protection
            resolved = os.path.realpath(os.path.join(allure_results_path, filename))
            if not resolved.startswith(os.path.realpath(allure_results_path) + os.sep) and resolved != os.path.realpath(allure_results_path):
                return jsonify({'error': 'Invalid path'}), 400
    
            print(f"[DEBUG] Current directory: {current_dir}")
            print(f"[DEBUG] Allure results path: {allure_results_path}")
            print(f"[DEBUG] Requested filename: {filename}")
            print(f"[DEBUG] File exists: {os.path.exists(os.path.join(allure_results_path, filename))}")
    
            # Check if directory exists
            if not os.path.exists(allure_results_path):
                print(f"[ERROR] Allure results directory not found: {allure_results_path}")
                return jsonify({'error': f'Allure results directory not found: {allure_results_path}'}), 404
    
            # Check if file exists
            full_file_path = os.path.join(allure_results_path, filename)
            if not os.path.exists(full_file_path):
                print(f"[ERROR] File not found: {full_file_path}")
                return jsonify({'error': f'File not found: {full_file_path}'}), 404
    
            response = send_from_directory(allure_results_path, filename)
    
            # Add proper headers for different file types
            if filename.endswith('.png'):
                response.headers['Content-Type'] = 'image/png'
            elif filename.endswith('.jpg') or filename.endswith('.jpeg'):
                response.headers['Content-Type'] = 'image/jpeg'
            elif filename.endswith('.json'):
                response.headers['Content-Type'] = 'application/json'
    
            return response
        except Exception as e:
            print(f"[ERROR] Exception in serve_allure_results: {str(e)}")

    return bp
