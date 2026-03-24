from __future__ import annotations

from catalog.design_service import (
    _insert_and_get_id,
    _record_asset_version,
    build_compiled_steps,
    count_dataset_records,
    delete_business_module,
    delete_dataset,
    derive_dataset_key,
    get_testcase_execution_dataset_summary,
    render_template_value,
    save_testcase_composition,
    select_dataset_record,
)


def test_render_template_value_replaces_known_placeholders():
    rendered = render_template_value("Type {{username}} / {{password}}", {"username": "alice", "password": "secret"})
    assert rendered == "Type alice / secret"


def test_select_dataset_record_uses_requested_row_and_overrides():
    record = select_dataset_record(
        [
            {"username": "alice", "env": "qa"},
            {"username": "bob", "env": "prod"},
        ],
        {"row_index": 1, "overrides": {"env": "stage"}},
    )

    assert record == {"username": "bob", "env": "stage"}


def test_derive_dataset_key_avoids_duplicates():
    existing: set[str] = set()
    first = derive_dataset_key("User Name", 1, existing)
    second = derive_dataset_key("User Name", 2, existing)

    assert first == "user_name"
    assert second == "user_name_2"


def test_build_compiled_steps_prefers_current_governed_object_xpath():
    compiled = build_compiled_steps(
        composition_items=[
            {
                "business_module_id": 11,
                "business_module_name": "Login",
                "effective_dataset_id": 7,
                "effective_dataset_name": "QA Data",
                "binding_json": {"row_index": 0},
            }
        ],
        module_steps_by_id={
            11: [
                {
                    "step_order": 1,
                    "step_description": "Enter {{username}}",
                    "page_name": "Login Page",
                    "object_name": "username_input",
                    "action_type": "TYPE",
                    "xpath_snapshot": "//legacy",
                    "value_template": "{{username}}",
                }
            ]
        },
        dataset_payloads={7: {"username": "alice"}},
        resolve_object=lambda _: {
            "page_name": "Login Page",
            "object_name": "username_input",
            "xpath": "//fresh",
        },
    )

    assert len(compiled) == 1
    assert compiled[0]["xpath"] == "//fresh"
    assert compiled[0]["values"] == "alice"
    assert compiled[0]["test_step_description"] == "Enter alice"


class _FakeCursor:
    def __init__(self, return_value):
        self.return_value = return_value
        self.executed: list[tuple[str, tuple]] = []

    def execute(self, sql, params):
        self.executed.append((sql, params))
        return self

    def fetchone(self):
        return [self.return_value]


def test_insert_and_get_id_returns_int_from_insert_output():
    cursor = _FakeCursor(42)

    inserted_id = _insert_and_get_id(
        cursor,
        "INSERT INTO Example OUTPUT INSERTED.id VALUES (?)",
        ("value",),
        entity_name="example",
    )

    assert inserted_id == 42
    assert "OUTPUT INSERTED.id" in cursor.executed[0][0]


def test_record_asset_version_requires_asset_id():
    try:
        _record_asset_version(
            None,
            asset_type="business_module",
            asset_id=None,
            asset_name="Search Flights",
            version_number=1,
            change_type="created",
            snapshot={},
            actor_email="qa@example.com",
        )
    except ValueError as error:
        assert str(error) == "asset_id is required to record business_module version history"
    else:
        raise AssertionError("Expected ValueError when asset_id is missing")


def test_count_dataset_records_supports_object_and_array_payloads():
    assert count_dataset_records({"username": "alice"}) == 1
    assert count_dataset_records([{"username": "alice"}, {"username": "bob"}]) == 2
    assert count_dataset_records([]) == 0


def test_get_testcase_execution_dataset_summary_returns_selected_row_index(monkeypatch):
    class _DatasetSummaryCursor:
        def __init__(self):
            self.executed: list[tuple[str, tuple]] = []
            self.rows = [
                type(
                    "DatasetRow",
                    (),
                    {
                        "dataset_name": "Flight Search Data",
                        "data_json": [
                            {"from_city": "New Delhi"},
                            {"from_city": "Mumbai"},
                            {"from_city": "Chennai"},
                        ],
                    },
                )()
            ]

        def execute(self, sql, params):
            self.executed.append((sql, params))
            return self

        def fetchone(self):
            return self.rows.pop(0) if self.rows else None

    class _DatasetSummaryConnection:
        def __init__(self):
            self.cursor_instance = _DatasetSummaryCursor()

        def cursor(self):
            return self.cursor_instance

    conn = _DatasetSummaryConnection()

    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_info",
        lambda *args, **kwargs: {
            "id": 101,
            "name": "Search Flights",
            "testcase_id": "SearchFlights_TC001",
            "project_name": "Ixigo",
            "module_name": "Flights",
        },
    )
    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_composition_items",
        lambda *args, **kwargs: [
            {
                "business_module_name": "Search Flights",
                "effective_dataset_id": 7,
                "binding_json": {"row_index": 2},
            }
        ],
    )

    summary = get_testcase_execution_dataset_summary(
        conn,
        testcase_id=101,
        actor_email="qa@example.com",
        is_admin=False,
    )

    assert summary["found"] is True
    assert summary["datasetNames"] == ["Flight Search Data"]
    assert summary["dataSets"] == 3
    assert summary["selectedRowIndex"] == 2


class _RecordingCursor:
    def __init__(self):
        self.executed: list[tuple[str, tuple | None]] = []
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        return self


class _RecordingConnection:
    def __init__(self):
        self.cursor_instance = _RecordingCursor()
        self.commit_count = 0

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.commit_count += 1


def test_save_testcase_composition_allows_existing_composition_to_sync_empty_items(monkeypatch):
    conn = _RecordingConnection()
    recorded_versions: list[dict] = []

    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_info",
        lambda *args, **kwargs: {
            "id": 101,
            "name": "Search Flights",
            "testcase_id": "SearchFlights_TC001",
            "project_name": "Ixigo",
            "module_name": "Flights",
        },
    )
    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_composition_record",
        lambda *args, **kwargs: {"id": 77, "current_version": 3},
    )
    monkeypatch.setattr("catalog.design_service._fetch_testcase_composition_items", lambda *args, **kwargs: [])
    monkeypatch.setattr("catalog.design_service._compile_testcase_composition", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        "catalog.design_service._sync_compiled_steps_to_testcase",
        lambda *args, **kwargs: {"table_name": "Ixigo_Flights_Search_Flights", "compiled_step_count": 0},
    )
    monkeypatch.setattr(
        "catalog.design_service._record_asset_version",
        lambda conn, **kwargs: recorded_versions.append(kwargs),
    )

    response = save_testcase_composition(
        conn,
        testcase_id=101,
        items=[],
        actor_email="qa@example.com",
        is_admin=False,
        sync_to_test_steps=True,
    )

    assert response["compiled_steps"] == []
    assert response["sync_summary"]["compiled_step_count"] == 0
    assert any("DELETE FROM TestCaseCompositionItems" in sql for sql, _ in conn.cursor_instance.executed)
    assert recorded_versions[0]["snapshot"]["items"] == []
    assert conn.commit_count == 1


def test_delete_dataset_resyncs_impacted_testcases_after_removing_composition_bindings(monkeypatch):
    conn = _RecordingConnection()

    class _DatasetCountCursor(_RecordingCursor):
        def __init__(self):
            super().__init__()
            self.fetchone_values = [(2,)]

        def fetchone(self):
            return self.fetchone_values.pop(0) if self.fetchone_values else (0,)

    conn.cursor_instance = _DatasetCountCursor()

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_dataset",
        lambda *args, **kwargs: {
            "id": 8,
            "dataset_name": "Flight Search Data",
            "current_version": 2,
        },
    )
    monkeypatch.setattr(
        "catalog.design_service._fetch_impacted_testcases_for_dataset",
        lambda *args, **kwargs: [{"id": 101, "name": "Search Flights", "project_name": "Ixigo", "module_name": "Flights"}],
    )
    monkeypatch.setattr("catalog.design_service._record_asset_version", lambda *args, **kwargs: None)
    monkeypatch.setattr("catalog.design_service._delete_composition_items_for_dataset", lambda *args, **kwargs: 3)
    monkeypatch.setattr(
        "catalog.design_service._resync_testcases",
        lambda *args, **kwargs: [{"testcase_id": 101, "generated_steps_count": 0, "table_name": "Ixigo_Flights_Search_Flights"}],
    )

    result = delete_dataset(
        conn,
        dataset_id=8,
        actor_email="qa@example.com",
        is_admin=False,
    )

    assert result["deleted"] is True
    assert result["removed_composition_item_count"] == 3
    assert result["test_steps_resynced"] is True
    assert result["impacted_testcases"][0]["testcase_id"] == 101


def test_delete_business_module_resyncs_impacted_testcases_but_preserves_source_testcase(monkeypatch):
    conn = _RecordingConnection()

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_business_module",
        lambda *args, **kwargs: {
            "id": 12,
            "module_name": "Search Flights",
            "description": "Promoted from test case searchingfl",
            "current_version": 4,
            "source_testcase_id": 101,
            "project_id": 5,
            "steps": [],
        },
    )
    monkeypatch.setattr(
        "catalog.design_service._fetch_impacted_testcases_for_business_modules",
        lambda *args, **kwargs: [
            {"id": 101, "name": "searchingfl", "project_name": "Ixigo", "module_name": "Flights"},
            {"id": 202, "name": "searchingfl_copy", "project_name": "Ixigo", "module_name": "Flights"},
        ],
    )
    monkeypatch.setattr("catalog.design_service._record_asset_version", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "catalog.design_service._infer_source_testcase_id_for_module",
        lambda *args, **kwargs: 101,
    )

    resynced_payloads: list[list[dict]] = []

    def _record_resync(*args, **kwargs):
        testcases = kwargs["testcases"]
        resynced_payloads.append(testcases)
        return [{"testcase_id": testcase["id"]} for testcase in testcases]

    monkeypatch.setattr("catalog.design_service._resync_testcases", _record_resync)

    result = delete_business_module(
        conn,
        business_module_id=12,
        actor_email="qa@example.com",
        is_admin=False,
    )

    assert result["deleted"] is True
    assert result["test_steps_resynced"] is True
    assert result["source_testcase_id"] == 101
    assert result["preserved_source_testcases"] == [{"testcase_id": 101, "testcase_name": "searchingfl"}]
    assert resynced_payloads == [[{"id": 202, "name": "searchingfl_copy", "project_name": "Ixigo", "module_name": "Flights"}]]
