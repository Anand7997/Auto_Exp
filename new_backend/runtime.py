from flask import Flask, request, jsonify, send_from_directory, Response
from flask_socketio import emit, join_room, leave_room
import pyodbc
import json
import time
import io
import zipfile
from datetime import datetime, timezone
import traceback
import re
import subprocess
import os
import shutil
import uuid
import threading
import requests
import pytz
from urllib.parse import unquote, urlparse
from werkzeug.security import generate_password_hash, check_password_hash
from server_execution_manager import ServerExecutionManager
from system_monitor import setup_system_monitor_routes
from vnc_session_manager import vnc_manager
from vnc_lifecycle_manager import vnc_lifecycle_manager
from ai.service import AIServiceError, create_chat_completion, get_brd_runtime_config
from auth import repository as auth_repository
from auth import service as auth_service
from common.auth_context import get_current_user, get_current_user_email
from common.db import check_db_connection, get_db_connection as shared_get_db_connection
from common.types import ExecutionRequest
from config import get_settings
from execution.orchestrator import ExecutionOrchestrator
from extensions import socketio
try:
    from execution_log_analysis import analyzer as execution_log_analyzer
except Exception as execution_analyzer_import_error:
    execution_log_analyzer = None
    print(f"[WARNING] Failed to import execution log analyzer: {execution_analyzer_import_error}")

settings = get_settings()
execution_orchestrator = ExecutionOrchestrator()

# Global variables for remote viewing sessions
remote_viewing_sessions = {}
active_test_sessions = {}
# Global variables for server execution tracking
execution_results = {}

# Remote Viewing Session Management
class RemoteViewingSession:
    def __init__(self, session_id, user_email, testcase_name=None):
        self.session_id = session_id
        self.user_email = user_email
        self.testcase_name = testcase_name
        self.created_at = datetime.now(pytz.timezone('Asia/Kolkata'))
        self.last_activity = datetime.now(pytz.timezone('Asia/Kolkata'))
        self.status = 'active'  # active, paused, stopped
        self.viewers = set()  # Set of connected viewer IDs
        self.executor = None  # Selenium/Playwright executor instance
        self.stream_url = None
        self.novnc_url = None  # noVNC streaming URL for server execution
        self.current_step = 0
        self.total_steps = 0
        self.execution_id = None  # For server execution tracking
        self.execution_mode = 'local'  # 'local' or 'server'
        self.test_cases = []  # For server execution
        self.selected_suites = []  # For server execution

    def add_viewer(self, viewer_id):
        self.viewers.add(viewer_id)
        self.last_activity = datetime.now(pytz.timezone('Asia/Kolkata'))

    def remove_viewer(self, viewer_id):
        self.viewers.discard(viewer_id)
        self.last_activity = datetime.now(pytz.timezone('Asia/Kolkata'))

    def update_activity(self):
        self.last_activity = datetime.now(pytz.timezone('Asia/Kolkata'))

    def to_dict(self):
        return {
            'session_id': self.session_id,
            'user_email': self.user_email,
            'testcase_name': self.testcase_name,
            'created_at': format_timestamp(self.created_at),
            'last_activity': format_timestamp(self.last_activity),
            'status': self.status,
            'viewer_count': len(self.viewers),
            'stream_url': self.stream_url,
            'novnc_url': self.novnc_url,
            'current_step': self.current_step,
            'total_steps': self.total_steps,
            'execution_id': self.execution_id,
            'execution_mode': self.execution_mode,
            'streaming_active': self.novnc_url is not None
        }

DB_CONFIG = {
            "server": settings.database.host,
            "port": str(settings.database.port),
            "database": settings.database.name,
            "driver": settings.database.driver,
            "uid": settings.database.user,
            "pwd": settings.database.password,
        }

def get_db_connection():
    """Create a NEW database connection (thread-safe)."""
    try:
        return shared_get_db_connection()
    except pyodbc.Error as e:
        print(f"[DB_ERROR] Failed to connect to database: {e}")
        raise


def table_exists(cursor, table_name: str, schema_name: str = 'dbo') -> bool:
    """Check if a table exists in SQL Server."""
    cursor.execute("""
        SELECT 1
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
    """, (schema_name, table_name))
    return cursor.fetchone() is not None



def get_allure_report_host():
    """Get the configured host for Allure report URLs."""
    parsed = urlparse(settings.allure_public_url)
    return parsed.netloc or settings.allure_public_url.replace("http://", "").replace("https://", "")



def format_timestamp(dt):
    """Format datetime to ISO format with proper timezone handling"""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        # If datetime is naive (no timezone), assume it's UTC for server execution
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        # Return ISO format with timezone information preserved
        return dt.isoformat()
    return dt


def sanitize_table_name(name: str) -> str:
    """Sanitize the testcase name to create a safe SQL Server table name"""
    sanitized = re.sub(r'[ \-]+', '_', name)
    sanitized = re.sub(r'[^\w]', '', sanitized)
    return sanitized

def generate_unique_table_name(project_name: str, module_name: str, testcase_name: str) -> str:
    """Generate a unique table name that includes project and module to avoid conflicts"""
    # Sanitize each component
    proj_part = sanitize_table_name(project_name)
    mod_part = sanitize_table_name(module_name)
    tc_part = sanitize_table_name(testcase_name)

    # Create unique table name: project_module_testcase
    table_name = f"{proj_part}_{mod_part}_{tc_part}"

    # Ensure it's not too long (SQL Server limit is 128 chars)
    if len(table_name) > 128:
        # Truncate intelligently, keeping the testcase name as much as possible
        max_proj_mod_len = 60  # Leave room for testcase and separators
        available_for_tc = 128 - len(f"{proj_part[:30]}_{mod_part[:30]}_") - 1
        tc_part = tc_part[:available_for_tc] if available_for_tc > 0 else tc_part[:50]
        table_name = f"{proj_part[:30]}_{mod_part[:30]}_{tc_part}"

    return table_name

def sanitize_id_component(name: str) -> str:
    """Sanitize name components for ID generation"""
    sanitized = re.sub(r'[^a-zA-Z0-9]', '', name)
    return sanitized  # Don't truncate - keep full names for clarity

def generate_testcase_id(project_name: str, module_name: str, testcase_name: str, conn) -> str:
    """Generate testcase_ID in format: projectname_modulename_testcasename_TC001"""
    cursor = conn.cursor()
    
    # Sanitize components (remove special characters, keep original case)
    proj_part = sanitize_id_component(project_name)
    mod_part = sanitize_id_component(module_name)
    tc_part = sanitize_id_component(testcase_name)
    
    # Debug: Print the sanitized parts
    print(f"[DEBUG] Generating ID for: {project_name} -> {proj_part}, {module_name} -> {mod_part}, {testcase_name} -> {tc_part}")
    
    # Get the next sequence number for this PROJECT-MODULE combination (regardless of test case name)
    # Use exact prefix matching to avoid false matches like IRCTC_Trains matching IRCTC_Train
    exact_prefix = f"{proj_part}_{mod_part}_"
    print(f"[DEBUG] Looking for existing IDs with exact prefix: {exact_prefix}")
    
    cursor.execute("""
        SELECT testcase_id FROM [dbo].[TestCases]
        WHERE testcase_id LIKE ?
        ORDER BY testcase_id
    """, (f"{exact_prefix}%_TC%",))
    
    all_matching_ids = cursor.fetchall()
    
    # Filter to ensure exact project-module match (avoid IRCTC_Trains matching IRCTC_Train)
    existing_ids = []
    import re
    for row in all_matching_ids:
        tc_id = row[0]
        # Check if it starts with exact prefix and has the correct format
        if tc_id.startswith(exact_prefix):
            # Extract the part after the prefix and before _TC
            remaining = tc_id[len(exact_prefix):]
            if re.match(r'^.+_TC\d+$', remaining):
                existing_ids.append(row)
    
    print(f"[DEBUG] Found {len(all_matching_ids)} potential matches, {len(existing_ids)} exact matches")
    
    if existing_ids:
        # Extract all TC numbers from existing test cases in this project-module
        existing_numbers = []
        import re
        for row in existing_ids:
            tc_id = row[0]
            # Extract the TC number from the end using regex
            match = re.search(r'_TC(\d+)$', tc_id)
            if match:
                tc_num = int(match.group(1))
                existing_numbers.append(tc_num)
        
        if existing_numbers:
            # Sort the existing numbers to find the first gap
            existing_numbers.sort()
            next_num = 1
            
            # Find the first available number (fill gaps)
            for num in existing_numbers:
                if num == next_num:
                    next_num += 1
                else:
                    # Found a gap, use this number
                    break
            
            print(f"[DEBUG] Found {len(existing_ids)} existing test cases in {proj_part}_{mod_part}")
            print(f"[DEBUG] Existing TC numbers: {existing_numbers}")
            print(f"[DEBUG] Next available TC number: TC{next_num:03d}")
        else:
            next_num = 1
        
        print(f"[DEBUG] Generating TC{next_num:03d}")
    else:
        # No existing test cases in this project-module, start with TC001
        next_num = 1
        print(f"[DEBUG] No existing test cases found in {proj_part}_{mod_part}, generating TC{next_num:03d}")
    
    # Generate the ID in format: projectname_modulename_testcasename_TC001
    testcase_id = f"{proj_part}_{mod_part}_{tc_part}_TC{next_num:03d}"
    print(f"[DEBUG] Generated testcase_id: {testcase_id}")
    return testcase_id

def generate_testrun_id(suite_type: str, testcase_name: str, conn=None) -> str:
    """Generate TestRun_id in format: testsuitename_testcasename_TR001"""
    # Create a fresh connection to avoid "connection busy" errors
    fresh_conn = get_db_connection()
    cursor = fresh_conn.cursor()
    
    # Sanitize components
    suite_part = sanitize_id_component(suite_type)
    tc_part = sanitize_id_component(testcase_name)
    
    # Get the next sequence number for this combination
    cursor.execute("""
        SELECT COUNT(*) FROM selenium_results 
        WHERE testrun_id LIKE ?
    """, (f"{suite_part}_{tc_part}_TR%",))
    
    count = cursor.fetchone()[0] + 1
    cursor.close()
    fresh_conn.close()
    
    # Generate the ID
    testrun_id = f"{suite_part}_{tc_part}_TR{count:03d}"
    return testrun_id


def generate_result_id(testcase_id: str, testrun_id: str) -> str:
    """Generate Result_id by combining testcase_id and testrun_id"""
    # Extract TC and TR numbers
    tc_num = testcase_id.split('_TC')[-1] if '_TC' in testcase_id else '001'
    tr_num = testrun_id.split('_TR')[-1] if '_TR' in testrun_id else '001'
    
    result_id = f"TC{tc_num}_TR{tr_num}"
    return result_id



def migrate_test_steps(source_testcase_name: str, target_testcase_name: str, conn) -> bool:
    """Migrate test steps from source test case to target test case"""
    try:
        cursor = conn.cursor()
        
        # Get project and module info for both source and target test cases
        cursor.execute("""
            SELECT tc.name, COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                   COALESCE(m.module_name, 'Unknown') as module_name
            FROM TestCases tc
            LEFT JOIN Modules m ON tc.module_id = m.id
            LEFT JOIN Projects p1 ON tc.project_id = p1.id
            LEFT JOIN Projects p2 ON m.project_id = p2.id
            WHERE tc.name IN (?, ?)
        """, (source_testcase_name, target_testcase_name))

        testcase_metadata = cursor.fetchall()
        metadata_dict = {row[0]: (row[1], row[2]) for row in testcase_metadata}

        # Generate table names using project/module info
        if source_testcase_name in metadata_dict:
            source_proj, source_mod = metadata_dict[source_testcase_name]
            source_table = generate_unique_table_name(source_proj, source_mod, source_testcase_name)
        else:
            source_table = sanitize_table_name(source_testcase_name)

        if target_testcase_name in metadata_dict:
            target_proj, target_mod = metadata_dict[target_testcase_name]
            target_table = generate_unique_table_name(target_proj, target_mod, target_testcase_name)
        else:
            target_table = sanitize_table_name(target_testcase_name)
        
        print(f"[MIGRATE] Copying test steps from {source_table} to {target_table}")
        
        # Check if source table exists
        cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (source_table,))
        if cursor.fetchone()[0] == 0:
            print(f"[ERROR] Source table '{source_table}' does not exist")
            return False
        
        # Create target table if it doesn't exist
        cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name=? AND xtype='U'", (target_table,))
        if cursor.fetchone()[0] == 0:
            cursor.execute(f"""
                CREATE TABLE [{target_table}] (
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
        ensure_test_steps_columns_unlimited(cursor, target_table)
        
        # Get the proper testcase_id for the target test case
        cursor.execute("SELECT testcase_id FROM TestCases WHERE name = ?", (target_testcase_name,))
        testcase_result = cursor.fetchone()
        target_testcase_id = testcase_result[0] if testcase_result else target_testcase_name
        print(f"[MIGRATE] Using target testcase_id: {target_testcase_id}")
        
        # Clear existing data in target table
        cursor.execute(f"DELETE FROM [{target_table}]")
        
        # Copy all test steps from source to target with proper testcase_id
        cursor.execute(f"""
            INSERT INTO [{target_table}] (tc_id, step_no, test_step_description, element_name, action_type, xpath, [values])
            SELECT ?, step_no, test_step_description, element_name, action_type, xpath, [values]
            FROM [{source_table}]
            ORDER BY step_no
        """, (target_testcase_id,))
        
        # Get count of copied steps
        cursor.execute(f"SELECT COUNT(*) FROM [{target_table}]")
        copied_count = cursor.fetchone()[0]
        
        print(f"[SUCCESS] Copied {copied_count} test steps from {source_testcase_name} to {target_testcase_name}")
        return True
        
    except Exception as e:
        print(f"[ERROR] Failed to migrate test steps: {str(e)}")
        return False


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

def renumber_testcases_after_deletion(cursor, project_name: str, module_name: str, deleted_testcase_id_string: str) -> dict:
    """Renumber test cases in a project-module after deletion to fill gaps"""
    try:
        # Sanitize components for matching
        proj_part = sanitize_id_component(project_name)
        mod_part = sanitize_id_component(module_name)
        exact_prefix = f"{proj_part}_{mod_part}_"
        
        print(f"[RENUMBER] Starting renumbering for project-module: {exact_prefix}")
        
        # Get all test cases in this project-module, ordered by TC number
        cursor.execute("""
            SELECT id, name, testcase_id 
            FROM TestCases 
            WHERE testcase_id LIKE ?
            ORDER BY testcase_id
        """, (f"{exact_prefix}%_TC%",))
        
        all_testcases = cursor.fetchall()
        
        # Filter to ensure exact project-module match and extract TC numbers
        valid_testcases = []
        for row in all_testcases:
            tc_id = row[2]  # testcase_id
            if tc_id and tc_id.startswith(exact_prefix):
                # Extract the part after the prefix and before _TC
                remaining = tc_id[len(exact_prefix):]
                match = re.match(r'^(.+)_TC(\d+)$', remaining)
                if match:
                    tc_name_part = match.group(1)
                    tc_num = int(match.group(2))
                    valid_testcases.append({
                        'id': row[0],
                        'name': row[1],
                        'old_testcase_id': tc_id,
                        'tc_name_part': tc_name_part,
                        'old_tc_num': tc_num
                    })
        
        # Sort by TC number
        valid_testcases.sort(key=lambda x: x['old_tc_num'])
        
        renumber_info = {
            'total_renumbered': 0,
            'renumbering_details': []
        }
        
        # Renumber sequentially starting from TC001
        for i, testcase in enumerate(valid_testcases):
            new_tc_num = i + 1
            old_tc_num = testcase['old_tc_num']
            
            if new_tc_num != old_tc_num:
                # Generate new testcase_id
                new_testcase_id = f"{exact_prefix}{testcase['tc_name_part']}_TC{new_tc_num:03d}"
                old_testcase_id = testcase['old_testcase_id']
                
                print(f"[RENUMBER] {old_testcase_id} -> {new_testcase_id}")
                
                # Update TestCases table
                cursor.execute("""
                    UPDATE TestCases 
                    SET testcase_id = ? 
                    WHERE id = ?
                """, (new_testcase_id, testcase['id']))
                
                # Update test steps table (tc_id column)
                # Get project and module info for generating unique table name
                cursor.execute("""
                    SELECT COALESCE(p1.name, p2.name, 'Unknown') as project_name,
                           COALESCE(m.module_name, 'Unknown') as module_name
                    FROM TestCases tc
                    LEFT JOIN Modules m ON tc.module_id = m.id
                    LEFT JOIN Projects p1 ON tc.project_id = p1.id
                    LEFT JOIN Projects p2 ON m.project_id = p2.id
                    WHERE tc.id = ?
                """, (testcase['id'],))

                metadata = cursor.fetchone()
                if metadata:
                    project_name = metadata[0]
                    module_name = metadata[1]
                    old_table_name = generate_unique_table_name(project_name, module_name, testcase['name'])
                else:
                    # Fallback to old naming
                    old_table_name = sanitize_table_name(testcase['name'])

                try:
                    cursor.execute(f"""
                        UPDATE [{old_table_name}]
                        SET tc_id = ?
                        WHERE tc_id = ?
                    """, (new_testcase_id, old_testcase_id))
                    print(f"[RENUMBER] Updated test steps table: {old_table_name}")
                except Exception as e:
                    print(f"[WARNING] Could not update test steps table {old_table_name}: {str(e)}")
                
                # Update selenium_results table
                cursor.execute("""
                    UPDATE selenium_results 
                    SET testcase_id = ? 
                    WHERE testcase_id = ?
                """, (new_testcase_id, old_testcase_id))
                
                renumber_info['total_renumbered'] += 1
                renumber_info['renumbering_details'].append({
                    'testcase_name': testcase['name'],
                    'old_id': old_testcase_id,
                    'new_id': new_testcase_id,
                    'old_number': old_tc_num,
                    'new_number': new_tc_num
                })
        
        print(f"[RENUMBER] Completed renumbering. Total renumbered: {renumber_info['total_renumbered']}")
        return renumber_info
        
    except Exception as e:
        print(f"[ERROR] Error during renumbering: {str(e)}")
        return {'total_renumbered': 0, 'renumbering_details': [], 'error': str(e)}

def cascade_delete_testcase(cursor, testcase_id: int, testcase_name: str, testcase_id_string: str = None) -> dict:
    """Helper function to cascade delete a test case and all its related data (preserving reports)"""
    deletion_info = {
        'testcase_name': testcase_name,
        'test_steps_table_deleted': False,
        'execution_results_preserved': 0
    }
    
    try:
        # Delete test steps table for this test case
        table_name = sanitize_table_name(testcase_name)
        cursor.execute(f"DROP TABLE IF EXISTS [{table_name}]")
        deletion_info['test_steps_table_deleted'] = True
        print(f"[CASCADE DELETE] Dropped test steps table: {table_name}")
    except Exception as e:
        print(f"[WARNING] Could not drop table {table_name}: {str(e)}")
    
    # Count execution results but DON'T delete them (preserve reports)
    cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_name = ?", (testcase_name,))
    results_count = cursor.fetchone()[0]
    deletion_info['execution_results_preserved'] += results_count
    
    # Also count by testcase_id if it exists
    if testcase_id_string:
        cursor.execute("SELECT COUNT(*) FROM selenium_results WHERE testcase_id = ?", (testcase_id_string,))
        additional_count = cursor.fetchone()[0]
        deletion_info['execution_results_preserved'] += additional_count
    
    print(f"[CASCADE DELETE] Preserving {deletion_info['execution_results_preserved']} execution results/reports for {testcase_name}")
    
    # Delete from TestCases table
    cursor.execute("DELETE FROM TestCases WHERE id = ?", (testcase_id,))
    
    return deletion_info

def create_selenium_results_table():
    """Create selenium_results table if it doesn't exist"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='selenium_results' AND xtype='U')
            CREATE TABLE selenium_results (
                id INT IDENTITY(1,1) PRIMARY KEY,
                testcase_name NVARCHAR(255) NOT NULL,
                projectname NVARCHAR(255),
                modulename NVARCHAR(255),
                testsuitename NVARCHAR(255),
                testcasename NVARCHAR(255),
                status NVARCHAR(20) NOT NULL,
                total_steps INT DEFAULT 0,
                passed_steps INT DEFAULT 0,
                failed_steps INT DEFAULT 0,
                skipped_steps INT DEFAULT 0,
                execution_time NVARCHAR(50),
                start_time DATETIME,
                end_time DATETIME,
                error_message NVARCHAR(MAX),
                step_details NVARCHAR(MAX),
                browser_info NVARCHAR(500),
                created_date DATETIME DEFAULT GETUTCDATE(),
                testcase_id NVARCHAR(MAX),
                testrun_id NVARCHAR(255),
                result_id NVARCHAR(255),
                user_email NVARCHAR(255),
                execution_lab_run_id NVARCHAR(255),
                execution_lab_status NVARCHAR(50),
                agent_pool NVARCHAR(100),
                environment_profile NVARCHAR(100),
                priority NVARCHAR(50),
                scheduled_at NVARCHAR(100),
                attempt_number INT DEFAULT 0,
                max_attempts INT DEFAULT 1,
                retry_of NVARCHAR(255),
                retry_backoff_seconds INT DEFAULT 0,
                artifact_retention_days INT NULL,
                artifact_expires_at NVARCHAR(100),
                auto_cleanup_artifacts BIT NULL,
                allure_report_url NVARCHAR(500),
                external_execution_id NVARCHAR(255)
            )
        """)

        # Add new columns if they don't exist (for existing tables)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'projectname')
            ALTER TABLE selenium_results ADD projectname NVARCHAR(255)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'modulename')
            ALTER TABLE selenium_results ADD modulename NVARCHAR(255)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'testsuitename')
            ALTER TABLE selenium_results ADD testsuitename NVARCHAR(255)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'testcasename')
            ALTER TABLE selenium_results ADD testcasename NVARCHAR(255)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'testcase_id')
            ALTER TABLE selenium_results ADD testcase_id NVARCHAR(MAX)
        """)
        cursor.execute("""
            IF EXISTS (
                SELECT 1
                FROM sys.columns
                WHERE object_id = OBJECT_ID('selenium_results')
                  AND name = 'testcase_id'
                  AND max_length <> -1
            )
            ALTER TABLE selenium_results ALTER COLUMN testcase_id NVARCHAR(MAX)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'testrun_id')
            ALTER TABLE selenium_results ADD testrun_id NVARCHAR(255)
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'result_id')
            ALTER TABLE selenium_results ADD result_id NVARCHAR(255)
        """)

        # Add page column if it doesn't exist
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'page')
            ALTER TABLE selenium_results ADD page NVARCHAR(255)
        """)

        # Add username column if it doesn't exist
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'username')
            ALTER TABLE selenium_results ADD username NVARCHAR(255)
        """)

        # Add role column if it doesn't exist
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'role')
            ALTER TABLE selenium_results ADD role NVARCHAR(50)
        """)

        # Add executor_type column if it doesn't exist
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'executor_type')
            ALTER TABLE selenium_results ADD executor_type NVARCHAR(50)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'user_email')
            ALTER TABLE selenium_results ADD user_email NVARCHAR(255)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'execution_lab_run_id')
            ALTER TABLE selenium_results ADD execution_lab_run_id NVARCHAR(255)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'execution_lab_status')
            ALTER TABLE selenium_results ADD execution_lab_status NVARCHAR(50)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'agent_pool')
            ALTER TABLE selenium_results ADD agent_pool NVARCHAR(100)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'environment_profile')
            ALTER TABLE selenium_results ADD environment_profile NVARCHAR(100)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'priority')
            ALTER TABLE selenium_results ADD priority NVARCHAR(50)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'scheduled_at')
            ALTER TABLE selenium_results ADD scheduled_at NVARCHAR(100)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'attempt_number')
            ALTER TABLE selenium_results ADD attempt_number INT DEFAULT 0
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'max_attempts')
            ALTER TABLE selenium_results ADD max_attempts INT DEFAULT 1
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'retry_of')
            ALTER TABLE selenium_results ADD retry_of NVARCHAR(255)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'retry_backoff_seconds')
            ALTER TABLE selenium_results ADD retry_backoff_seconds INT DEFAULT 0
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'artifact_retention_days')
            ALTER TABLE selenium_results ADD artifact_retention_days INT NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'artifact_expires_at')
            ALTER TABLE selenium_results ADD artifact_expires_at NVARCHAR(100)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'auto_cleanup_artifacts')
            ALTER TABLE selenium_results ADD auto_cleanup_artifacts BIT NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'allure_report_url')
            ALTER TABLE selenium_results ADD allure_report_url NVARCHAR(500)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'selenium_results' AND COLUMN_NAME = 'external_execution_id')
            ALTER TABLE selenium_results ADD external_execution_id NVARCHAR(255)
        """)

        conn.commit()
        conn.close()
        print("[SUCCESS] selenium_results table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating selenium_results table: {str(e)}")


def create_queued_testcases_table(conn=None):
    """Create/upgrade execution lab queue persistence table."""
    owns_conn = conn is None
    try:
        if owns_conn:
            conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='Queued testcases' AND xtype='U')
            CREATE TABLE [dbo].[Queued testcases] (
                id INT IDENTITY(1,1) PRIMARY KEY,
                queue_item_key NVARCHAR(255) NOT NULL,
                run_id NVARCHAR(100) NOT NULL,
                testcase_name NVARCHAR(255) NOT NULL,
                testcase_id NVARCHAR(MAX) NULL,
                suite_name NVARCHAR(255) NULL,
                project_name NVARCHAR(255) NULL,
                module_name NVARCHAR(255) NULL,
                executor_type NVARCHAR(50) NULL,
                agent_pool NVARCHAR(100) NULL,
                assigned_agent NVARCHAR(255) NULL,
                environment_profile NVARCHAR(100) NULL,
                scheduled_for DATETIME NULL,
                queued_at DATETIME NULL,
                started_at DATETIME NULL,
                completed_at DATETIME NULL,
                queue_status NVARCHAR(50) NOT NULL,
                priority NVARCHAR(50) NULL,
                attempt_number INT DEFAULT 0,
                max_attempts INT DEFAULT 1,
                external_execution_id NVARCHAR(255) NULL,
                submitted_by NVARCHAR(255) NULL,
                testrun_id NVARCHAR(255) NULL,
                result_id NVARCHAR(255) NULL,
                artifact_retention_days INT NULL,
                last_error NVARCHAR(MAX) NULL,
                payload_json NVARCHAR(MAX) NULL,
                created_at DATETIME DEFAULT GETUTCDATE(),
                updated_at DATETIME DEFAULT GETUTCDATE()
            )
        """)

        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'UX_QueuedTestcases_QueueItemKey'
                  AND object_id = OBJECT_ID('[dbo].[Queued testcases]')
            )
            CREATE UNIQUE INDEX UX_QueuedTestcases_QueueItemKey
            ON [dbo].[Queued testcases]([queue_item_key])
        """)

        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'IX_QueuedTestcases_RunId'
                  AND object_id = OBJECT_ID('[dbo].[Queued testcases]')
            )
            CREATE INDEX IX_QueuedTestcases_RunId
            ON [dbo].[Queued testcases]([run_id])
        """)

        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1
                FROM sys.indexes
                WHERE name = 'IX_QueuedTestcases_Status'
                  AND object_id = OBJECT_ID('[dbo].[Queued testcases]')
            )
            CREATE INDEX IX_QueuedTestcases_Status
            ON [dbo].[Queued testcases]([queue_status], [scheduled_for], [queued_at])
        """)

        if owns_conn:
            conn.commit()
        print("[SUCCESS] Queued testcases table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating Queued testcases table: {str(e)}")
    finally:
        if owns_conn and conn is not None:
            conn.close()

def create_testcases_table_if_missing(conn=None):
    """Create/upgrade TestCases table for environments where it is not pre-provisioned."""
    owns_conn = conn is None
    try:
        if owns_conn:
            conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='TestCases' AND xtype='U')
            CREATE TABLE [dbo].[TestCases] (
                id INT IDENTITY(1,1) PRIMARY KEY,
                name NVARCHAR(MAX) NOT NULL,
                description NVARCHAR(MAX) NULL,
                status NVARCHAR(50) DEFAULT 'Active',
                project_id INT NULL,
                module_id INT NULL,
                suite_type NVARCHAR(100) NULL,
                testcase_id NVARCHAR(MAX) NULL,
                mapped_excel_file_name NVARCHAR(255) NULL,
                mapped_excel_sheet_name NVARCHAR(255) NULL,
                owner_email NVARCHAR(255) NULL,
                created_date DATETIME DEFAULT GETUTCDATE(),
                updated_date DATETIME DEFAULT GETUTCDATE()
            )
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'suite_type')
            ALTER TABLE [dbo].[TestCases] ADD suite_type NVARCHAR(100) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'module_id')
            ALTER TABLE [dbo].[TestCases] ADD module_id INT NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'project_id')
            ALTER TABLE [dbo].[TestCases] ADD project_id INT NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'testcase_id')
            ALTER TABLE [dbo].[TestCases] ADD testcase_id NVARCHAR(MAX) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'description')
            ALTER TABLE [dbo].[TestCases] ADD description NVARCHAR(MAX) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'mapped_excel_file_name')
            ALTER TABLE [dbo].[TestCases] ADD mapped_excel_file_name NVARCHAR(255) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'mapped_excel_sheet_name')
            ALTER TABLE [dbo].[TestCases] ADD mapped_excel_sheet_name NVARCHAR(255) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'owner_email')
            ALTER TABLE [dbo].[TestCases] ADD owner_email NVARCHAR(255) NULL
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'created_date')
            ALTER TABLE [dbo].[TestCases] ADD created_date DATETIME DEFAULT GETUTCDATE()
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCases' AND COLUMN_NAME = 'updated_date')
            ALTER TABLE [dbo].[TestCases] ADD updated_date DATETIME DEFAULT GETUTCDATE()
        """)

        cursor.execute("""
            IF EXISTS (
                SELECT 1
                FROM sys.columns
                WHERE object_id = OBJECT_ID('[dbo].[TestCases]')
                  AND name = 'name'
                  AND max_length <> -1
            )
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM sys.indexes
                    WHERE name = 'IX_TestCases_Name' AND object_id = OBJECT_ID('[dbo].[TestCases]')
                )
                CREATE INDEX IX_TestCases_Name ON [dbo].[TestCases]([name])
            END
        """)

        cursor.execute("""
            IF EXISTS (
                SELECT 1
                FROM sys.columns
                WHERE object_id = OBJECT_ID('[dbo].[TestCases]')
                  AND name = 'name'
                  AND max_length <> -1
            )
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM sys.indexes
                    WHERE name = 'IX_TestCases_Name' AND object_id = OBJECT_ID('[dbo].[TestCases]')
                )
                DROP INDEX IX_TestCases_Name ON [dbo].[TestCases]
                ALTER TABLE [dbo].[TestCases] ALTER COLUMN [name] NVARCHAR(MAX) NOT NULL
            END
        """)
        cursor.execute("""
            IF EXISTS (
                SELECT 1
                FROM sys.columns
                WHERE object_id = OBJECT_ID('[dbo].[TestCases]')
                  AND name = 'description'
                  AND max_length <> -1
            )
            ALTER TABLE [dbo].[TestCases] ALTER COLUMN description NVARCHAR(MAX) NULL
        """)
        cursor.execute("""
            IF EXISTS (
                SELECT 1
                FROM sys.columns
                WHERE object_id = OBJECT_ID('[dbo].[TestCases]')
                  AND name = 'testcase_id'
                  AND max_length <> -1
            )
            ALTER TABLE [dbo].[TestCases] ALTER COLUMN testcase_id NVARCHAR(MAX) NULL
        """)

        conn.commit()
        if owns_conn:
            conn.close()
        print("[SUCCESS] TestCases table created/verified")
    except Exception as e:
        if owns_conn and conn:
            conn.close()
        print(f"[ERROR] Error creating TestCases table: {str(e)}")

def create_values_table_if_missing(conn=None):
    """Create/upgrade Values table used for uploaded Excel files."""
    owns_conn = conn is None
    try:
        if owns_conn:
            conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='Values' AND xtype='U')
            CREATE TABLE [dbo].[Values] (
                id INT IDENTITY(1,1) PRIMARY KEY,
                file_name NVARCHAR(255) NOT NULL,
                original_name NVARCHAR(255) NOT NULL,
                file_path NVARCHAR(500) NOT NULL,
                file_size BIGINT NULL,
                uploaded_by NVARCHAR(255) NULL,
                uploaded_at DATETIME DEFAULT GETDATE(),
                status NVARCHAR(50) DEFAULT 'Active'
            )
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'Values' AND COLUMN_NAME = 'status')
            ALTER TABLE [dbo].[Values] ADD status NVARCHAR(50) DEFAULT 'Active'
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'Values' AND COLUMN_NAME = 'uploaded_at')
            ALTER TABLE [dbo].[Values] ADD uploaded_at DATETIME DEFAULT GETDATE()
        """)

        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_Values_UploadedByStatus' AND object_id = OBJECT_ID('[dbo].[Values]')
            )
            CREATE INDEX IX_Values_UploadedByStatus ON [dbo].[Values]([uploaded_by], [status])
        """)

        conn.commit()
        if owns_conn:
            conn.close()
        print("[SUCCESS] Values table created/verified")
    except Exception as e:
        if owns_conn and conn:
            conn.close()
        print(f"[ERROR] Error creating Values table: {str(e)}")

def create_excel_mapping_table_if_missing(conn=None):
    """Create/upgrade ExcelMapping table that maps testcase -> excel file/sheet."""
    owns_conn = conn is None
    try:
        if owns_conn:
            conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='ExcelMapping' AND xtype='U')
            CREATE TABLE [dbo].[ExcelMapping] (
                id INT IDENTITY(1,1) PRIMARY KEY,
                testcase_id INT NOT NULL,
                excel_file_id INT NOT NULL,
                sheet_name NVARCHAR(255) NOT NULL,
                data_sets INT DEFAULT 0,
                created_at DATETIME DEFAULT GETDATE(),
                updated_at DATETIME NULL
            )
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ExcelMapping' AND COLUMN_NAME = 'data_sets')
            ALTER TABLE [dbo].[ExcelMapping] ADD data_sets INT DEFAULT 0
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ExcelMapping' AND COLUMN_NAME = 'updated_at')
            ALTER TABLE [dbo].[ExcelMapping] ADD updated_at DATETIME NULL
        """)

        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'UQ_ExcelMapping_Testcase' AND object_id = OBJECT_ID('[dbo].[ExcelMapping]')
            )
            CREATE UNIQUE INDEX UQ_ExcelMapping_Testcase ON [dbo].[ExcelMapping]([testcase_id])
        """)
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_ExcelMapping_File' AND object_id = OBJECT_ID('[dbo].[ExcelMapping]')
            )
            CREATE INDEX IX_ExcelMapping_File ON [dbo].[ExcelMapping]([excel_file_id])
        """)

        conn.commit()
        if owns_conn:
            conn.close()
        print("[SUCCESS] ExcelMapping table created/verified")
    except Exception as e:
        if owns_conn and conn:
            conn.close()
        print(f"[ERROR] Error creating ExcelMapping table: {str(e)}")

def ensure_excel_mapping_infrastructure(conn=None):
    """Ensure TestCases/Values/ExcelMapping infra exists for Excel mapping flows."""
    create_testcases_table_if_missing(conn)
    create_values_table_if_missing(conn)
    create_excel_mapping_table_if_missing(conn)

def create_pages_table():
    """Create pages table if it doesn't exist"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='pages' AND xtype='U')
            CREATE TABLE pages (
                id INT IDENTITY(1,1) PRIMARY KEY,
                page_name NVARCHAR(255) NOT NULL,
                object_name NVARCHAR(255) NOT NULL,
                xpath NVARCHAR(MAX) NOT NULL,
                owner_email NVARCHAR(255) NULL,
                created_at DATETIME DEFAULT GETUTCDATE(),
                updated_at DATETIME DEFAULT GETUTCDATE()
            )
            """
        )
        cursor.execute("""
            IF COL_LENGTH('pages', 'xpath') IS NOT NULL AND COL_LENGTH('pages', 'xpath') <> -1
            BEGIN
                ALTER TABLE pages ALTER COLUMN xpath NVARCHAR(MAX) NOT NULL;
            END
        """)
        conn.commit()
        conn.close()
        print("[SUCCESS] pages table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating pages table: {str(e)}")

def ensure_pages_timestamp_columns(cursor) -> None:
    """Best-effort: ensure legacy `pages` table has timestamp columns used by update flows."""
    try:
        cursor.execute("""
            IF OBJECT_ID('pages', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'pages' AND COLUMN_NAME = 'updated_at'
            )
            BEGIN
                ALTER TABLE pages ADD updated_at DATETIME DEFAULT GETUTCDATE();
            END
        """)
        cursor.execute("""
            IF OBJECT_ID('pages', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'pages' AND COLUMN_NAME = 'created_at'
            )
            BEGIN
                ALTER TABLE pages ADD created_at DATETIME DEFAULT GETUTCDATE();
            END
        """)
        cursor.execute("""
            IF OBJECT_ID('pages', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'pages' AND COLUMN_NAME = 'owner_email'
            )
            BEGIN
                ALTER TABLE pages ADD owner_email NVARCHAR(255) NULL;
            END
        """)
    except Exception as e:
        print(f"[WARNING] Failed to ensure pages timestamp columns: {str(e)}")

def ensure_xpath_column_max(cursor, table_name: str, nullable: bool = True) -> None:
    """Best-effort: widen xpath column to NVARCHAR(MAX) for dynamic test steps tables."""
    try:
        escaped_table_name = table_name.replace(']', ']]')
        table_literal = table_name.replace("'", "''")
        nullability = "NULL" if nullable else "NOT NULL"
        cursor.execute(f"""
            IF COL_LENGTH('{table_literal}', 'xpath') IS NOT NULL AND COL_LENGTH('{table_literal}', 'xpath') <> -1
            BEGIN
                ALTER TABLE [{escaped_table_name}] ALTER COLUMN xpath NVARCHAR(MAX) {nullability};
            END
        """)
    except Exception as e:
        print(f"[WARNING] Could not widen xpath column for {table_name}: {str(e)}")

def create_brd_table_if_not_exists():
    """Create BRD table if it doesn't exist"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if table exists
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='BRD' AND xtype='U')
            CREATE TABLE BRD (
                id INT IDENTITY(1,1) PRIMARY KEY,
                file_name NVARCHAR(255) NOT NULL,
                file_type NVARCHAR(50) NOT NULL,
                upload_mode NVARCHAR(100) NOT NULL DEFAULT 'brd-generation',
                [type] NVARCHAR(100) NOT NULL DEFAULT 'brd-generation',
                original_name NVARCHAR(255) NOT NULL,
                file_path NVARCHAR(500) NOT NULL,
                file_size BIGINT NOT NULL,
                uploaded_by NVARCHAR(255) NOT NULL,
                uploaded_at DATETIME DEFAULT GETDATE(),
                description NVARCHAR(1000) NULL,
                status NVARCHAR(50) DEFAULT 'Active',
                FOREIGN KEY (uploaded_by) REFERENCES Authentication(email) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'BRD' AND COLUMN_NAME = 'upload_mode')
            ALTER TABLE BRD ADD upload_mode NVARCHAR(100) NOT NULL DEFAULT 'brd-generation'
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'BRD' AND COLUMN_NAME = 'type')
            ALTER TABLE BRD ADD [type] NVARCHAR(100) NOT NULL DEFAULT 'brd-generation'
        """)
        cursor.execute("""
            UPDATE BRD
            SET upload_mode = COALESCE(NULLIF(LTRIM(RTRIM(upload_mode)), ''), NULLIF(LTRIM(RTRIM([type])), ''), 'brd-generation'),
                [type] = COALESCE(NULLIF(LTRIM(RTRIM([type])), ''), NULLIF(LTRIM(RTRIM(upload_mode)), ''), 'brd-generation')
            WHERE upload_mode IS NULL OR LTRIM(RTRIM(upload_mode)) = '' OR [type] IS NULL OR LTRIM(RTRIM([type])) = ''
        """)
        
        # Create indexes if they don't exist
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_FileType')
            CREATE INDEX IX_BRD_FileType ON BRD(file_type)
        """)
        
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadedBy')
            CREATE INDEX IX_BRD_UploadedBy ON BRD(uploaded_by)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadMode')
            CREATE INDEX IX_BRD_UploadMode ON BRD(upload_mode)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_Type')
            CREATE INDEX IX_BRD_Type ON BRD([type])
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadedByModeType')
            CREATE INDEX IX_BRD_UploadedByModeType ON BRD(uploaded_by, upload_mode, [type], file_type)
        """)
        
        conn.commit()
        conn.close()
        print("[SUCCESS] BRD table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating BRD table: {str(e)}")

def auto_generate_allure_report():
    """Automatically generate Allure report after test execution"""
    try:
        # Get the project root directory (parent of new_backend)
        current_dir = os.getcwd()
        if current_dir.endswith('new_backend'):
            project_root = os.path.dirname(current_dir)
        else:
            project_root = current_dir

        allure_results_path = os.path.join(project_root, 'allure-results-new')
        allure_report_path = os.path.join(project_root, 'allure-report')

        print(f"[ALLURE] Looking for results in: {allure_results_path}")

        # CRITICAL: Clear old allure report to prevent stale data
        if os.path.exists(allure_report_path):
            print(f"[ALLURE_CLEAR] Clearing old allure report: {allure_report_path}")
            try:
                import shutil
                shutil.rmtree(allure_report_path)
                print(f"[ALLURE_CLEAR] Successfully cleared old allure report")
            except Exception as e:
                print(f"[ALLURE_CLEAR] Warning: Could not clear old report: {str(e)}")

        if not os.path.exists(allure_results_path):
            print("[ALLURE] No allure-results-new directory found")
            return False

        # Check if there are any result files
        result_files = [f for f in os.listdir(allure_results_path) if f.endswith('.json')]
        if not result_files:
            print("[ALLURE] No test results available for report generation")
            return False

        print(f"[ALLURE] Found {len(result_files)} result files for auto-generation")

        # Check if report needs regeneration by comparing timestamps
        report_index_path = os.path.join(allure_report_path, 'index.html')
        if os.path.exists(report_index_path):
            report_time = os.path.getmtime(report_index_path)
            latest_result_time = max([os.path.getmtime(os.path.join(allure_results_path, f))
                                    for f in result_files])

            if report_time >= latest_result_time:
                print("[ALLURE] Report is already up-to-date, skipping auto-generation")
                return True

        allure_report_path = os.path.join(project_root, 'allure-report')

        # Clean previous report
        if os.path.exists(allure_report_path):
            shutil.rmtree(allure_report_path)

        # Create report directory
        os.makedirs(allure_report_path, exist_ok=True)

        # Try multiple possible Allure CLI locations
        # Detect OS and use appropriate executable
        import platform
        is_windows = platform.system() == 'Windows'
        print(f"[ALLURE] Detected OS: {platform.system()}, is_windows: {is_windows}")

        if is_windows:
            local_allure_path = os.path.join(project_root, 'allure-2.24.0', 'bin', 'allure.bat')
            possible_allure_commands = [
                local_allure_path,  # Local repo path first
                r'C:\allure\allure-2.24.0\bin\allure.bat',
                r'C:\allure\bin\allure.bat',
                'allure.bat',
                'allure'
            ]
        else:
            # Linux/Unix systems - use executable without .bat extension
            possible_allure_commands = [
                local_allure_path, 
                'allure', # Local repo path first  # Older server path fallback
                '/usr/local/bin/allure',
                '/usr/bin/allure'
                
            ]

        # Debug: Print the local allure path we're trying to use
        print(f"[ALLURE] Local allure path: {local_allure_path}")
        print(f"[ALLURE] Local allure exists: {os.path.exists(local_allure_path)}")

        allure_cli_worked = False

        for allure_cmd in possible_allure_commands:
            try:
                print(f"[ALLURE] Auto-generation trying CLI: {allure_cmd}")
                result = subprocess.run([
                    allure_cmd, 'generate', allure_results_path,
                    '-o', allure_report_path, '--clean'
                ], check=True, capture_output=True, text=True, timeout=30)

                print(f"[SUCCESS] Auto-generated Allure report with: {allure_cmd}")
                allure_cli_worked = True
                break

            except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as e:
                print(f"[ALLURE] Auto-generation failed with {allure_cmd}: {str(e)}")
                continue

        if not allure_cli_worked:
            print("[ALLURE] All CLI attempts failed, using HTML fallback for auto-generation")
            # Fall back to simple HTML report
            html_report = generate_html_report(allure_results_path, result_files)
            report_file = os.path.join(allure_report_path, 'index.html')
            with open(report_file, 'w', encoding='utf-8') as f:
                f.write(html_report)
            print("[ALLURE] Auto-generated fallback HTML report")

        return True

    except Exception as e:
        print(f"[ERROR] Failed to auto-generate Allure report: {str(e)}")
        return False

def generate_html_report(allure_results_path, result_files):
    """Generate HTML report from JSON results"""
    try:
        # Load all test results
        test_results = []
        for result_file in result_files:
            file_path = os.path.join(allure_results_path, result_file)
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    result_data = json.load(f)
                    test_results.append(result_data)
            except Exception as e:
                print(f"[WARNING] Could not load result file {result_file}: {e}")
        
        # Calculate summary stats
        total_tests = len(test_results)
        passed_tests = len([r for r in test_results if r.get('status') == 'passed'])
        failed_tests = len([r for r in test_results if r.get('status') == 'failed'])
        
        # Generate HTML
        html_template = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Test Results Report</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background-color: white;
            padding: 20px;
            border-radius: 8px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .header {{
            text-align: center;
            margin-bottom: 30px;
            padding-bottom: 20px;
            border-bottom: 2px solid #eee;
        }}
        .summary {{
            display: flex;
            justify-content: space-around;
            margin-bottom: 30px;
            padding: 20px;
            background-color: #f8f9fa;
            border-radius: 6px;
        }}
        .stat {{
            text-align: center;
        }}
        .stat-number {{
            font-size: 2em;
            font-weight: bold;
            margin-bottom: 5px;
        }}
        .stat-label {{
            font-size: 0.9em;
            color: #666;
        }}
        .passed {{ color: #28a745; }}
        .failed {{ color: #dc3545; }}
        .total {{ color: #007bff; }}
        .test-result {{
            margin-bottom: 20px;
            padding: 15px;
            border-radius: 6px;
            border-left: 4px solid #ddd;
        }}
        .test-result.passed {{
            background-color: #d4edda;
            border-left-color: #28a745;
        }}
        .test-result.failed {{
            background-color: #f8d7da;
            border-left-color: #dc3545;
        }}
        .test-name {{
            font-weight: bold;
            font-size: 1.1em;
            margin-bottom: 10px;
        }}
        .test-details {{
            font-size: 0.9em;
            color: #666;
        }}
        .error-details {{
            margin-top: 10px;
            padding: 10px;
            background-color: #f8f9fa;
            border-radius: 4px;
            font-family: monospace;
            font-size: 0.8em;
        }}
        .timestamp {{
            font-size: 0.8em;
            color: #999;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Test Results Report</h1>
            <p class="timestamp">Generated on {datetime.now(pytz.timezone('Asia/Kolkata')).strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>
        
        <div class="summary">
            <div class="stat">
                <div class="stat-number total">{total_tests}</div>
                <div class="stat-label">Total Tests</div>
            </div>
            <div class="stat">
                <div class="stat-number passed">{passed_tests}</div>
                <div class="stat-label">Passed</div>
            </div>
            <div class="stat">
                <div class="stat-number failed">{failed_tests}</div>
                <div class="stat-label">Failed</div>
            </div>
        </div>
        
        <div class="test-results">
            <h2>Test Details</h2>
"""
        
        # Add individual test results
        for result in test_results:
            status = result.get('status', 'unknown')
            name = result.get('name', 'Unknown Test')
            full_name = result.get('fullName', name)
            
            # Calculate duration
            start_time = result.get('start', 0)
            stop_time = result.get('stop', 0)
            duration = (stop_time - start_time) / 1000 if stop_time > start_time else 0
            
            # Format timestamps
            start_str = datetime.fromtimestamp(start_time / 1000).strftime('%H:%M:%S') if start_time else 'N/A'
            
            html_template += f"""
            <div class="test-result {status}">
                <div class="test-name">{name}</div>
                <div class="test-details">
                    <strong>Full Name:</strong> {full_name}<br>
                    <strong>Status:</strong> {status.upper()}<br>
                    <strong>Duration:</strong> {duration:.2f}s<br>
                    <strong>Start Time:</strong> {start_str}
                </div>
"""
            
            # Add error details if test failed
            if status == 'failed' and result.get('statusDetails'):
                error_msg = result['statusDetails'].get('message', 'No error message')
                html_template += f"""
                <div class="error-details">
                    <strong>Error:</strong><br>
                    {error_msg}
                </div>
"""
            
            html_template += "</div>"
        
        html_template += """
        </div>
    </div>
</body>
</html>
"""
        
        return html_template
        
    except Exception as e:
        print(f"[ERROR] Failed to generate HTML report: {str(e)}")
        return f"<html><body><h1>Error generating report</h1><p>{str(e)}</p></body></html>"

def _normalize_result_metadata_datetime(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        normalized = value.astimezone(timezone.utc) if value.tzinfo else value
        return normalized.replace(tzinfo=None).isoformat()
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        candidate = stripped.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            return stripped
        normalized = parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed
        return normalized.replace(tzinfo=None).isoformat()
    return str(value)


def store_selenium_results(testcase_name, result, user_email=None):
    """Store test execution results in selenium_results table"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Ensure selenium_results table exists
        create_selenium_results_table()

        # HISTORY: Keep execution history - do not delete old results
        print(f"[DB_HISTORY] Storing new execution result for testcase: {testcase_name}")
        # Note: Not deleting old results to maintain execution history

        # Debug: Log what we're about to store
        print(f"[DB_STORE] Storing results for testcase: {testcase_name}")
        print(f"  project_name: '{result.get('project_name', '')}'")
        print(f"  module_name: '{result.get('module_name', '')}'")
        print(f"  suite_type: '{result.get('suite_type', '')}'")
        print(f"  status: '{result.get('status', 'UNKNOWN')}'")
        print(f"  user_email: '{user_email}'")

        # Get current user information from passed parameter
        current_user_email = user_email
        username = ''
        role = ''

        if current_user_email:
            try:
                # Get user details from Authentication table
                user_cursor = conn.cursor()
                user_cursor.execute("""
                    SELECT username, role FROM Authentication
                    WHERE email = ? AND status = 'Approved'
                """, (current_user_email,))
                user_data = user_cursor.fetchone()
                if user_data:
                    username = user_data[0] or ''
                    role = user_data[1] or ''
                    print(f"[DB_STORE] Found user info: username='{username}', role='{role}'")
                else:
                    print(f"[DB_STORE] No user data found for email: {current_user_email}")
                user_cursor.close()
            except Exception as e:
                print(f"[WARNING] Could not retrieve user info for {current_user_email}: {str(e)}")
        else:
            print(f"[DB_STORE] No user_email provided, storing with empty username/role")

        cursor.execute("""
            INSERT INTO selenium_results (
                testcase_name, projectname, modulename, testsuitename, testcasename, status, total_steps, passed_steps,
                failed_steps, skipped_steps, execution_time, start_time, end_time,
                error_message, step_details, browser_info, testcase_id, testrun_id, result_id, username, role, executor_type, user_email,
                execution_lab_run_id, execution_lab_status, agent_pool, environment_profile, priority, scheduled_at,
                attempt_number, max_attempts, retry_of, retry_backoff_seconds, artifact_retention_days,
                artifact_expires_at, auto_cleanup_artifacts, allure_report_url, external_execution_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            testcase_name,
            result.get('project_name', ''),
            result.get('module_name', ''),
            result.get('suite_type', ''),
            testcase_name,  # testcasename is same as testcase_name
            result.get('status', 'UNKNOWN'),
            result.get('total_steps', 0),
            result.get('passed_steps', 0),
            result.get('failed_steps', 0),
            result.get('skipped_steps', 0),
            result.get('execution_time', ''),
            result.get('start_time'),
            result.get('end_time'),
            result.get('error_message', ''),
            json.dumps(result.get('step_results', [])),
            result.get('browser_info', 'Chrome'),
            result.get('testcase_id', ''),
            result.get('testrun_id', ''),
            result.get('result_id', ''),
            username,
            role,
            result.get('executor_type', 'selenium'),
            current_user_email,
            result.get('execution_lab_run_id', ''),
            result.get('execution_lab_status', ''),
            result.get('agent_pool', ''),
            result.get('environment_profile', ''),
            result.get('priority', ''),
            _normalize_result_metadata_datetime(result.get('scheduled_at')),
            int(result.get('attempt_number') or 0),
            int(result.get('max_attempts') or 1),
            result.get('retry_of', ''),
            int(result.get('retry_backoff_seconds') or 0),
            result.get('artifact_retention_days'),
            _normalize_result_metadata_datetime(result.get('artifact_expires_at')),
            1 if result.get('auto_cleanup_artifacts') else 0 if result.get('auto_cleanup_artifacts') is not None else None,
            result.get('allure_report_url', ''),
            result.get('external_execution_id', ''),
        ))
        
        conn.commit()
        conn.close()
        print(f"[SUCCESS] Results stored in selenium_results table for: {testcase_name}")
        
    except Exception as e:
        print(f"[ERROR] Error storing selenium results: {str(e)}")

from admin.routes import create_admin_blueprint
from catalog.routes import create_catalog_blueprint
from execution.routes import create_execution_blueprint
from reporting.routes import create_reporting_blueprint
from reporting.traceability_routes import create_traceability_blueprint
from reporting.traceability_service import ensure_requirement_traceability_schema
from files.routes import create_files_blueprint
from ai.routes import create_ai_blueprint
from ai.ai_authoring_routes import create_ai_authoring_blueprint

def get_route_dependencies():
    return {
        'settings': settings,
        'socketio': socketio,
        'get_db_connection': get_db_connection,
        'table_exists': table_exists,
        'get_allure_report_host': get_allure_report_host,
        'format_timestamp': format_timestamp,
        'sanitize_table_name': sanitize_table_name,
        'sanitize_id_component': sanitize_id_component,
        'generate_unique_table_name': generate_unique_table_name,
        'generate_testcase_id': generate_testcase_id,
        'generate_testrun_id': generate_testrun_id,
        'generate_result_id': generate_result_id,
        'migrate_test_steps': migrate_test_steps,
        'renumber_testcases_after_deletion': renumber_testcases_after_deletion,
        'cascade_delete_testcase': cascade_delete_testcase,
        'ensure_excel_mapping_infrastructure': ensure_excel_mapping_infrastructure,
        'ensure_pages_timestamp_columns': ensure_pages_timestamp_columns,
        'ensure_xpath_column_max': ensure_xpath_column_max,
        'ensure_test_steps_columns_unlimited': ensure_test_steps_columns_unlimited,
        'create_brd_table_if_not_exists': create_brd_table_if_not_exists,
        'create_selenium_results_table': create_selenium_results_table,
        'create_queued_testcases_table': create_queued_testcases_table,
        'auto_generate_allure_report': auto_generate_allure_report,
        'generate_html_report': generate_html_report,
        'store_selenium_results': store_selenium_results,
        'execution_orchestrator': execution_orchestrator,
        'execution_results': execution_results,
        'remote_viewing_sessions': remote_viewing_sessions,
        'active_test_sessions': active_test_sessions,
        'RemoteViewingSession': RemoteViewingSession,
        'vnc_manager': vnc_manager,
        'vnc_lifecycle_manager': vnc_lifecycle_manager,
        'execution_log_analyzer': execution_log_analyzer,
        'ServerExecutionManager': ServerExecutionManager,
        'ExecutionRequest': ExecutionRequest,
        'get_current_user': get_current_user,
        'get_current_user_email': get_current_user_email,
        'auth_repository': auth_repository,
        'auth_service': auth_service,
        'AIServiceError': AIServiceError,
        'create_chat_completion': create_chat_completion,
        'get_brd_runtime_config': get_brd_runtime_config,
    }


def register_domain_blueprints(app):
    if app.config.get('QFAST_DOMAIN_BLUEPRINTS_REGISTERED'):
        return

    route_dependencies = get_route_dependencies()
    app.register_blueprint(create_admin_blueprint(**route_dependencies))
    app.register_blueprint(create_catalog_blueprint(**route_dependencies))
    app.register_blueprint(create_execution_blueprint(**route_dependencies))
    app.register_blueprint(create_reporting_blueprint(**route_dependencies))
    app.register_blueprint(create_files_blueprint(**route_dependencies))
    app.register_blueprint(create_ai_blueprint(**route_dependencies))
    app.register_blueprint(create_traceability_blueprint())
    app.register_blueprint(create_ai_authoring_blueprint())
    setup_system_monitor_routes(app)
    app.config['QFAST_DOMAIN_BLUEPRINTS_REGISTERED'] = True


def create_pages_master_table():
    """Create pages_master table if it doesn't exist."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='pages_master' AND xtype='U')
            CREATE TABLE pages_master (
                id INT IDENTITY(1,1) PRIMARY KEY,
                page_name NVARCHAR(255) NOT NULL UNIQUE,
                browser_url NVARCHAR(1000) NULL,
                owner_email NVARCHAR(255) NULL,
                created_date DATETIME DEFAULT GETDATE()
            )
            """
        )
        cursor.execute("""
            IF OBJECT_ID('pages_master', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'pages_master' AND COLUMN_NAME = 'owner_email'
            )
            BEGIN
                ALTER TABLE pages_master ADD owner_email NVARCHAR(255) NULL;
            END
        """)
        cursor.execute("""
            IF OBJECT_ID('pages_master', 'U') IS NOT NULL
            AND NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'pages_master' AND COLUMN_NAME = 'browser_url'
            )
            BEGIN
                ALTER TABLE pages_master ADD browser_url NVARCHAR(1000) NULL;
            END
        """)
        conn.commit()
        conn.close()
        print("[SUCCESS] pages_master table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating pages_master table: {str(e)}")


def create_brd_table():
    """Create BRD table if it doesn't exist."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='BRD' AND xtype='U')
            CREATE TABLE BRD (
                id INT IDENTITY(1,1) PRIMARY KEY,
                file_name NVARCHAR(255) NOT NULL,
                file_type NVARCHAR(50) NOT NULL,
                upload_mode NVARCHAR(100) NOT NULL DEFAULT 'brd-generation',
                [type] NVARCHAR(100) NOT NULL DEFAULT 'brd-generation',
                original_name NVARCHAR(255) NOT NULL,
                file_path NVARCHAR(500) NOT NULL,
                file_size BIGINT NOT NULL,
                uploaded_by NVARCHAR(255) NOT NULL,
                uploaded_at DATETIME DEFAULT GETDATE(),
                description NVARCHAR(1000) NULL,
                status NVARCHAR(50) DEFAULT 'Active',
                FOREIGN KEY (uploaded_by) REFERENCES Authentication(email) ON DELETE CASCADE
            )
            """
        )
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'BRD' AND COLUMN_NAME = 'upload_mode')
            ALTER TABLE BRD ADD upload_mode NVARCHAR(100) NOT NULL DEFAULT 'brd-generation'
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'BRD' AND COLUMN_NAME = 'type')
            ALTER TABLE BRD ADD [type] NVARCHAR(100) NOT NULL DEFAULT 'brd-generation'
        """)
        cursor.execute("""
            UPDATE BRD
            SET upload_mode = COALESCE(NULLIF(LTRIM(RTRIM(upload_mode)), ''), NULLIF(LTRIM(RTRIM([type])), ''), 'brd-generation'),
                [type] = COALESCE(NULLIF(LTRIM(RTRIM([type])), ''), NULLIF(LTRIM(RTRIM(upload_mode)), ''), 'brd-generation')
            WHERE upload_mode IS NULL OR LTRIM(RTRIM(upload_mode)) = '' OR [type] IS NULL OR LTRIM(RTRIM([type])) = ''
        """)
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_FileType')
            CREATE INDEX IX_BRD_FileType ON BRD(file_type)
            """
        )
        cursor.execute(
            """
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadedBy')
            CREATE INDEX IX_BRD_UploadedBy ON BRD(uploaded_by)
            """
        )
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadMode')
            CREATE INDEX IX_BRD_UploadMode ON BRD(upload_mode)
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_Type')
            CREATE INDEX IX_BRD_Type ON BRD([type])
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_BRD_UploadedByModeType')
            CREATE INDEX IX_BRD_UploadedByModeType ON BRD(uploaded_by, upload_mode, [type], file_type)
        """)
        conn.commit()
        conn.close()
        print("[SUCCESS] BRD table created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating BRD table: {str(e)}")


def initialize_startup_resources():
    db_available, db_error = check_db_connection()
    if not db_available:
        print(
            "[WARNING] Database startup initialization skipped because the configured "
            f"SQL Server is unreachable at {settings.database.host}:{settings.database.port} "
            f"for database {settings.database.name}"
        )
        print(f"[WARNING] Database connection error: {db_error}")
        return

    create_selenium_results_table()
    create_queued_testcases_table()
    try:
        auth_repository.ensure_auth_schema()
        print("[SUCCESS] Authentication schema created/verified")
    except Exception as e:
        print(f"[ERROR] Error creating Authentication schema: {str(e)}")
    create_pages_master_table()
    create_pages_table()
    create_testcases_table_if_missing()
    create_values_table_if_missing()
    create_excel_mapping_table_if_missing()
    create_brd_table()
    ensure_requirement_traceability_schema()


def print_startup_banner():
    print("[START] Starting Flask API Server with Selenium & Playwright Integration")
    print(f"[DATABASE] Database: {settings.database.name} on {settings.database.host}")
    print(f"[SERVER] Server: {settings.backend_public_url}")
    print("[INFO] API Endpoints:")
    print("   - Health Check: /api/health")
    print("   - Projects: /api/projects")
    print("   - Test Cases: /api/testcases")
    print("   - Update Test Case: /api/testcases/<id> (PUT)")
    print("   - Delete Test Case: /api/testcases/<id> (DELETE)")
    print("   - Test Steps: /api/teststeps")
    print("   - Test Execution: /api/execute/<testcase_name>")
    print("   - Playwright Execution: /api/playwright/execute/<testcase_name>")
    print("   - Selenium Execution: /api/selenium/execute/<testcase_name>")
    print("   - Available Executors: /api/executors/available")
    print("   - Test Executor Connection: /api/executors/test-connection")
    print("   - Test Results: /api/results")
    print("   - Reports: /api/allure/generate")
    print("   - Allure Force Regenerate: /api/allure/force-regenerate")
    print("   - Allure Status: /api/allure/status")
    print("   - Allure Open: /api/allure/open")
    print("   - Allure Report Access: /allure-report/index.html")
    print("   - Allure Screenshots: /allure-results/<filename>")
    print("   - Pages Master: /api/page-names (GET, POST)")
    print("   - Pages: /api/pages (POST), /api/pages/bulk (POST), /api/pages/<page_name> (GET)")
    print("   - Fix Project/Module Names: /api/fix-project-module-names (POST)")
    print("   - Populate Missing Metadata: /api/populate-missing-testcase-metadata (POST)")
    print("   - Cleanup Orphaned Data: /api/cleanup-orphaned-data (POST)")
    print("   - Remote Viewing Start: /api/remote-viewing/start (POST)")
    print("   - Remote Viewing Start Server Execution: /api/remote-viewing/start-server-execution (POST)")
    print("   - Server Execution Start: /api/server-execution/start (POST)")
    print("   - Remote Viewing Status: /api/remote-viewing/status/<session_id> (GET)")
    print("   - Remote Viewing Stop: /api/remote-viewing/stop/<session_id> (POST)")
    print("   - Remote Viewing Stream: /api/remote-viewing/stream/<session_id> (GET)")
    print("   - Monitor Dashboard: /api/monitor/dashboard (GET)")
    print("   - Recorded Videos: /api/monitor/recorded-videos (GET)")
    print("   - Socket.IO: Real-time communication enabled")
    print("   - noVNC Streaming: Integrated for server execution monitoring")
    print("[STARTUP] Global VNC/noVNC server startup DISABLED")
    print("[STARTUP] VNC functionality available only when explicitly started by user")


def build_ssl_context():
    ssl_context = None
    cert_file = os.path.join(os.path.dirname(__file__), 'certs', 'cert.pem')
    key_file = os.path.join(os.path.dirname(__file__), 'certs', 'key.pem')

    if os.path.exists(cert_file) and os.path.exists(key_file):
        print("[SSL] Using SSL certificates for HTTPS")
        ssl_context = (cert_file, key_file)
    else:
        print("[SSL] WARNING: SSL certificates not found at", cert_file)
        print("[SSL] VNC connections may fail due to missing TLS")
        print("[SSL] Run: python generate_ssl_cert.py to generate self-signed certificates")

    return ssl_context
