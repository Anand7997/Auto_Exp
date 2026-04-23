from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from common.runtime_helpers import format_timestamp, generate_unique_table_name


PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")
SAFE_DATASET_KEY = re.compile(r"[^a-zA-Z0-9]+")

# --- Governance constants ---
MODULE_STATUS_TRANSITIONS: dict[str, list[str]] = {
    "draft": ["review_requested", "active", "deprecated"],
    "review_requested": ["active", "rejected", "draft"],
    "rejected": ["draft", "review_requested"],
    "active": ["deprecated", "draft"],
    "deprecated": ["draft", "review_requested", "active"],
}

STALE_LOCATOR_THRESHOLD_DAYS = 30


def ensure_reusable_design_schema(conn) -> None:
    cursor = conn.cursor()
    statements = [
        """
        IF OBJECT_ID('ReusableBusinessModules', 'U') IS NULL
        BEGIN
            CREATE TABLE ReusableBusinessModules (
                id INT IDENTITY(1,1) PRIMARY KEY,
                project_id INT NULL,
                module_name NVARCHAR(255) NOT NULL,
                description NVARCHAR(MAX) NULL,
                status NVARCHAR(50) NOT NULL DEFAULT 'draft',
                default_dataset_id INT NULL,
                source_testcase_id INT NULL,
                owner_email NVARCHAR(255) NULL,
                current_version INT NOT NULL DEFAULT 1,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
            )
        END
        """,
        """
        IF OBJECT_ID('ReusableBusinessModules', 'U') IS NOT NULL
        AND COL_LENGTH('ReusableBusinessModules', 'default_dataset_id') IS NULL
        BEGIN
            ALTER TABLE ReusableBusinessModules ADD default_dataset_id INT NULL
        END
        """,
        """
        IF OBJECT_ID('ReusableBusinessModules', 'U') IS NOT NULL
        AND COL_LENGTH('ReusableBusinessModules', 'source_testcase_id') IS NULL
        BEGIN
            ALTER TABLE ReusableBusinessModules ADD source_testcase_id INT NULL
        END
        """,
        """
        IF OBJECT_ID('ReusableBusinessModuleSteps', 'U') IS NULL
        BEGIN
            CREATE TABLE ReusableBusinessModuleSteps (
                id INT IDENTITY(1,1) PRIMARY KEY,
                business_module_id INT NOT NULL,
                step_order INT NOT NULL,
                step_description NVARCHAR(MAX) NOT NULL,
                page_name NVARCHAR(255) NULL,
                object_name NVARCHAR(255) NULL,
                action_type NVARCHAR(100) NOT NULL,
                xpath_snapshot NVARCHAR(MAX) NULL,
                value_template NVARCHAR(MAX) NULL,
                source_object_id INT NULL,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                CONSTRAINT FK_ReusableBusinessModuleSteps_Module
                    FOREIGN KEY (business_module_id) REFERENCES ReusableBusinessModules(id) ON DELETE CASCADE
            )
        END
        """,
        """
        IF OBJECT_ID('DesignDatasets', 'U') IS NULL
        BEGIN
            CREATE TABLE DesignDatasets (
                id INT IDENTITY(1,1) PRIMARY KEY,
                project_id INT NULL,
                dataset_name NVARCHAR(255) NOT NULL,
                description NVARCHAR(MAX) NULL,
                data_json NVARCHAR(MAX) NOT NULL,
                schema_json NVARCHAR(MAX) NULL,
                status NVARCHAR(50) NOT NULL DEFAULT 'active',
                owner_email NVARCHAR(255) NULL,
                current_version INT NOT NULL DEFAULT 1,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
            )
        END
        """,
        """
        IF OBJECT_ID('TestCaseCompositions', 'U') IS NULL
        BEGIN
            CREATE TABLE TestCaseCompositions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                testcase_id INT NOT NULL,
                source_mode NVARCHAR(50) NOT NULL DEFAULT 'business_module',
                owner_email NVARCHAR(255) NULL,
                current_version INT NOT NULL DEFAULT 1,
                generated_steps_count INT NOT NULL DEFAULT 0,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                last_synced_at DATETIME2 NULL
            )
        END
        """,
        """
        IF OBJECT_ID('TestCaseCompositionItems', 'U') IS NULL
        BEGIN
            CREATE TABLE TestCaseCompositionItems (
                id INT IDENTITY(1,1) PRIMARY KEY,
                composition_id INT NOT NULL,
                business_module_id INT NOT NULL,
                dataset_id INT NULL,
                sequence_no INT NOT NULL,
                binding_json NVARCHAR(MAX) NULL,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
                CONSTRAINT FK_TestCaseCompositionItems_Composition
                    FOREIGN KEY (composition_id) REFERENCES TestCaseCompositions(id) ON DELETE CASCADE
            )
        END
        """,
        """
        IF OBJECT_ID('CatalogAssetVersions', 'U') IS NULL
        BEGIN
            CREATE TABLE CatalogAssetVersions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                asset_type NVARCHAR(100) NOT NULL,
                asset_id INT NOT NULL,
                asset_name NVARCHAR(255) NULL,
                version_number INT NOT NULL,
                change_type NVARCHAR(50) NOT NULL,
                snapshot_json NVARCHAR(MAX) NOT NULL,
                created_by NVARCHAR(255) NULL,
                created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
            )
        END
        """,
        """
        IF OBJECT_ID('ReusableBusinessModules', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_ReusableBusinessModules_OwnerProject'
              AND object_id = OBJECT_ID('ReusableBusinessModules')
        )
        BEGIN
            CREATE INDEX IX_ReusableBusinessModules_OwnerProject
            ON ReusableBusinessModules(owner_email, project_id)
        END
        """,
        """
        IF OBJECT_ID('ReusableBusinessModuleSteps', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_ReusableBusinessModuleSteps_ModuleStepOrder'
              AND object_id = OBJECT_ID('ReusableBusinessModuleSteps')
        )
        BEGIN
            CREATE INDEX IX_ReusableBusinessModuleSteps_ModuleStepOrder
            ON ReusableBusinessModuleSteps(business_module_id, step_order)
        END
        """,
        """
        IF OBJECT_ID('DesignDatasets', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_DesignDatasets_OwnerProject'
              AND object_id = OBJECT_ID('DesignDatasets')
        )
        BEGIN
            CREATE INDEX IX_DesignDatasets_OwnerProject
            ON DesignDatasets(owner_email, project_id)
        END
        """,
        """
        IF OBJECT_ID('TestCaseCompositions', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseCompositions_TestcaseId'
              AND object_id = OBJECT_ID('TestCaseCompositions')
        )
        BEGIN
            CREATE UNIQUE INDEX IX_TestCaseCompositions_TestcaseId
            ON TestCaseCompositions(testcase_id)
        END
        """,
        """
        IF OBJECT_ID('TestCaseCompositionItems', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseCompositionItems_CompositionSequence'
              AND object_id = OBJECT_ID('TestCaseCompositionItems')
        )
        BEGIN
            CREATE INDEX IX_TestCaseCompositionItems_CompositionSequence
            ON TestCaseCompositionItems(composition_id, sequence_no)
        END
        """,
        """
        IF OBJECT_ID('CatalogAssetVersions', 'U') IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_CatalogAssetVersions_AssetVersion'
              AND object_id = OBJECT_ID('CatalogAssetVersions')
        )
        BEGIN
            CREATE INDEX IX_CatalogAssetVersions_AssetVersion
            ON CatalogAssetVersions(asset_type, asset_id, version_number DESC)
        END
        """,
    ]

    for statement in statements:
        cursor.execute(statement)

    conn.commit()


def normalize_json_payload(value: Any) -> Any:
    if value is None:
        return {}
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return {}
        return json.loads(stripped)
    return value


def _canonical_dataset_lookup_key(value: Any) -> str:
    raw_text = str(value or "").strip().lower()
    return SAFE_DATASET_KEY.sub("", raw_text)


def render_template_value(template: Any, context: dict[str, Any]) -> str:
    if template is None:
        return ""

    text = str(template)
    missing = object()
    canonical_context: dict[str, Any] = {}
    if isinstance(context, dict):
        for raw_key, raw_value in context.items():
            canonical_key = _canonical_dataset_lookup_key(raw_key)
            if canonical_key and canonical_key not in canonical_context:
                canonical_context[canonical_key] = raw_value

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        value = context.get(key, missing)
        if value is missing:
            canonical_key = _canonical_dataset_lookup_key(key)
            value = canonical_context.get(canonical_key, missing)
        if value is missing:
            return match.group(0)
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            return json.dumps(value)
        return str(value)

    return PLACEHOLDER_PATTERN.sub(_replace, text)


def select_dataset_record(data_payload: Any, binding: dict[str, Any] | None = None) -> dict[str, Any]:
    binding = binding or {}
    payload = normalize_json_payload(data_payload)

    if isinstance(payload, list):
        if not payload:
            record: dict[str, Any] = {}
        else:
            row_index = binding.get("row_index", 0)
            try:
                row_index = int(row_index)
            except (TypeError, ValueError):
                row_index = 0
            row_index = max(0, min(row_index, len(payload) - 1))
            chosen = payload[row_index]
            record = chosen if isinstance(chosen, dict) else {"value": chosen}
    elif isinstance(payload, dict):
        record = dict(payload)
    else:
        record = {"value": payload}

    overrides = binding.get("overrides") or {}
    if isinstance(overrides, dict):
        record.update(overrides)

    return record


def _binding_row_index(binding: dict[str, Any] | None, max_index: int) -> int:
    binding = binding or {}
    row_index = binding.get("row_index", 0)
    try:
        row_index = int(row_index)
    except (TypeError, ValueError):
        row_index = 0
    return max(0, min(row_index, max_index))


def _first_step_placeholder(module_step: dict[str, Any]) -> str | None:
    for field_name in ("value_template", "step_description"):
        value = module_step.get(field_name)
        if value is None:
            continue
        match = PLACEHOLDER_PATTERN.search(str(value))
        if match:
            return match.group(1)
    return None


def _is_column_oriented_dataset(payload: Any, module_steps: list[dict[str, Any]]) -> bool:
    if not isinstance(payload, list) or len(payload) < 2 or not module_steps:
        return False
    if not all(isinstance(row, dict) for row in payload):
        return False

    first_row_keys = list(payload[0].keys())
    if len(first_row_keys) < 2:
        return False

    first_row_key_set = set(first_row_keys)
    for row in payload[1:]:
        if set(row.keys()) != first_row_key_set:
            return False

    module_placeholders = {
        _canonical_dataset_lookup_key(placeholder)
        for placeholder in (_first_step_placeholder(step) for step in module_steps)
        if placeholder
    }
    dataset_keys = {_canonical_dataset_lookup_key(key) for key in first_row_keys}
    if module_placeholders & dataset_keys:
        return False

    return True


def count_dataset_records_for_module(data_payload: Any, module_steps: list[dict[str, Any]]) -> int:
    payload = normalize_json_payload(data_payload)
    if _is_column_oriented_dataset(payload, module_steps):
        return len(payload[0])
    return count_dataset_records(payload)


def select_dataset_record_for_module(
    data_payload: Any,
    binding: dict[str, Any] | None,
    module_steps: list[dict[str, Any]],
) -> dict[str, Any]:
    payload = normalize_json_payload(data_payload)
    if not _is_column_oriented_dataset(payload, module_steps):
        return select_dataset_record(payload, binding)

    column_keys = list(payload[0].keys())
    column_index = _binding_row_index(binding, len(column_keys) - 1)
    column_key = column_keys[column_index]
    record: dict[str, Any] = {}

    for step_index, module_step in enumerate(module_steps):
        placeholder = _first_step_placeholder(module_step)
        if not placeholder or step_index >= len(payload):
            continue
        row = payload[step_index]
        if isinstance(row, dict):
            record[placeholder] = row.get(column_key, "")

    overrides = (binding or {}).get("overrides") or {}
    if isinstance(overrides, dict):
        record.update(overrides)

    return record


def build_compiled_steps(
    composition_items: list[dict[str, Any]],
    module_steps_by_id: dict[int, list[dict[str, Any]]],
    dataset_payloads: dict[int, Any],
    resolve_object,
) -> list[dict[str, Any]]:
    compiled_steps: list[dict[str, Any]] = []
    next_step_no = 1

    for item in composition_items:
        module_id = item["business_module_id"]
        module_steps = module_steps_by_id.get(module_id, [])
        dataset_id = item.get("effective_dataset_id")
        dataset_context = select_dataset_record_for_module(dataset_payloads.get(dataset_id), item.get("binding_json"), module_steps)

        for module_step in module_steps:
            resolved_object = resolve_object(module_step)
            effective_xpath = (resolved_object or {}).get("xpath") or module_step.get("xpath_snapshot") or ""
            effective_object_name = (resolved_object or {}).get("object_name") or module_step.get("object_name") or ""
            effective_page_name = (resolved_object or {}).get("page_name") or module_step.get("page_name") or ""

            compiled_steps.append(
                {
                    "id": f"{module_id}-{module_step['step_order']}-{next_step_no}",
                    "tc_id": "",
                    "step_no": next_step_no,
                    "test_step_description": render_template_value(module_step.get("step_description"), dataset_context),
                    "page": effective_page_name,
                    "element_name": effective_object_name,
                    "action_type": module_step.get("action_type") or "CLICK",
                    "xpath": effective_xpath,
                    "values": render_template_value(module_step.get("value_template"), dataset_context),
                    "business_module_id": module_id,
                    "business_module_name": item.get("business_module_name"),
                    "dataset_id": dataset_id,
                    "dataset_name": item.get("effective_dataset_name"),
                }
            )
            next_step_no += 1

    return compiled_steps


def derive_dataset_key(seed: str, step_order: int, existing_keys: set[str]) -> str:
    normalized = SAFE_DATASET_KEY.sub("_", (seed or "").strip().lower()).strip("_")
    if not normalized:
        normalized = f"step_{step_order}"
    if normalized[0].isdigit():
        normalized = f"step_{normalized}"

    candidate = normalized
    suffix = 2
    while candidate in existing_keys:
        candidate = f"{normalized}_{suffix}"
        suffix += 1

    existing_keys.add(candidate)
    return candidate


def _insert_and_get_id(cursor, insert_sql: str, params: tuple[Any, ...] | list[Any], *, entity_name: str) -> int:
    row = cursor.execute(insert_sql, params).fetchone()
    if not row:
        raise ValueError(f"Failed to create {entity_name}")

    inserted_id = row[0]
    if inserted_id is None:
        raise ValueError(f"Failed to read new {entity_name} id")

    return int(inserted_id)


def count_dataset_records(data_payload: Any) -> int:
    payload = normalize_json_payload(data_payload)

    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        return 1 if payload else 0
    if payload in (None, ""):
        return 0
    return 1


def list_governed_objects(conn, *, actor_email: str, is_admin: bool, page_name: str | None = None, search: str | None = None) -> list[dict[str, Any]]:
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    query = """
        SELECT
            p.id,
            p.page_name,
            p.object_name,
            p.xpath,
            p.created_at,
            p.updated_at,
            ISNULL(version_info.version_number, 1) AS version_number,
            ISNULL(module_usage.module_count, 0) AS module_usage_count,
            ISNULL(testcase_usage.testcase_count, 0) AS testcase_usage_count
        FROM pages p
        LEFT JOIN (
            SELECT asset_id, MAX(version_number) AS version_number
            FROM CatalogAssetVersions
            WHERE asset_type = 'governed_object'
            GROUP BY asset_id
        ) version_info ON version_info.asset_id = p.id
        LEFT JOIN (
            SELECT source_object_id, COUNT(DISTINCT business_module_id) AS module_count
            FROM ReusableBusinessModuleSteps
            WHERE source_object_id IS NOT NULL
            GROUP BY source_object_id
        ) module_usage ON module_usage.source_object_id = p.id
        LEFT JOIN (
            SELECT step_ref.source_object_id, COUNT(DISTINCT composition.testcase_id) AS testcase_count
            FROM ReusableBusinessModuleSteps step_ref
            INNER JOIN TestCaseCompositionItems item ON item.business_module_id = step_ref.business_module_id
            INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
            WHERE step_ref.source_object_id IS NOT NULL
            GROUP BY step_ref.source_object_id
        ) testcase_usage ON testcase_usage.source_object_id = p.id
        WHERE 1 = 1
    """
    params: list[Any] = []

    if not is_admin:
        query += " AND p.owner_email = ?"
        params.append(actor_email)
    if page_name:
        query += " AND p.page_name = ?"
        params.append(page_name)
    if search:
        query += " AND (p.page_name LIKE ? OR p.object_name LIKE ?)"
        search_param = f"%{search}%"
        params.extend([search_param, search_param])

    query += " ORDER BY p.page_name, p.object_name"
    cursor.execute(query, params)

    return [
        {
            "id": row.id,
            "page_name": row.page_name,
            "object_name": row.object_name,
            "xpath": row.xpath,
            "created_at": format_timestamp(row.created_at),
            "updated_at": format_timestamp(row.updated_at),
            "version_number": row.version_number,
            "module_usage_count": row.module_usage_count,
            "testcase_usage_count": row.testcase_usage_count,
        }
        for row in cursor.fetchall()
    ]


def list_business_modules(
    conn,
    *,
    actor_email: str,
    is_admin: bool,
    project_id: int | None = None,
    include_steps: bool = False,
) -> list[dict[str, Any]]:
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    query = """
        SELECT
            rbm.id,
            rbm.project_id,
            rbm.module_name,
            rbm.description,
            rbm.status,
            rbm.default_dataset_id,
            rbm.source_testcase_id,
            dataset.dataset_name AS default_dataset_name,
            source_tc.name AS source_testcase_name,
            rbm.current_version,
            rbm.created_at,
            rbm.updated_at,
            ISNULL(step_counts.step_count, 0) AS step_count,
            ISNULL(impact_counts.testcase_count, 0) AS impacted_testcase_count
        FROM ReusableBusinessModules rbm
        LEFT JOIN DesignDatasets dataset ON dataset.id = rbm.default_dataset_id
        LEFT JOIN TestCases source_tc ON source_tc.id = rbm.source_testcase_id
        LEFT JOIN (
            SELECT business_module_id, COUNT(*) AS step_count
            FROM ReusableBusinessModuleSteps
            GROUP BY business_module_id
        ) step_counts ON step_counts.business_module_id = rbm.id
        LEFT JOIN (
            SELECT business_module_id, COUNT(DISTINCT composition.testcase_id) AS testcase_count
            FROM TestCaseCompositionItems item
            INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
            GROUP BY business_module_id
        ) impact_counts ON impact_counts.business_module_id = rbm.id
        WHERE 1 = 1
    """
    params: list[Any] = []
    if not is_admin:
        query += " AND rbm.owner_email = ?"
        params.append(actor_email)
    if project_id is not None:
        query += " AND (rbm.project_id = ? OR rbm.project_id IS NULL)"
        params.append(project_id)

    query += " ORDER BY rbm.updated_at DESC, rbm.module_name"
    cursor.execute(query, params)

    modules = [
        {
            "id": row.id,
            "project_id": row.project_id,
            "module_name": row.module_name,
            "description": row.description,
            "status": row.status,
            "default_dataset_id": row.default_dataset_id,
            "source_testcase_id": row.source_testcase_id,
            "default_dataset_name": row.default_dataset_name,
            "source_testcase_name": row.source_testcase_name,
            "current_version": row.current_version,
            "step_count": row.step_count,
            "impacted_testcase_count": row.impacted_testcase_count,
            "created_at": format_timestamp(row.created_at),
            "updated_at": format_timestamp(row.updated_at),
        }
        for row in cursor.fetchall()
    ]

    if include_steps:
        for module in modules:
            detailed_module = _fetch_owned_business_module(
                conn,
                business_module_id=module["id"],
                actor_email=actor_email,
                is_admin=is_admin,
                include_steps=True,
            )
            module["steps"] = (detailed_module or {}).get("steps", [])

    return modules


def list_design_datasets(conn, *, actor_email: str, is_admin: bool, project_id: int | None = None) -> list[dict[str, Any]]:
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    query = """
        SELECT
            dataset.id,
            dataset.project_id,
            dataset.dataset_name,
            dataset.description,
            dataset.status,
            dataset.current_version,
            dataset.data_json,
            dataset.created_at,
            dataset.updated_at,
            ISNULL(impact_counts.testcase_count, 0) AS impacted_testcase_count
        FROM DesignDatasets dataset
        LEFT JOIN (
            SELECT effective_datasets.dataset_id, COUNT(DISTINCT effective_datasets.testcase_id) AS testcase_count
            FROM (
                SELECT composition.testcase_id, COALESCE(item.dataset_id, module.default_dataset_id) AS dataset_id
                FROM TestCaseCompositionItems item
                INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
                INNER JOIN ReusableBusinessModules module ON module.id = item.business_module_id
            ) effective_datasets
            WHERE effective_datasets.dataset_id IS NOT NULL
            GROUP BY effective_datasets.dataset_id
        ) impact_counts ON impact_counts.dataset_id = dataset.id
        WHERE 1 = 1
    """
    params: list[Any] = []
    if not is_admin:
        query += " AND dataset.owner_email = ?"
        params.append(actor_email)
    if project_id is not None:
        query += " AND (dataset.project_id = ? OR dataset.project_id IS NULL)"
        params.append(project_id)

    query += " ORDER BY dataset.updated_at DESC, dataset.dataset_name"
    cursor.execute(query, params)

    datasets = []
    for row in cursor.fetchall():
        datasets.append(
            {
                "id": row.id,
                "project_id": row.project_id,
                "dataset_name": row.dataset_name,
                "description": row.description,
                "status": row.status,
                "current_version": row.current_version,
                "preview": normalize_json_payload(row.data_json),
                "impacted_testcase_count": row.impacted_testcase_count,
                "created_at": format_timestamp(row.created_at),
                "updated_at": format_timestamp(row.updated_at),
            }
        )

    return datasets


def _assert_asset_access(conn, *, asset_type: str, asset_id: int, actor_email: str | None, is_admin: bool) -> None:
    """Ensure a user can read governance metadata for an asset."""
    if is_admin:
        return
    if not actor_email:
        raise ValueError("Authentication required")

    if asset_type == "business_module":
        if not _fetch_owned_business_module(conn, business_module_id=asset_id, actor_email=actor_email, is_admin=False):
            raise ValueError("Business module not found")
        return
    if asset_type == "dataset":
        if not _fetch_owned_dataset(conn, dataset_id=asset_id, actor_email=actor_email, is_admin=False):
            raise ValueError("Dataset not found")
        return
    if asset_type == "governed_object":
        if not _fetch_governed_object_by_id(conn, object_id=asset_id, actor_email=actor_email, is_admin=False):
            raise ValueError("Governed object not found")
        return
    if asset_type == "testcase_composition":
        if not _fetch_testcase_info(conn, testcase_id=asset_id, actor_email=actor_email, is_admin=False):
            raise ValueError("Test case not found")
        return

    raise ValueError(f"Unsupported asset_type: {asset_type}")


def get_asset_versions(
    conn,
    *,
    asset_type: str,
    asset_id: int,
    limit: int = 20,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> list[dict[str, Any]]:
    ensure_reusable_design_schema(conn)
    _assert_asset_access(conn, asset_type=asset_type, asset_id=asset_id, actor_email=actor_email, is_admin=is_admin)
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT TOP (?) id, asset_type, asset_id, asset_name, version_number, change_type, snapshot_json, created_by, created_at
        FROM CatalogAssetVersions
        WHERE asset_type = ? AND asset_id = ?
        ORDER BY version_number DESC, id DESC
        """,
        (limit, asset_type, asset_id),
    )
    return [
        {
            "id": row.id,
            "asset_type": row.asset_type,
            "asset_id": row.asset_id,
            "asset_name": row.asset_name,
            "version_number": row.version_number,
            "change_type": row.change_type,
            "snapshot": normalize_json_payload(row.snapshot_json),
            "created_by": row.created_by,
            "created_at": format_timestamp(row.created_at),
        }
        for row in cursor.fetchall()
    ]


def create_or_update_dataset(
    conn,
    *,
    actor_email: str,
    is_admin: bool,
    dataset_id: int | None,
    project_id: int | None,
    name: str,
    description: str | None,
    data_payload: Any,
    schema_payload: Any = None,
) -> dict[str, Any]:
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    name = (name or "").strip()
    if not name:
        raise ValueError("Dataset name is required")

    data_json = json.dumps(normalize_json_payload(data_payload))
    schema_json = json.dumps(normalize_json_payload(schema_payload)) if schema_payload is not None else None

    if dataset_id is None:
        duplicate_query = "SELECT id FROM DesignDatasets WHERE dataset_name = ?"
        params: list[Any] = [name]
        if not is_admin:
            duplicate_query += " AND owner_email = ?"
            params.append(actor_email)
        cursor.execute(duplicate_query, params)
        if cursor.fetchone():
            raise ValueError(f'Dataset "{name}" already exists')

        dataset_id = _insert_and_get_id(
            cursor,
            """
            INSERT INTO DesignDatasets (project_id, dataset_name, description, data_json, schema_json, owner_email, current_version, status)
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?, ?, ?, 1, 'active')
            """,
            (project_id, name, description, data_json, schema_json, actor_email),
            entity_name="dataset",
        )
        version_number = 1
        change_type = "created"
    else:
        existing = _fetch_owned_dataset(conn, dataset_id=dataset_id, actor_email=actor_email, is_admin=is_admin)
        if not existing:
            raise ValueError("Dataset not found")

        version_number = existing["current_version"] + 1
        cursor.execute(
            """
            UPDATE DesignDatasets
            SET project_id = ?,
                dataset_name = ?,
                description = ?,
                data_json = ?,
                schema_json = ?,
                current_version = ?,
                updated_at = SYSUTCDATETIME()
            WHERE id = ?
            """,
            (project_id, name, description, data_json, schema_json, version_number, dataset_id),
        )
        change_type = "updated"

    dataset = _fetch_owned_dataset(conn, dataset_id=dataset_id, actor_email=actor_email, is_admin=is_admin)
    _record_asset_version(
        conn,
        asset_type="dataset",
        asset_id=dataset_id,
        asset_name=name,
        version_number=version_number,
        change_type=change_type,
        snapshot=dataset,
        actor_email=actor_email,
    )

    impacted = []
    if change_type == "updated":
        impacted = sync_impacted_testcases_for_dataset(
            conn,
            dataset_id=dataset_id,
            actor_email=actor_email,
            is_admin=is_admin,
        )

    conn.commit()
    dataset["impacted_testcases"] = impacted
    return dataset


def create_or_update_business_module(
    conn,
    *,
    actor_email: str,
    is_admin: bool,
    business_module_id: int | None,
    project_id: int | None,
    name: str,
    description: str | None,
    steps: list[dict[str, Any]],
    status: str = "draft",
    default_dataset_id: int | None = None,
    source_testcase_id: int | None = None,
) -> dict[str, Any]:
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    name = (name or "").strip()
    if not name:
        raise ValueError("Business module name is required")
    if not steps:
        raise ValueError("At least one business module step is required")

    if business_module_id is None:
        duplicate_query = "SELECT id FROM ReusableBusinessModules WHERE module_name = ?"
        params: list[Any] = [name]
        if project_id is not None:
            duplicate_query += " AND (project_id = ? OR project_id IS NULL)"
            params.append(project_id)
        if not is_admin:
            duplicate_query += " AND owner_email = ?"
            params.append(actor_email)
        cursor.execute(duplicate_query, params)
        if cursor.fetchone():
            raise ValueError(f'Business module "{name}" already exists')

        business_module_id = _insert_and_get_id(
            cursor,
            """
            INSERT INTO ReusableBusinessModules (project_id, module_name, description, status, default_dataset_id, source_testcase_id, owner_email, current_version)
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (project_id, name, description, status or "draft", default_dataset_id, source_testcase_id, actor_email),
            entity_name="business module",
        )
        version_number = 1
        change_type = "created"
    else:
        existing = _fetch_owned_business_module(
            conn,
            business_module_id=business_module_id,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        if not existing:
            raise ValueError("Business module not found")

        effective_source_testcase_id = source_testcase_id if source_testcase_id is not None else existing.get("source_testcase_id")
        version_number = existing["current_version"] + 1
        cursor.execute(
            """
            UPDATE ReusableBusinessModules
            SET project_id = ?, module_name = ?, description = ?, status = ?, default_dataset_id = ?, source_testcase_id = ?, current_version = ?, updated_at = SYSUTCDATETIME()
            WHERE id = ?
            """,
            (project_id, name, description, status or existing["status"], default_dataset_id, effective_source_testcase_id, version_number, business_module_id),
        )
        cursor.execute("DELETE FROM ReusableBusinessModuleSteps WHERE business_module_id = ?", (business_module_id,))
        change_type = "updated"

    for index, step in enumerate(steps, start=1):
        page_name = (step.get("page_name") or "").strip() or None
        object_name = (step.get("object_name") or "").strip() or None
        step_description = (step.get("step_description") or step.get("test_step_description") or "").strip()
        action_type = (step.get("action_type") or "CLICK").strip() or "CLICK"
        value_template = step.get("value_template")
        xpath_snapshot = step.get("xpath_snapshot") or step.get("xpath") or ""
        source_object_id = None

        if page_name and object_name:
            object_query = "SELECT TOP 1 id, xpath FROM pages WHERE page_name = ? AND object_name = ?"
            object_params: list[Any] = [page_name, object_name]
            if not is_admin:
                object_query += " AND owner_email = ?"
                object_params.append(actor_email)
            cursor.execute(object_query, object_params)
            object_row = cursor.fetchone()
            if object_row:
                source_object_id = object_row.id
                xpath_snapshot = object_row.xpath or xpath_snapshot

        cursor.execute(
            """
            INSERT INTO ReusableBusinessModuleSteps (
                business_module_id, step_order, step_description, page_name, object_name, action_type, xpath_snapshot, value_template, source_object_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (business_module_id, index, step_description, page_name, object_name, action_type, xpath_snapshot, value_template, source_object_id),
        )

    module_detail = _fetch_owned_business_module(
        conn,
        business_module_id=business_module_id,
        actor_email=actor_email,
        is_admin=is_admin,
        include_steps=True,
    )
    _record_asset_version(
        conn,
        asset_type="business_module",
        asset_id=business_module_id,
        asset_name=name,
        version_number=version_number,
        change_type=change_type,
        snapshot=module_detail,
        actor_email=actor_email,
    )

    impacted = []
    if change_type == "updated":
        impacted = sync_impacted_testcases_for_business_module(
            conn,
            business_module_id=business_module_id,
            actor_email=actor_email,
            is_admin=is_admin,
        )

    conn.commit()
    module_detail["impacted_testcases"] = impacted
    return module_detail


def delete_dataset(
    conn,
    *,
    dataset_id: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    ensure_reusable_design_schema(conn)
    dataset = _fetch_owned_dataset(conn, dataset_id=dataset_id, actor_email=actor_email, is_admin=is_admin)
    if not dataset:
        raise ValueError("Dataset not found")

    impacted_testcases = _fetch_impacted_testcases_for_dataset(
        conn,
        dataset_id=dataset_id,
        actor_email=actor_email,
        is_admin=is_admin,
    )

    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM ReusableBusinessModules WHERE default_dataset_id = ?", (dataset_id,))
    detached_default_module_count = int(cursor.fetchone()[0] or 0)

    version_number = int(dataset.get("current_version") or 0) + 1
    _record_asset_version(
        conn,
        asset_type="dataset",
        asset_id=dataset_id,
        asset_name=dataset["dataset_name"],
        version_number=version_number,
        change_type="deleted",
        snapshot=dataset,
        actor_email=actor_email,
    )

    removed_composition_item_count = _delete_composition_items_for_dataset(
        conn,
        dataset_id=dataset_id,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    cursor.execute(
        """
        UPDATE ReusableBusinessModules
        SET default_dataset_id = NULL, updated_at = SYSUTCDATETIME()
        WHERE default_dataset_id = ?
        """,
        (dataset_id,),
    )
    cursor.execute("DELETE FROM DesignDatasets WHERE id = ?", (dataset_id,))

    impacted = _resync_testcases(conn, testcases=impacted_testcases)
    conn.commit()

    return {
        "deleted": True,
        "dataset": dataset,
        "detached_default_module_count": detached_default_module_count,
        "removed_composition_item_count": removed_composition_item_count,
        "impacted_testcases": impacted,
        "test_steps_resynced": True,
    }


def delete_business_module(
    conn,
    *,
    business_module_id: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    ensure_reusable_design_schema(conn)
    module_detail = _fetch_owned_business_module(
        conn,
        business_module_id=business_module_id,
        actor_email=actor_email,
        is_admin=is_admin,
        include_steps=True,
    )
    if not module_detail:
        raise ValueError("Business module not found")

    impacted_testcases = _fetch_impacted_testcases_for_business_modules(
        conn,
        business_module_ids=[business_module_id],
        actor_email=actor_email,
        is_admin=is_admin,
    )
    source_testcase_id = _infer_source_testcase_id_for_module(
        conn,
        module_detail=module_detail,
        actor_email=actor_email,
        is_admin=is_admin,
    )

    cursor = conn.cursor()
    version_number = int(module_detail.get("current_version") or 0) + 1
    _record_asset_version(
        conn,
        asset_type="business_module",
        asset_id=business_module_id,
        asset_name=module_detail["module_name"],
        version_number=version_number,
        change_type="deleted",
        snapshot=module_detail,
        actor_email=actor_email,
    )

    cursor.execute("DELETE FROM TestCaseCompositionItems WHERE business_module_id = ?", (business_module_id,))
    cursor.execute("DELETE FROM ReusableBusinessModules WHERE id = ?", (business_module_id,))

    resync_targets = [testcase for testcase in impacted_testcases if testcase["id"] != source_testcase_id]
    preserved_testcases = [testcase for testcase in impacted_testcases if testcase["id"] == source_testcase_id]
    impacted = _resync_testcases(conn, testcases=resync_targets)
    conn.commit()

    return {
        "deleted": True,
        "business_module": module_detail,
        "impacted_testcases": impacted,
        "preserved_source_testcases": [
            {
                "testcase_id": testcase["id"],
                "testcase_name": testcase["name"],
            }
            for testcase in preserved_testcases
        ],
        "source_testcase_id": source_testcase_id,
        "test_steps_resynced": True,
    }


def create_business_module_from_testcase(
    conn,
    *,
    testcase_id: int,
    actor_email: str,
    is_admin: bool,
    name: str,
    description: str | None,
    status: str = "active",
    parameterize_values: bool = True,
    create_seed_dataset: bool = True,
) -> dict[str, Any]:
    testcase = _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email, is_admin=is_admin)
    if not testcase:
        raise ValueError("Test case not found")

    raw_steps = _fetch_testcase_raw_steps(conn, testcase)
    if not raw_steps:
        raise ValueError("The selected test case has no raw steps to promote")

    existing_keys: set[str] = set()
    seed_dataset: dict[str, Any] = {}
    promoted_steps = []

    for step in raw_steps:
        value_template = step["values"]
        if parameterize_values and str(step["values"] or "").strip():
            dataset_key = derive_dataset_key(step["element_name"] or f"step_{step['step_no']}", step["step_no"], existing_keys)
            seed_dataset[dataset_key] = step["values"]
            value_template = f"{{{{{dataset_key}}}}}"

        promoted_steps.append(
            {
                "page_name": step["page"],
                "object_name": step["element_name"],
                "action_type": step["action_type"],
                "step_description": step["test_step_description"],
                "value_template": value_template,
                "xpath_snapshot": step["xpath"],
            }
        )

    default_dataset = None
    default_dataset_id = None
    if create_seed_dataset and seed_dataset:
        default_dataset_name = f"{name} Defaults"
        existing_dataset = _fetch_owned_dataset_by_name(
            conn,
            name=default_dataset_name,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        default_dataset = create_or_update_dataset(
            conn,
            actor_email=actor_email,
            is_admin=is_admin,
            dataset_id=existing_dataset["id"] if existing_dataset else None,
            project_id=testcase["project_id"],
            name=default_dataset_name,
            description=f"Seed data promoted from test case {testcase['name']}",
            data_payload=seed_dataset,
        )
        default_dataset_id = default_dataset["id"]

    module_detail = create_or_update_business_module(
        conn,
        actor_email=actor_email,
        is_admin=is_admin,
        business_module_id=None,
        project_id=testcase["project_id"],
        name=name,
        description=description or f"Promoted from test case {testcase['name']}",
        steps=promoted_steps,
        status=status,
        default_dataset_id=default_dataset_id,
        source_testcase_id=testcase["id"],
    )

    return {
        "business_module": module_detail,
        "default_dataset": default_dataset,
        "source_testcase": {
            "id": testcase["id"],
            "name": testcase["name"],
            "testcase_id": testcase["testcase_id"],
        },
    }


def get_testcase_composition(
    conn,
    *,
    testcase_id: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    testcase = _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email, is_admin=is_admin)
    if not testcase:
        raise ValueError("Test case not found")

    composition = _fetch_testcase_composition_record(conn, testcase_id=testcase_id)
    items = _fetch_testcase_composition_items(conn, testcase_id=testcase_id)
    compiled_steps = _compile_testcase_composition(conn, items=items)

    return {
        "testcase": testcase,
        "composition": composition,
        "items": items,
        "compiled_steps": compiled_steps,
    }


def get_testcase_execution_dataset_summary(
    conn,
    *,
    testcase_id: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    testcase = _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email, is_admin=is_admin)
    if not testcase:
        raise ValueError("Test case not found")

    items = _fetch_testcase_composition_items(conn, testcase_id=testcase_id)
    selected_row_index = 0
    if not items:
        return {
            "found": False,
            "testcase": testcase,
            "datasetName": "",
            "datasetNames": [],
            "datasets": [],
            "dataSets": 0,
            "businessModules": [],
            "selectedRowIndex": selected_row_index,
        }

    cursor = conn.cursor()
    datasets_by_id: dict[int, dict[str, Any]] = {}
    module_names: list[str] = []
    module_steps_by_id: dict[int, list[dict[str, Any]]] = {}

    for module_id in sorted({item.get("business_module_id") for item in items if item.get("business_module_id")}):
        cursor.execute(
            """
            SELECT id, step_order, step_description, page_name, object_name, action_type, xpath_snapshot, value_template, source_object_id
            FROM ReusableBusinessModuleSteps
            WHERE business_module_id = ?
            ORDER BY step_order
            """,
            (module_id,),
        )
        module_steps_by_id[module_id] = [
            {
                "id": row.id,
                "step_order": row.step_order,
                "step_description": row.step_description,
                "page_name": row.page_name,
                "object_name": row.object_name,
                "action_type": row.action_type,
                "xpath_snapshot": row.xpath_snapshot,
                "value_template": row.value_template,
                "source_object_id": row.source_object_id,
            }
            for row in cursor.fetchall()
        ]

    for item in items:
        binding = normalize_json_payload(item.get("binding_json"))
        if isinstance(binding, dict) and binding.get("row_index") not in (None, ""):
            try:
                selected_row_index = max(0, int(binding.get("row_index")))
            except (TypeError, ValueError):
                selected_row_index = 0

        module_name = (item.get("business_module_name") or "").strip()
        if module_name and module_name not in module_names:
            module_names.append(module_name)

        dataset_id = item.get("effective_dataset_id")
        if not dataset_id or dataset_id in datasets_by_id:
            continue

        cursor.execute("SELECT dataset_name, data_json FROM DesignDatasets WHERE id = ?", (dataset_id,))
        row = cursor.fetchone()
        if not row:
            continue

        module_steps = module_steps_by_id.get(item.get("business_module_id"), [])
        row_count = count_dataset_records_for_module(row.data_json, module_steps)
        datasets_by_id[int(dataset_id)] = {
            "id": int(dataset_id),
            "dataset_name": row.dataset_name,
            "row_count": row_count,
        }

    datasets = list(datasets_by_id.values())
    total_sets = max((dataset["row_count"] for dataset in datasets), default=0)
    if total_sets > 0:
        selected_row_index = min(selected_row_index, total_sets - 1)
    else:
        selected_row_index = 0
    dataset_names = [dataset["dataset_name"] for dataset in datasets]
    if len(dataset_names) == 1:
        dataset_name = dataset_names[0]
    elif len(dataset_names) > 1:
        dataset_name = f"{dataset_names[0]} +{len(dataset_names) - 1} more"
    else:
        dataset_name = ""

    return {
        "found": bool(datasets),
        "testcase": testcase,
        "datasetName": dataset_name,
        "datasetNames": dataset_names,
        "datasets": datasets,
        "dataSets": total_sets,
        "businessModules": module_names,
        "selectedRowIndex": selected_row_index,
    }


def compile_testcase_dataset_iteration(
    conn,
    *,
    testcase_id: int,
    row_index: int,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> dict[str, Any]:
    testcase = (
        _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email or "", is_admin=is_admin)
        if actor_email is not None
        else _fetch_testcase_info_unscoped(conn, testcase_id=testcase_id)
    )
    if not testcase:
        raise ValueError("Test case not found")

    items = _fetch_testcase_composition_items(conn, testcase_id=testcase_id)
    if not items:
        return {
            "found": False,
            "testcase": testcase,
            "items": [],
            "compiled_steps": [],
        }

    normalized_row_index = max(0, int(row_index or 0))
    execution_items: list[dict[str, Any]] = []
    for item in items:
        binding = normalize_json_payload(item.get("binding_json"))
        if not isinstance(binding, dict):
            binding = {}
        binding = {**binding, "row_index": normalized_row_index}
        execution_items.append(
            {
                **item,
                "binding_json": binding,
            }
        )

    compiled_steps = _compile_testcase_composition(conn, items=execution_items)
    return {
        "found": bool(compiled_steps),
        "testcase": testcase,
        "items": execution_items,
        "compiled_steps": compiled_steps,
    }


def compile_testcase_composition_for_execution(
    conn,
    *,
    testcase_id: int,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> dict[str, Any]:
    """Compile stored reusable-design composition without writing to raw test steps.

    This allows execution to treat compositions as a first-class source.
    """

    testcase = (
        _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email or "", is_admin=is_admin)
        if actor_email is not None
        else _fetch_testcase_info_unscoped(conn, testcase_id=testcase_id)
    )
    if not testcase:
        raise ValueError("Test case not found")

    items = _fetch_testcase_composition_items(conn, testcase_id=testcase_id)
    if not items:
        return {
            "found": False,
            "testcase": testcase,
            "items": [],
            "compiled_steps": [],
        }

    compiled_steps = _compile_testcase_composition(conn, items=items)
    return {
        "found": bool(compiled_steps),
        "testcase": testcase,
        "items": items,
        "compiled_steps": compiled_steps,
    }


def save_testcase_composition(
    conn,
    *,
    testcase_id: int,
    items: list[dict[str, Any]],
    actor_email: str,
    is_admin: bool,
    sync_to_test_steps: bool = True,
) -> dict[str, Any]:
    testcase = _fetch_testcase_info(conn, testcase_id=testcase_id, actor_email=actor_email, is_admin=is_admin)
    if not testcase:
        raise ValueError("Test case not found")

    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()
    composition_record = _fetch_testcase_composition_record(conn, testcase_id=testcase_id)

    if not items and not composition_record:
        raise ValueError("At least one business module is required in the composition")

    for item in items:
        business_module_id = int(item["business_module_id"])
        module = _fetch_owned_business_module(
            conn,
            business_module_id=business_module_id,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        if not module:
            raise ValueError(f"Business module {business_module_id} not found")
        if str(module.get("status") or "").strip().lower() == "deprecated":
            raise ValueError(f'Business module "{module["module_name"]}" is deprecated and cannot be added to new compositions')

        dataset_id = item.get("dataset_id")
        if dataset_id not in ("", None):
            dataset = _fetch_owned_dataset(
                conn,
                dataset_id=int(dataset_id),
                actor_email=actor_email,
                is_admin=is_admin,
            )
            if not dataset:
                raise ValueError(f"Dataset {dataset_id} not found")

    if composition_record:
        composition_id = composition_record["id"]
        version_number = composition_record["current_version"] + 1
        cursor.execute(
            "UPDATE TestCaseCompositions SET current_version = ?, updated_at = SYSUTCDATETIME() WHERE id = ?",
            (version_number, composition_id),
        )
        cursor.execute("DELETE FROM TestCaseCompositionItems WHERE composition_id = ?", (composition_id,))
        change_type = "updated"
    else:
        composition_id = _insert_and_get_id(
            cursor,
            """
            INSERT INTO TestCaseCompositions (testcase_id, owner_email, current_version, generated_steps_count)
            OUTPUT INSERTED.id
            VALUES (?, ?, 1, 0)
            """,
            (testcase_id, actor_email),
            entity_name="test case composition",
        )
        version_number = 1
        change_type = "created"

    for index, item in enumerate(items, start=1):
        business_module_id = int(item["business_module_id"])
        dataset_id = item.get("dataset_id")
        if dataset_id in ("", None):
            dataset_id = None
        binding_json = json.dumps(normalize_json_payload(item.get("binding_json")))
        cursor.execute(
            """
            INSERT INTO TestCaseCompositionItems (composition_id, business_module_id, dataset_id, sequence_no, binding_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (composition_id, business_module_id, dataset_id, index, binding_json),
        )

    items_with_metadata = _fetch_testcase_composition_items(conn, testcase_id=testcase_id)
    compiled_steps = _compile_testcase_composition(conn, items=items_with_metadata)

    sync_summary = None
    if sync_to_test_steps:
        sync_summary = _sync_compiled_steps_to_testcase(conn, testcase=testcase, compiled_steps=compiled_steps)
        cursor.execute(
            """
            UPDATE TestCaseCompositions
            SET generated_steps_count = ?, updated_at = SYSUTCDATETIME(), last_synced_at = SYSUTCDATETIME()
            WHERE id = ?
            """,
            (len(compiled_steps), composition_id),
        )
    else:
        cursor.execute(
            "UPDATE TestCaseCompositions SET generated_steps_count = ?, updated_at = SYSUTCDATETIME() WHERE id = ?",
            (len(compiled_steps), composition_id),
        )

    composition_payload = {
        "id": composition_id,
        "testcase_id": testcase_id,
        "current_version": version_number,
        "generated_steps_count": len(compiled_steps),
        "items": items_with_metadata,
        "testcase": testcase,
    }
    _record_asset_version(
        conn,
        asset_type="testcase_composition",
        asset_id=testcase_id,
        asset_name=testcase["name"],
        version_number=version_number,
        change_type=change_type,
        snapshot=composition_payload,
        actor_email=actor_email,
    )

    conn.commit()
    return {
        "composition": composition_payload,
        "compiled_steps": compiled_steps,
        "sync_summary": sync_summary,
    }


def compute_asset_impact(
    conn,
    *,
    asset_type: str,
    actor_email: str,
    is_admin: bool,
    asset_id: int | None = None,
    page_name: str | None = None,
    object_name: str | None = None,
) -> dict[str, Any]:
    ensure_reusable_design_schema(conn)
    if asset_type == "business_module":
        if asset_id is None:
            raise ValueError("asset_id is required for business module impact analysis")
        impacted_testcases = _fetch_impacted_testcases_for_business_modules(
            conn,
            business_module_ids=[asset_id],
            actor_email=actor_email,
            is_admin=is_admin,
        )
        return {
            "asset_type": asset_type,
            "asset_id": asset_id,
            "impacted_testcases": impacted_testcases,
            "summary": {
                "business_module_count": 1,
                "testcase_count": len(impacted_testcases),
            },
        }

    if asset_type == "dataset":
        if asset_id is None:
            raise ValueError("asset_id is required for dataset impact analysis")
        impacted_testcases = _fetch_impacted_testcases_for_dataset(
            conn,
            dataset_id=asset_id,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        return {
            "asset_type": asset_type,
            "asset_id": asset_id,
            "impacted_testcases": impacted_testcases,
            "summary": {
                "dataset_count": 1,
                "testcase_count": len(impacted_testcases),
            },
        }

    if asset_type != "governed_object":
        raise ValueError(f"Unsupported asset_type: {asset_type}")

    object_ref = (
        _fetch_governed_object_by_id(conn, object_id=asset_id, actor_email=actor_email, is_admin=is_admin)
        if asset_id is not None
        else _fetch_governed_object_by_name(conn, page_name=page_name, object_name=object_name, actor_email=actor_email, is_admin=is_admin)
    )
    if not object_ref:
        raise ValueError("Governed object not found")

    impacted_modules = _fetch_impacted_business_modules_for_object(
        conn,
        object_ref=object_ref,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    impacted_testcases = _fetch_impacted_testcases_for_object(
        conn,
        object_ref=object_ref,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    manual_testcases = _scan_manual_testcase_impacts_for_object(
        conn,
        object_ref=object_ref,
        actor_email=actor_email,
        is_admin=is_admin,
    )

    return {
        "asset_type": asset_type,
        "asset_id": object_ref["id"],
        "object": object_ref,
        "impacted_business_modules": impacted_modules,
        "impacted_testcases": impacted_testcases,
        "manual_testcases": manual_testcases,
        "summary": {
            "business_module_count": len(impacted_modules),
            "composed_testcase_count": len(impacted_testcases),
            "manual_testcase_count": len(manual_testcases),
        },
    }


def record_governed_object_version(
    conn,
    *,
    object_id: int,
    actor_email: str,
    is_admin: bool,
    change_type: str,
) -> None:
    object_ref = _fetch_governed_object_by_id(conn, object_id=object_id, actor_email=actor_email, is_admin=is_admin)
    if not object_ref:
        return

    _record_asset_version(
        conn,
        asset_type="governed_object",
        asset_id=object_id,
        asset_name=f"{object_ref['page_name']}.{object_ref['object_name']}",
        version_number=_next_asset_version(conn, asset_type="governed_object", asset_id=object_id),
        change_type=change_type,
        snapshot=object_ref,
        actor_email=actor_email,
    )


def sync_impacted_testcases_for_governed_objects(
    conn,
    *,
    page_name: str,
    object_names: list[str],
    actor_email: str,
    is_admin: bool,
) -> list[dict[str, Any]]:
    impacted_testcases: dict[int, dict[str, Any]] = {}
    for name in object_names:
        object_ref = _fetch_governed_object_by_name(
            conn,
            page_name=page_name,
            object_name=name,
            actor_email=actor_email,
            is_admin=is_admin,
        )
        if not object_ref:
            continue
        for testcase in _fetch_impacted_testcases_for_object(conn, object_ref=object_ref, actor_email=actor_email, is_admin=is_admin):
            impacted_testcases[testcase["id"]] = testcase

    return _resync_testcases(conn, testcases=list(impacted_testcases.values()))


def sync_impacted_testcases_for_business_module(
    conn,
    *,
    business_module_id: int,
    actor_email: str,
    is_admin: bool,
) -> list[dict[str, Any]]:
    impacted_testcases = _fetch_impacted_testcases_for_business_modules(
        conn,
        business_module_ids=[business_module_id],
        actor_email=actor_email,
        is_admin=is_admin,
    )
    return _resync_testcases(conn, testcases=impacted_testcases)


def sync_impacted_testcases_for_dataset(
    conn,
    *,
    dataset_id: int,
    actor_email: str,
    is_admin: bool,
) -> list[dict[str, Any]]:
    impacted_testcases = _fetch_impacted_testcases_for_dataset(
        conn,
        dataset_id=dataset_id,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    return _resync_testcases(conn, testcases=impacted_testcases)


def _resync_testcases(conn, *, testcases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    synced: list[dict[str, Any]] = []
    cursor = conn.cursor()

    for testcase in testcases:
        items = _fetch_testcase_composition_items(conn, testcase_id=testcase["id"])
        compiled_steps = _compile_testcase_composition(conn, items=items) if items else []
        summary = _sync_compiled_steps_to_testcase(conn, testcase=testcase, compiled_steps=compiled_steps)

        composition_record = _fetch_testcase_composition_record(conn, testcase_id=testcase["id"])
        if composition_record:
            cursor.execute(
                """
                UPDATE TestCaseCompositions
                SET generated_steps_count = ?, updated_at = SYSUTCDATETIME(), last_synced_at = SYSUTCDATETIME()
                WHERE id = ?
                """,
                (len(compiled_steps), composition_record["id"]),
            )

        summary["testcase_id"] = testcase["id"]
        summary["testcase_name"] = testcase["name"]
        summary["generated_steps_count"] = len(compiled_steps)
        synced.append(summary)

    return synced


def _refresh_composition_metadata_without_sync(conn, *, testcases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    refreshed: list[dict[str, Any]] = []
    cursor = conn.cursor()

    for testcase in testcases:
        items = _fetch_testcase_composition_items(conn, testcase_id=testcase["id"])
        compiled_steps = _compile_testcase_composition(conn, items=items) if items else []
        composition_record = _fetch_testcase_composition_record(conn, testcase_id=testcase["id"])

        if composition_record:
            cursor.execute(
                """
                UPDATE TestCaseCompositions
                SET generated_steps_count = ?, updated_at = SYSUTCDATETIME()
                WHERE id = ?
                """,
                (len(compiled_steps), composition_record["id"]),
            )

        refreshed.append(
            {
                "testcase_id": testcase["id"],
                "testcase_name": testcase["name"],
                "generated_steps_count": len(compiled_steps),
                "remaining_module_count": len(items),
                "test_steps_untouched": True,
            }
        )

    return refreshed


def _delete_composition_items_for_dataset(
    conn,
    *,
    dataset_id: int,
    actor_email: str,
    is_admin: bool,
) -> int:
    cursor = conn.cursor()
    query = """
        SELECT item.id
        FROM TestCaseCompositionItems item
        INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
        INNER JOIN TestCases tc ON tc.id = composition.testcase_id
        INNER JOIN ReusableBusinessModules business_module ON business_module.id = item.business_module_id
        WHERE (item.dataset_id = ? OR (item.dataset_id IS NULL AND business_module.default_dataset_id = ?))
    """
    params: list[Any] = [dataset_id, dataset_id]
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)

    cursor.execute(query, params)
    item_ids = [int(row[0]) for row in cursor.fetchall()]
    if not item_ids:
        return 0

    placeholders = ", ".join("?" for _ in item_ids)
    cursor.execute(f"DELETE FROM TestCaseCompositionItems WHERE id IN ({placeholders})", item_ids)
    return len(item_ids)


def _fetch_owned_dataset(conn, *, dataset_id: int, actor_email: str, is_admin: bool) -> dict[str, Any] | None:
    cursor = conn.cursor()
    query = """
        SELECT id, project_id, dataset_name, description, status, current_version, data_json, schema_json, created_at, updated_at
        FROM DesignDatasets
        WHERE id = ?
    """
    params: list[Any] = [dataset_id]
    if not is_admin:
        query += " AND owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "id": row.id,
        "project_id": row.project_id,
        "dataset_name": row.dataset_name,
        "description": row.description,
        "status": row.status,
        "current_version": row.current_version,
        "data": normalize_json_payload(row.data_json),
        "schema": normalize_json_payload(row.schema_json),
        "created_at": format_timestamp(row.created_at),
        "updated_at": format_timestamp(row.updated_at),
    }


def _fetch_owned_dataset_by_name(conn, *, name: str, actor_email: str, is_admin: bool) -> dict[str, Any] | None:
    cursor = conn.cursor()
    query = "SELECT TOP 1 id FROM DesignDatasets WHERE dataset_name = ?"
    params: list[Any] = [name]
    if not is_admin:
        query += " AND owner_email = ?"
        params.append(actor_email)

    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None

    return _fetch_owned_dataset(conn, dataset_id=row.id, actor_email=actor_email, is_admin=is_admin)


def _fetch_owned_business_module(
    conn,
    *,
    business_module_id: int,
    actor_email: str,
    is_admin: bool,
    include_steps: bool = False,
) -> dict[str, Any] | None:
    cursor = conn.cursor()
    query = """
        SELECT
            module.id,
            module.project_id,
            module.module_name,
            module.description,
            module.status,
            module.default_dataset_id,
            module.source_testcase_id,
            dataset.dataset_name AS default_dataset_name,
            source_tc.name AS source_testcase_name,
            module.current_version,
            module.created_at,
            module.updated_at
        FROM ReusableBusinessModules module
        LEFT JOIN DesignDatasets dataset ON dataset.id = module.default_dataset_id
        LEFT JOIN TestCases source_tc ON source_tc.id = module.source_testcase_id
        WHERE module.id = ?
    """
    params: list[Any] = [business_module_id]
    if not is_admin:
        query += " AND module.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None

    result = {
        "id": row.id,
        "project_id": row.project_id,
        "module_name": row.module_name,
        "description": row.description,
        "status": row.status,
        "default_dataset_id": row.default_dataset_id,
        "source_testcase_id": row.source_testcase_id,
        "default_dataset_name": row.default_dataset_name,
        "source_testcase_name": row.source_testcase_name,
        "current_version": row.current_version,
        "created_at": format_timestamp(row.created_at),
        "updated_at": format_timestamp(row.updated_at),
    }

    if include_steps:
        cursor.execute(
            """
            SELECT id, step_order, step_description, page_name, object_name, action_type, xpath_snapshot, value_template, source_object_id
            FROM ReusableBusinessModuleSteps
            WHERE business_module_id = ?
            ORDER BY step_order
            """,
            (business_module_id,),
        )
        result["steps"] = [
            {
                "id": step.id,
                "step_order": step.step_order,
                "step_description": step.step_description,
                "page_name": step.page_name,
                "object_name": step.object_name,
                "action_type": step.action_type,
                "xpath_snapshot": step.xpath_snapshot,
                "value_template": step.value_template,
                "source_object_id": step.source_object_id,
            }
            for step in cursor.fetchall()
        ]

    return result


def _infer_source_testcase_id_for_module(
    conn,
    *,
    module_detail: dict[str, Any],
    actor_email: str,
    is_admin: bool,
) -> int | None:
    source_testcase_id = module_detail.get("source_testcase_id")
    if source_testcase_id:
        try:
            return int(source_testcase_id)
        except (TypeError, ValueError):
            return None

    description = (module_detail.get("description") or "").strip()
    match = re.match(r"^Promoted from test case (.+)$", description)
    if not match:
        return None

    testcase_name = (match.group(1) or "").strip()
    if not testcase_name:
        return None

    cursor = conn.cursor()
    query = """
        SELECT TOP 1 tc.id
        FROM TestCases tc
        LEFT JOIN Modules module_ref ON module_ref.id = tc.module_id
        WHERE tc.name = ?
          AND (COALESCE(tc.project_id, module_ref.project_id) = ? OR ? IS NULL)
    """
    params: list[Any] = [testcase_name, module_detail.get("project_id"), module_detail.get("project_id")]
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)
    query += " ORDER BY tc.id DESC"
    cursor.execute(query, params)
    row = cursor.fetchone()
    return int(row[0]) if row else None


def _fetch_testcase_info(conn, *, testcase_id: int, actor_email: str, is_admin: bool) -> dict[str, Any] | None:
    cursor = conn.cursor()
    query = """
        SELECT
            tc.id,
            tc.name,
            tc.testcase_id,
            tc.project_id,
            tc.module_id,
            COALESCE(project_direct.name, project_from_module.name, 'Unknown') AS project_name,
            COALESCE(module.module_name, 'Unknown') AS module_name
        FROM TestCases tc
        LEFT JOIN Modules module ON module.id = tc.module_id
        LEFT JOIN Projects project_direct ON project_direct.id = tc.project_id
        LEFT JOIN Projects project_from_module ON project_from_module.id = module.project_id
        WHERE tc.id = ?
    """
    params: list[Any] = [testcase_id]
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "id": row.id,
        "name": row.name,
        "testcase_id": row.testcase_id,
        "project_id": row.project_id,
        "module_id": row.module_id,
        "project_name": row.project_name,
        "module_name": row.module_name,
    }


def _fetch_testcase_info_unscoped(conn, *, testcase_id: int) -> dict[str, Any] | None:
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT
            tc.id,
            tc.name,
            tc.testcase_id,
            tc.project_id,
            tc.module_id,
            COALESCE(project_direct.name, project_from_module.name, 'Unknown') AS project_name,
            COALESCE(module.module_name, 'Unknown') AS module_name
        FROM TestCases tc
        LEFT JOIN Modules module ON module.id = tc.module_id
        LEFT JOIN Projects project_direct ON project_direct.id = tc.project_id
        LEFT JOIN Projects project_from_module ON project_from_module.id = module.project_id
        WHERE tc.id = ?
        """,
        (testcase_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None

    return {
        "id": row.id,
        "name": row.name,
        "testcase_id": row.testcase_id,
        "project_id": row.project_id,
        "module_id": row.module_id,
        "project_name": row.project_name,
        "module_name": row.module_name,
    }


def _fetch_testcase_raw_steps(conn, testcase: dict[str, Any]) -> list[dict[str, Any]]:
    cursor = conn.cursor()
    table_name = generate_unique_table_name(testcase["project_name"], testcase["module_name"], testcase["name"])
    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name = ? AND xtype = 'U'", (table_name,))
    if cursor.fetchone()[0] == 0:
        return []

    cursor.execute(
        f"SELECT id, tc_id, step_no, test_step_description, element_name, action_type, xpath, [values], page FROM [{table_name}] ORDER BY step_no"
    )
    return [
        {
            "id": row.id,
            "tc_id": row.tc_id,
            "step_no": row.step_no,
            "test_step_description": row.test_step_description,
            "element_name": row.element_name,
            "action_type": row.action_type,
            "xpath": row.xpath,
            "values": row.values,
            "page": row.page,
        }
        for row in cursor.fetchall()
    ]


def _fetch_testcase_composition_record(conn, *, testcase_id: int) -> dict[str, Any] | None:
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, testcase_id, source_mode, current_version, generated_steps_count, created_at, updated_at, last_synced_at
        FROM TestCaseCompositions
        WHERE testcase_id = ?
        """,
        (testcase_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "id": row.id,
        "testcase_id": row.testcase_id,
        "source_mode": row.source_mode,
        "current_version": row.current_version,
        "generated_steps_count": row.generated_steps_count,
        "created_at": format_timestamp(row.created_at),
        "updated_at": format_timestamp(row.updated_at),
        "last_synced_at": format_timestamp(row.last_synced_at),
    }


def _fetch_testcase_composition_items(conn, *, testcase_id: int) -> list[dict[str, Any]]:
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT
            item.id,
            item.composition_id,
            item.business_module_id,
            item.dataset_id,
            item.sequence_no,
            item.binding_json,
            module.module_name,
            module.default_dataset_id,
            default_dataset.dataset_name AS default_dataset_name,
            explicit_dataset.dataset_name AS explicit_dataset_name
        FROM TestCaseCompositions composition
        INNER JOIN TestCaseCompositionItems item ON item.composition_id = composition.id
        INNER JOIN ReusableBusinessModules module ON module.id = item.business_module_id
        LEFT JOIN DesignDatasets default_dataset ON default_dataset.id = module.default_dataset_id
        LEFT JOIN DesignDatasets explicit_dataset ON explicit_dataset.id = item.dataset_id
        WHERE composition.testcase_id = ?
        ORDER BY item.sequence_no
        """,
        (testcase_id,),
    )
    items = []
    for row in cursor.fetchall():
        items.append(
            {
                "id": row.id,
                "composition_id": row.composition_id,
                "business_module_id": row.business_module_id,
                "dataset_id": row.dataset_id,
                "sequence_no": row.sequence_no,
                "binding_json": normalize_json_payload(row.binding_json),
                "business_module_name": row.module_name,
                "default_dataset_id": row.default_dataset_id,
                "default_dataset_name": row.default_dataset_name,
                "effective_dataset_id": row.dataset_id or row.default_dataset_id,
                "effective_dataset_name": row.explicit_dataset_name or row.default_dataset_name,
            }
        )
    return items


def _compile_testcase_composition(conn, *, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return []

    cursor = conn.cursor()
    module_ids = sorted({item["business_module_id"] for item in items})
    dataset_ids = sorted({item["effective_dataset_id"] for item in items if item.get("effective_dataset_id")})

    module_steps_by_id: dict[int, list[dict[str, Any]]] = {}
    for module_id in module_ids:
        cursor.execute(
            """
            SELECT id, step_order, step_description, page_name, object_name, action_type, xpath_snapshot, value_template, source_object_id
            FROM ReusableBusinessModuleSteps
            WHERE business_module_id = ?
            ORDER BY step_order
            """,
            (module_id,),
        )
        module_steps_by_id[module_id] = [
            {
                "id": row.id,
                "step_order": row.step_order,
                "step_description": row.step_description,
                "page_name": row.page_name,
                "object_name": row.object_name,
                "action_type": row.action_type,
                "xpath_snapshot": row.xpath_snapshot,
                "value_template": row.value_template,
                "source_object_id": row.source_object_id,
            }
            for row in cursor.fetchall()
        ]

    dataset_payloads: dict[int, Any] = {}
    for dataset_id in dataset_ids:
        cursor.execute("SELECT data_json FROM DesignDatasets WHERE id = ?", (dataset_id,))
        row = cursor.fetchone()
        if row:
            dataset_payloads[dataset_id] = row.data_json

    object_cache: dict[tuple[Any, Any, Any], dict[str, Any] | None] = {}

    def resolve_object(module_step: dict[str, Any]) -> dict[str, Any] | None:
        cache_key = (
            module_step.get("source_object_id"),
            module_step.get("page_name"),
            module_step.get("object_name"),
        )
        if cache_key in object_cache:
            return object_cache[cache_key]

        resolved = None
        if module_step.get("source_object_id"):
            cursor.execute("SELECT TOP 1 id, page_name, object_name, xpath FROM pages WHERE id = ?", (module_step["source_object_id"],))
            row = cursor.fetchone()
            if row:
                resolved = {
                    "id": row.id,
                    "page_name": row.page_name,
                    "object_name": row.object_name,
                    "xpath": row.xpath,
                }
        elif module_step.get("page_name") and module_step.get("object_name"):
            cursor.execute(
                """
                SELECT TOP 1 id, page_name, object_name, xpath
                FROM pages
                WHERE page_name = ? AND object_name = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (module_step["page_name"], module_step["object_name"]),
            )
            row = cursor.fetchone()
            if row:
                resolved = {
                    "id": row.id,
                    "page_name": row.page_name,
                    "object_name": row.object_name,
                    "xpath": row.xpath,
                }

        object_cache[cache_key] = resolved
        return resolved

    return build_compiled_steps(
        composition_items=items,
        module_steps_by_id=module_steps_by_id,
        dataset_payloads=dataset_payloads,
        resolve_object=resolve_object,
    )


def _sync_compiled_steps_to_testcase(conn, *, testcase: dict[str, Any], compiled_steps: list[dict[str, Any]]) -> dict[str, Any]:
    cursor = conn.cursor()
    table_name = generate_unique_table_name(testcase["project_name"], testcase["module_name"], testcase["name"])
    cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name = ? AND xtype = 'U'", (table_name,))
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            f"""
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
            """
        )
    else:
        cursor.execute(
            f"""
            IF NOT EXISTS (
                SELECT * FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = ? AND COLUMN_NAME = 'page'
            )
            BEGIN
                ALTER TABLE [{table_name}] ADD page NVARCHAR(MAX) NULL
            END
            """,
            (table_name,),
        )

    cursor.execute(f"DELETE FROM [{table_name}]")
    proper_tc_id = testcase["testcase_id"] or testcase["name"]

    for index, step in enumerate(compiled_steps, start=1):
        cursor.execute(
            f"""
            INSERT INTO [{table_name}] (tc_id, step_no, test_step_description, element_name, action_type, xpath, [values], page)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                proper_tc_id,
                index,
                step.get("test_step_description") or "",
                step.get("element_name") or "",
                step.get("action_type") or "CLICK",
                step.get("xpath") or "",
                step.get("values") or "",
                step.get("page") or None,
            ),
        )

    return {
        "table_name": table_name,
        "compiled_step_count": len(compiled_steps),
    }


def _fetch_governed_object_by_id(conn, *, object_id: int, actor_email: str, is_admin: bool) -> dict[str, Any] | None:
    cursor = conn.cursor()
    query = "SELECT TOP 1 id, page_name, object_name, xpath, created_at, updated_at FROM pages WHERE id = ?"
    params: list[Any] = [object_id]
    if not is_admin:
        query += " AND owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "id": row.id,
        "page_name": row.page_name,
        "object_name": row.object_name,
        "xpath": row.xpath,
        "created_at": format_timestamp(row.created_at),
        "updated_at": format_timestamp(row.updated_at),
    }


def _fetch_governed_object_by_name(conn, *, page_name: str | None, object_name: str | None, actor_email: str, is_admin: bool) -> dict[str, Any] | None:
    if not page_name or not object_name:
        return None
    cursor = conn.cursor()
    query = """
        SELECT TOP 1 id, page_name, object_name, xpath, created_at, updated_at
        FROM pages
        WHERE page_name = ? AND object_name = ?
        ORDER BY updated_at DESC, id DESC
    """
    params: list[Any] = [page_name, object_name]
    if not is_admin:
        query = """
            SELECT TOP 1 id, page_name, object_name, xpath, created_at, updated_at
            FROM pages
            WHERE page_name = ? AND object_name = ? AND owner_email = ?
            ORDER BY updated_at DESC, id DESC
        """
        params.append(actor_email)
    cursor.execute(query, params)
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "id": row.id,
        "page_name": row.page_name,
        "object_name": row.object_name,
        "xpath": row.xpath,
        "created_at": format_timestamp(row.created_at),
        "updated_at": format_timestamp(row.updated_at),
    }


def _fetch_impacted_business_modules_for_object(conn, *, object_ref: dict[str, Any], actor_email: str, is_admin: bool) -> list[dict[str, Any]]:
    cursor = conn.cursor()
    query = """
        SELECT DISTINCT module.id, module.module_name, module.current_version
        FROM ReusableBusinessModuleSteps step_ref
        INNER JOIN ReusableBusinessModules module ON module.id = step_ref.business_module_id
        WHERE (step_ref.source_object_id = ? OR (step_ref.page_name = ? AND step_ref.object_name = ?))
    """
    params: list[Any] = [object_ref["id"], object_ref["page_name"], object_ref["object_name"]]
    if not is_admin:
        query += " AND module.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    return [
        {
            "id": row.id,
            "module_name": row.module_name,
            "current_version": row.current_version,
        }
        for row in cursor.fetchall()
    ]


def _fetch_impacted_testcases_for_object(conn, *, object_ref: dict[str, Any], actor_email: str, is_admin: bool) -> list[dict[str, Any]]:
    impacted_modules = _fetch_impacted_business_modules_for_object(
        conn,
        object_ref=object_ref,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    module_ids = [module["id"] for module in impacted_modules]
    if not module_ids:
        return []
    return _fetch_impacted_testcases_for_business_modules(
        conn,
        business_module_ids=module_ids,
        actor_email=actor_email,
        is_admin=is_admin,
    )


def _fetch_impacted_testcases_for_business_modules(conn, *, business_module_ids: list[int], actor_email: str, is_admin: bool) -> list[dict[str, Any]]:
    if not business_module_ids:
        return []
    cursor = conn.cursor()
    placeholders = ", ".join("?" for _ in business_module_ids)
    query = f"""
        SELECT DISTINCT
            tc.id,
            tc.name,
            tc.testcase_id,
            COALESCE(project_direct.name, project_from_module.name, 'Unknown') AS project_name,
            COALESCE(module.module_name, 'Unknown') AS module_name
        FROM TestCaseCompositionItems item
        INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
        INNER JOIN TestCases tc ON tc.id = composition.testcase_id
        LEFT JOIN Modules module ON module.id = tc.module_id
        LEFT JOIN Projects project_direct ON project_direct.id = tc.project_id
        LEFT JOIN Projects project_from_module ON project_from_module.id = module.project_id
        WHERE item.business_module_id IN ({placeholders})
    """
    params: list[Any] = list(business_module_ids)
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    return [
        {
            "id": row.id,
            "name": row.name,
            "testcase_id": row.testcase_id,
            "project_name": row.project_name,
            "module_name": row.module_name,
        }
        for row in cursor.fetchall()
    ]


def _fetch_impacted_testcases_for_dataset(conn, *, dataset_id: int, actor_email: str, is_admin: bool) -> list[dict[str, Any]]:
    cursor = conn.cursor()
    query = """
        SELECT DISTINCT
            tc.id,
            tc.name,
            tc.testcase_id,
            COALESCE(project_direct.name, project_from_module.name, 'Unknown') AS project_name,
            COALESCE(module_ref.module_name, 'Unknown') AS module_name
        FROM TestCaseCompositionItems item
        INNER JOIN TestCaseCompositions composition ON composition.id = item.composition_id
        INNER JOIN TestCases tc ON tc.id = composition.testcase_id
        INNER JOIN ReusableBusinessModules business_module ON business_module.id = item.business_module_id
        LEFT JOIN Modules module_ref ON module_ref.id = tc.module_id
        LEFT JOIN Projects project_direct ON project_direct.id = tc.project_id
        LEFT JOIN Projects project_from_module ON project_from_module.id = module_ref.project_id
        WHERE (item.dataset_id = ? OR (item.dataset_id IS NULL AND business_module.default_dataset_id = ?))
    """
    params: list[Any] = [dataset_id, dataset_id]
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)
    return [
        {
            "id": row.id,
            "name": row.name,
            "testcase_id": row.testcase_id,
            "project_name": row.project_name,
            "module_name": row.module_name,
        }
        for row in cursor.fetchall()
    ]


def _scan_manual_testcase_impacts_for_object(conn, *, object_ref: dict[str, Any], actor_email: str, is_admin: bool) -> list[dict[str, Any]]:
    cursor = conn.cursor()
    query = """
        SELECT
            tc.id,
            tc.name,
            tc.testcase_id,
            COALESCE(project_direct.name, project_from_module.name, 'Unknown') AS project_name,
            COALESCE(module.module_name, 'Unknown') AS module_name
        FROM TestCases tc
        LEFT JOIN Modules module ON module.id = tc.module_id
        LEFT JOIN Projects project_direct ON project_direct.id = tc.project_id
        LEFT JOIN Projects project_from_module ON project_from_module.id = module.project_id
        WHERE 1 = 1
    """
    params: list[Any] = []
    if not is_admin:
        query += " AND tc.owner_email = ?"
        params.append(actor_email)
    cursor.execute(query, params)

    impacted = []
    for row in cursor.fetchall():
        table_name = generate_unique_table_name(row.project_name, row.module_name, row.name)
        try:
            cursor.execute("SELECT COUNT(*) FROM sysobjects WHERE name = ? AND xtype = 'U'", (table_name,))
            if cursor.fetchone()[0] == 0:
                continue
            cursor.execute(f"SELECT COUNT(*) FROM [{table_name}] WHERE element_name = ?", (object_ref["object_name"],))
            count = cursor.fetchone()[0]
            if count:
                impacted.append(
                    {
                        "id": row.id,
                        "name": row.name,
                        "testcase_id": row.testcase_id,
                        "project_name": row.project_name,
                        "module_name": row.module_name,
                        "affected_step_count": count,
                    }
                )
        except Exception:
            continue

    return impacted


def _next_asset_version(conn, *, asset_type: str, asset_id: int) -> int:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT ISNULL(MAX(version_number), 0) FROM CatalogAssetVersions WHERE asset_type = ? AND asset_id = ?",
        (asset_type, asset_id),
    )
    return int(cursor.fetchone()[0] or 0) + 1


def _record_asset_version(
    conn,
    *,
    asset_type: str,
    asset_id: int,
    asset_name: str | None,
    version_number: int,
    change_type: str,
    snapshot: Any,
    actor_email: str,
) -> None:
    if asset_id is None:
        raise ValueError(f"asset_id is required to record {asset_type} version history")

    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO CatalogAssetVersions (asset_type, asset_id, asset_name, version_number, change_type, snapshot_json, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (asset_type, asset_id, asset_name, version_number, change_type, json.dumps(snapshot), actor_email),
    )


# ---------------------------------------------------------------------------
# Phase 2 additions: Version diffs, restore, module governance, governed
# object rules, dataset environment overrides, actionable impact analysis
# ---------------------------------------------------------------------------


def diff_json_snapshots(old_snapshot: Any, new_snapshot: Any) -> dict[str, Any]:
    """Compute a human-readable diff between two version snapshots."""
    old = old_snapshot if isinstance(old_snapshot, dict) else {}
    new = new_snapshot if isinstance(new_snapshot, dict) else {}

    all_keys = sorted(set(list(old.keys()) + list(new.keys())))
    added: dict[str, Any] = {}
    removed: dict[str, Any] = {}
    changed: dict[str, dict[str, Any]] = {}
    unchanged: list[str] = []

    for key in all_keys:
        if key not in old:
            added[key] = new[key]
        elif key not in new:
            removed[key] = old[key]
        elif json.dumps(old[key], sort_keys=True, default=str) != json.dumps(new[key], sort_keys=True, default=str):
            changed[key] = {"old": old[key], "new": new[key]}
        else:
            unchanged.append(key)

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
        "has_changes": bool(added or removed or changed),
    }


def get_version_diff(
    conn,
    *,
    asset_type: str,
    asset_id: int,
    from_version: int,
    to_version: int,
    actor_email: str | None = None,
    is_admin: bool = True,
) -> dict[str, Any]:
    """Return a structured diff between two specific version numbers."""
    ensure_reusable_design_schema(conn)
    _assert_asset_access(conn, asset_type=asset_type, asset_id=asset_id, actor_email=actor_email, is_admin=is_admin)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT version_number, change_type, snapshot_json, created_by, created_at
        FROM CatalogAssetVersions
        WHERE asset_type = ? AND asset_id = ? AND version_number IN (?, ?)
        ORDER BY version_number
        """,
        (asset_type, asset_id, from_version, to_version),
    )
    rows = cursor.fetchall()
    version_map = {row.version_number: row for row in rows}

    from_row = version_map.get(from_version)
    to_row = version_map.get(to_version)

    if not from_row and not to_row:
        raise ValueError(f"Neither version {from_version} nor {to_version} found")

    old_snapshot = normalize_json_payload(from_row.snapshot_json) if from_row else {}
    new_snapshot = normalize_json_payload(to_row.snapshot_json) if to_row else {}

    diff = diff_json_snapshots(old_snapshot, new_snapshot)
    return {
        "asset_type": asset_type,
        "asset_id": asset_id,
        "from_version": from_version,
        "to_version": to_version,
        "from_change_type": from_row.change_type if from_row else None,
        "to_change_type": to_row.change_type if to_row else None,
        "from_created_by": from_row.created_by if from_row else None,
        "to_created_by": to_row.created_by if to_row else None,
        "from_created_at": format_timestamp(from_row.created_at) if from_row else None,
        "to_created_at": format_timestamp(to_row.created_at) if to_row else None,
        "diff": diff,
    }


def restore_asset_version(
    conn,
    *,
    asset_type: str,
    asset_id: int,
    target_version: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    """Restore an asset to a previous version's snapshot state."""
    ensure_reusable_design_schema(conn)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT snapshot_json, asset_name
        FROM CatalogAssetVersions
        WHERE asset_type = ? AND asset_id = ? AND version_number = ?
        """,
        (asset_type, asset_id, target_version),
    )
    row = cursor.fetchone()
    if not row:
        raise ValueError(f"Version {target_version} not found for {asset_type} {asset_id}")

    snapshot = normalize_json_payload(row.snapshot_json)

    if asset_type == "business_module":
        return _restore_business_module_version(
            conn,
            business_module_id=asset_id,
            snapshot=snapshot,
            target_version=target_version,
            actor_email=actor_email,
            is_admin=is_admin,
        )
    elif asset_type == "dataset":
        return _restore_dataset_version(
            conn,
            dataset_id=asset_id,
            snapshot=snapshot,
            target_version=target_version,
            actor_email=actor_email,
            is_admin=is_admin,
        )
    else:
        raise ValueError(f"Restore not supported for asset_type: {asset_type}")


def _restore_business_module_version(
    conn,
    *,
    business_module_id: int,
    snapshot: dict[str, Any],
    target_version: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    existing = _fetch_owned_business_module(
        conn,
        business_module_id=business_module_id,
        actor_email=actor_email,
        is_admin=is_admin,
    )
    if not existing:
        raise ValueError("Business module not found")

    steps = snapshot.get("steps") or []
    if not steps:
        raise ValueError("Snapshot contains no steps to restore")

    result = create_or_update_business_module(
        conn,
        actor_email=actor_email,
        is_admin=is_admin,
        business_module_id=business_module_id,
        project_id=snapshot.get("project_id") or existing.get("project_id"),
        name=snapshot.get("module_name") or existing["module_name"],
        description=snapshot.get("description") or existing.get("description"),
        steps=steps,
        status=snapshot.get("status") or existing.get("status") or "draft",
        default_dataset_id=snapshot.get("default_dataset_id") or existing.get("default_dataset_id"),
    )
    return {
        "restored": True,
        "restored_version": target_version,
        "business_module": result,
    }


def _restore_dataset_version(
    conn,
    *,
    dataset_id: int,
    snapshot: dict[str, Any],
    target_version: int,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    existing = _fetch_owned_dataset(conn, dataset_id=dataset_id, actor_email=actor_email, is_admin=is_admin)
    if not existing:
        raise ValueError("Dataset not found")

    data_payload = snapshot.get("data") or snapshot.get("preview") or {}
    result = create_or_update_dataset(
        conn,
        actor_email=actor_email,
        is_admin=is_admin,
        dataset_id=dataset_id,
        project_id=snapshot.get("project_id") or existing.get("project_id"),
        name=snapshot.get("dataset_name") or existing["dataset_name"],
        description=snapshot.get("description") or existing.get("description"),
        data_payload=data_payload,
        schema_payload=snapshot.get("schema"),
    )
    return {
        "restored": True,
        "restored_version": target_version,
        "dataset": result,
    }


# --- Module governance: status transitions with validation ---

def transition_module_status(
    conn,
    *,
    business_module_id: int,
    new_status: str,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    """Transition a business module through the governance lifecycle."""
    ensure_reusable_design_schema(conn)
    existing = _fetch_owned_business_module(
        conn,
        business_module_id=business_module_id,
        actor_email=actor_email,
        is_admin=is_admin,
        include_steps=True,
    )
    if not existing:
        raise ValueError("Business module not found")

    current_status = (existing.get("status") or "draft").strip().lower()
    new_status = (new_status or "").strip().lower()

    allowed = MODULE_STATUS_TRANSITIONS.get(current_status, [])
    if new_status not in allowed:
        raise ValueError(
            f'Cannot transition from "{current_status}" to "{new_status}". '
            f'Allowed transitions: {", ".join(allowed) or "none"}'
        )

    if not is_admin and new_status in {"active", "rejected", "deprecated"}:
        raise ValueError(f'Only an admin can transition a module to "{new_status}"')

    # Validation: must have steps to become active
    if new_status == "active" and not existing.get("steps"):
        raise ValueError("Cannot activate a module with no steps")

    cursor = conn.cursor()
    version_number = existing["current_version"] + 1
    cursor.execute(
        """
        UPDATE ReusableBusinessModules
        SET status = ?, current_version = ?, updated_at = SYSUTCDATETIME()
        WHERE id = ?
        """,
        (new_status, version_number, business_module_id),
    )

    updated = _fetch_owned_business_module(
        conn,
        business_module_id=business_module_id,
        actor_email=actor_email,
        is_admin=is_admin,
        include_steps=True,
    )
    _record_asset_version(
        conn,
        asset_type="business_module",
        asset_id=business_module_id,
        asset_name=existing["module_name"],
        version_number=version_number,
        change_type=f"status_{new_status}",
        snapshot=updated,
        actor_email=actor_email,
    )
    conn.commit()

    return {
        "business_module_id": business_module_id,
        "previous_status": current_status,
        "new_status": new_status,
        "version": version_number,
        "business_module": updated,
    }


# --- Governed object duplicate detection & stale locator warnings ---

def check_governed_object_duplicates(
    conn,
    *,
    page_name: str,
    object_name: str,
    xpath: str,
    actor_email: str,
    is_admin: bool,
    exclude_id: int | None = None,
) -> dict[str, Any]:
    """Detect duplicate / near-duplicate governed objects."""
    cursor = conn.cursor()
    warnings: list[str] = []
    duplicates: list[dict[str, Any]] = []

    # Exact name match
    name_query = "SELECT id, page_name, object_name, xpath FROM pages WHERE page_name = ? AND object_name = ?"
    name_params: list[Any] = [page_name, object_name]
    if exclude_id is not None:
        name_query += " AND id != ?"
        name_params.append(exclude_id)
    if not is_admin:
        name_query += " AND owner_email = ?"
        name_params.append(actor_email)
    cursor.execute(name_query, name_params)
    for row in cursor.fetchall():
        duplicates.append({
            "id": row.id,
            "page_name": row.page_name,
            "object_name": row.object_name,
            "xpath": row.xpath,
            "match_type": "exact_name",
        })

    # Same xpath on same page (different name)
    xpath_query = "SELECT id, page_name, object_name, xpath FROM pages WHERE page_name = ? AND xpath = ? AND object_name != ?"
    xpath_params: list[Any] = [page_name, xpath, object_name]
    if exclude_id is not None:
        xpath_query += " AND id != ?"
        xpath_params.append(exclude_id)
    if not is_admin:
        xpath_query += " AND owner_email = ?"
        xpath_params.append(actor_email)
    cursor.execute(xpath_query, xpath_params)
    for row in cursor.fetchall():
        duplicates.append({
            "id": row.id,
            "page_name": row.page_name,
            "object_name": row.object_name,
            "xpath": row.xpath,
            "match_type": "same_xpath",
        })

    if duplicates:
        name_dupes = [d for d in duplicates if d["match_type"] == "exact_name"]
        xpath_dupes = [d for d in duplicates if d["match_type"] == "same_xpath"]
        if name_dupes:
            warnings.append(f"An object named '{object_name}' already exists on page '{page_name}'.")
        if xpath_dupes:
            warnings.append(f"The same XPath is already mapped to {len(xpath_dupes)} other object(s) on this page.")

    return {
        "has_duplicates": bool(duplicates),
        "duplicates": duplicates,
        "warnings": warnings,
    }


def detect_stale_locators(
    conn,
    *,
    actor_email: str,
    is_admin: bool,
    page_name: str | None = None,
    threshold_days: int = STALE_LOCATOR_THRESHOLD_DAYS,
) -> list[dict[str, Any]]:
    """Return governed objects whose locators have not been updated recently."""
    cursor = conn.cursor()
    query = """
        SELECT
            p.id, p.page_name, p.object_name, p.xpath, p.updated_at,
            DATEDIFF(DAY, p.updated_at, SYSUTCDATETIME()) AS days_since_update,
            ISNULL(module_usage.module_count, 0) AS module_usage_count
        FROM pages p
        LEFT JOIN (
            SELECT source_object_id, COUNT(DISTINCT business_module_id) AS module_count
            FROM ReusableBusinessModuleSteps
            WHERE source_object_id IS NOT NULL
            GROUP BY source_object_id
        ) module_usage ON module_usage.source_object_id = p.id
        WHERE DATEDIFF(DAY, p.updated_at, SYSUTCDATETIME()) >= ?
    """
    params: list[Any] = [threshold_days]
    if not is_admin:
        query += " AND p.owner_email = ?"
        params.append(actor_email)
    if page_name:
        query += " AND p.page_name = ?"
        params.append(page_name)
    query += " ORDER BY days_since_update DESC"
    cursor.execute(query, params)

    return [
        {
            "id": row.id,
            "page_name": row.page_name,
            "object_name": row.object_name,
            "xpath": row.xpath,
            "updated_at": format_timestamp(row.updated_at),
            "days_since_update": row.days_since_update,
            "module_usage_count": row.module_usage_count,
            "warning": f"Locator not updated in {row.days_since_update} days"
            + (f" (used in {row.module_usage_count} modules)" if row.module_usage_count else ""),
        }
        for row in cursor.fetchall()
    ]


# --- Dataset environment binding & multi-row preview ---

def preview_dataset_execution(
    conn,
    *,
    dataset_id: int,
    row_index: int | None = None,
    environment_overrides: dict[str, Any] | None = None,
    actor_email: str,
    is_admin: bool,
) -> dict[str, Any]:
    """Preview how a dataset will resolve at execution time for a given row + environment."""
    dataset = _fetch_owned_dataset(conn, dataset_id=dataset_id, actor_email=actor_email, is_admin=is_admin)
    if not dataset:
        raise ValueError("Dataset not found")

    payload = normalize_json_payload(dataset["data"])
    total_rows = count_dataset_records(payload)

    effective_row_index = max(0, min(int(row_index or 0), max(total_rows - 1, 0)))

    binding: dict[str, Any] = {"row_index": effective_row_index}
    if environment_overrides:
        binding["overrides"] = environment_overrides

    resolved_record = select_dataset_record(payload, binding)

    all_rows: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for idx, item in enumerate(payload):
            row_binding = {"row_index": idx}
            if environment_overrides:
                row_binding["overrides"] = environment_overrides
            all_rows.append(select_dataset_record(payload, row_binding))
    elif isinstance(payload, dict) and payload:
        row_binding_single: dict[str, Any] = {"row_index": 0}
        if environment_overrides:
            row_binding_single["overrides"] = environment_overrides
        all_rows.append(select_dataset_record(payload, row_binding_single))

    return {
        "dataset_id": dataset_id,
        "dataset_name": dataset["dataset_name"],
        "total_rows": total_rows,
        "selected_row_index": effective_row_index,
        "resolved_record": resolved_record,
        "all_rows": all_rows,
        "environment_overrides_applied": bool(environment_overrides),
        "field_names": sorted(resolved_record.keys()) if isinstance(resolved_record, dict) else [],
    }


# --- Actionable impact analysis: sync/regenerate impacted tests ---

def apply_impact_sync(
    conn,
    *,
    asset_type: str,
    asset_id: int,
    actor_email: str,
    is_admin: bool,
    testcase_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Take action on impacted testcases: regenerate/sync their compiled steps."""
    ensure_reusable_design_schema(conn)

    if asset_type == "business_module":
        all_impacted = _fetch_impacted_testcases_for_business_modules(
            conn, business_module_ids=[asset_id], actor_email=actor_email, is_admin=is_admin,
        )
    elif asset_type == "dataset":
        all_impacted = _fetch_impacted_testcases_for_dataset(
            conn, dataset_id=asset_id, actor_email=actor_email, is_admin=is_admin,
        )
    elif asset_type == "governed_object":
        object_ref = _fetch_governed_object_by_id(conn, object_id=asset_id, actor_email=actor_email, is_admin=is_admin)
        if not object_ref:
            raise ValueError("Governed object not found")
        all_impacted = _fetch_impacted_testcases_for_object(
            conn, object_ref=object_ref, actor_email=actor_email, is_admin=is_admin,
        )
    else:
        raise ValueError(f"Unsupported asset_type: {asset_type}")

    if testcase_ids:
        target_ids = set(testcase_ids)
        targets = [tc for tc in all_impacted if tc["id"] in target_ids]
    else:
        targets = all_impacted

    synced = _resync_testcases(conn, testcases=targets)
    conn.commit()

    return {
        "asset_type": asset_type,
        "asset_id": asset_id,
        "total_impacted": len(all_impacted),
        "synced_count": len(synced),
        "synced_testcases": synced,
    }
