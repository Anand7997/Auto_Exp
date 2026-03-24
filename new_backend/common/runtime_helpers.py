from __future__ import annotations

import re
from datetime import datetime, timezone

from common.db import get_db_connection


def format_timestamp(dt):
    """Format datetimes as ISO8601 strings with timezone awareness."""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return dt


def sanitize_table_name(name: str) -> str:
    """Sanitize identifiers so they are safe to use as SQL Server table names."""
    sanitized = re.sub(r"[ \-]+", "_", name)
    sanitized = re.sub(r"[^\w]", "", sanitized)
    return sanitized


def generate_unique_table_name(project_name: str, module_name: str, testcase_name: str) -> str:
    """Generate a unique, SQL-safe table name for testcase step tables."""
    proj_part = sanitize_table_name(project_name)
    mod_part = sanitize_table_name(module_name)
    tc_part = sanitize_table_name(testcase_name)

    table_name = f"{proj_part}_{mod_part}_{tc_part}"
    if len(table_name) > 128:
        available_for_tc = 128 - len(f"{proj_part[:30]}_{mod_part[:30]}_") - 1
        tc_part = tc_part[:available_for_tc] if available_for_tc > 0 else tc_part[:50]
        table_name = f"{proj_part[:30]}_{mod_part[:30]}_{tc_part}"

    return table_name


def resolve_testcase_storage_metadata(cursor, testcase_id: int):
    """Return testcase storage metadata using authoritative DB relationships."""
    cursor.execute(
        """
        SELECT
            tc.id,
            tc.name,
            tc.testcase_id,
            COALESCE(p1.name, p2.name, NULL) AS project_name,
            COALESCE(m.module_name, NULL) AS module_name
        FROM TestCases tc
        LEFT JOIN Modules m ON tc.module_id = m.id
        LEFT JOIN Projects p1 ON tc.project_id = p1.id
        LEFT JOIN Projects p2 ON m.project_id = p2.id
        WHERE tc.id = ?
        """,
        (testcase_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None

    project_name = row[3]
    module_name = row[4]
    if project_name and module_name:
        table_name = generate_unique_table_name(project_name, module_name, row[1])
    else:
        table_name = sanitize_table_name(row[1])

    return {
        "id": row[0],
        "name": row[1],
        "testcase_id": row[2],
        "project_name": project_name,
        "module_name": module_name,
        "table_name": table_name,
    }


def sanitize_id_component(name: str) -> str:
    """Sanitize name fragments used inside testcase/run identifiers."""
    return re.sub(r"[^a-zA-Z0-9]", "", name)


def generate_testrun_id(suite_type: str, testcase_name: str, conn=None) -> str:
    """Generate TestRun_id in format: testsuitename_testcasename_TR001."""
    fresh_conn = get_db_connection()
    cursor = fresh_conn.cursor()

    suite_part = sanitize_id_component(suite_type)
    tc_part = sanitize_id_component(testcase_name)

    cursor.execute(
        """
        SELECT COUNT(*) FROM selenium_results
        WHERE testrun_id LIKE ?
        """,
        (f"{suite_part}_{tc_part}_TR%",),
    )

    count = cursor.fetchone()[0] + 1
    cursor.close()
    fresh_conn.close()

    return f"{suite_part}_{tc_part}_TR{count:03d}"


def generate_result_id(testcase_id: str, testrun_id: str) -> str:
    """Generate Result_id by combining testcase_id and testrun_id."""
    tc_num = testcase_id.split("_TC")[-1] if "_TC" in testcase_id else "001"
    tr_num = testrun_id.split("_TR")[-1] if "_TR" in testrun_id else "001"
    return f"TC{tc_num}_TR{tr_num}"
