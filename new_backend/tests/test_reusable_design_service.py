from __future__ import annotations

from catalog.design_service import (
    MODULE_STATUS_TRANSITIONS,
    _insert_and_get_id,
    _record_asset_version,
    build_compiled_steps,
    check_governed_object_duplicates,
    count_dataset_records,
    count_dataset_records_for_module,
    delete_business_module,
    delete_dataset,
    derive_dataset_key,
    diff_json_snapshots,
    get_testcase_execution_dataset_summary,
    preview_dataset_execution,
    render_template_value,
    save_testcase_composition,
    select_dataset_record,
    select_dataset_record_for_module,
)


def test_render_template_value_replaces_known_placeholders():
    rendered = render_template_value("Type {{username}} / {{password}}", {"username": "alice", "password": "secret"})
    assert rendered == "Type alice / secret"


def test_render_template_value_matches_normalized_dataset_keys():
    rendered = render_template_value(
        "Adults {{adultcount}}, from {{From}}",
        {"adult_count": 2, "from": "BLR"},
    )
    assert rendered == "Adults 2, from BLR"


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


# ---------------------------------------------------------------------------
# Phase 2 tests: version diff, module governance, duplicate detection,
# dataset preview, actionable impact
# ---------------------------------------------------------------------------


def test_diff_json_snapshots_detects_added_removed_changed():
    old = {"name": "Login", "steps": 3, "status": "draft"}
    new = {"name": "Login", "steps": 5, "description": "new field"}

    diff = diff_json_snapshots(old, new)

    assert diff["has_changes"] is True
    assert "description" in diff["added"]
    assert "status" in diff["removed"]
    assert "steps" in diff["changed"]
    assert diff["changed"]["steps"] == {"old": 3, "new": 5}
    assert "name" in diff["unchanged"]


def test_diff_json_snapshots_no_changes():
    snapshot = {"name": "Login", "steps": 3}
    diff = diff_json_snapshots(snapshot, snapshot)
    assert diff["has_changes"] is False
    assert diff["added"] == {}
    assert diff["removed"] == {}
    assert diff["changed"] == {}


def test_module_status_transitions_defines_valid_lifecycle():
    assert "active" in MODULE_STATUS_TRANSITIONS["draft"]
    assert "deprecated" in MODULE_STATUS_TRANSITIONS["active"]
    assert "draft" in MODULE_STATUS_TRANSITIONS["deprecated"]
    # No unknown statuses leak in
    for status, allowed in MODULE_STATUS_TRANSITIONS.items():
        for target in allowed:
            assert target in MODULE_STATUS_TRANSITIONS, f"{target} not a valid status"


def test_select_dataset_record_with_environment_overrides():
    """Environment overrides should take precedence over row data."""
    record = select_dataset_record(
        [{"url": "https://qa.example.com", "user": "qa_user"}],
        {"row_index": 0, "overrides": {"url": "https://staging.example.com"}},
    )
    assert record["url"] == "https://staging.example.com"
    assert record["user"] == "qa_user"


def test_select_dataset_record_with_multiple_rows():
    """Selecting different row indices returns different data."""
    data = [
        {"city": "Delhi", "code": "DEL"},
        {"city": "Mumbai", "code": "BOM"},
        {"city": "Chennai", "code": "MAA"},
    ]
    assert select_dataset_record(data, {"row_index": 0})["city"] == "Delhi"
    assert select_dataset_record(data, {"row_index": 1})["city"] == "Mumbai"
    assert select_dataset_record(data, {"row_index": 2})["city"] == "Chennai"
    # Out of bounds clamps to last
    assert select_dataset_record(data, {"row_index": 99})["city"] == "Chennai"


def test_preview_dataset_execution_with_overrides(monkeypatch):
    """Preview should resolve row data + environment overrides."""
    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_dataset",
        lambda *args, **kwargs: {
            "id": 10,
            "dataset_name": "Env Data",
            "data": [
                {"url": "https://qa.example.com", "user": "qa_user"},
                {"url": "https://prod.example.com", "user": "prod_user"},
            ],
        },
    )

    result = preview_dataset_execution(
        None,
        dataset_id=10,
        row_index=1,
        environment_overrides={"url": "https://staging.example.com"},
        actor_email="qa@test.com",
        is_admin=True,
    )

    assert result["total_rows"] == 2
    assert result["selected_row_index"] == 1
    assert result["resolved_record"]["url"] == "https://staging.example.com"
    assert result["resolved_record"]["user"] == "prod_user"
    assert result["environment_overrides_applied"] is True
    assert len(result["all_rows"]) == 2
    # All rows should have the override applied
    assert result["all_rows"][0]["url"] == "https://staging.example.com"
    assert result["all_rows"][1]["url"] == "https://staging.example.com"


def test_build_compiled_steps_with_multiple_dataset_rows():
    """Ensure different row bindings produce different compiled values."""
    dataset_payload = [
        {"username": "alice"},
        {"username": "bob"},
    ]
    module_steps = [
        {
            "step_order": 1,
            "step_description": "Enter {{username}}",
            "page_name": "Login Page",
            "object_name": "username_input",
            "action_type": "TYPE",
            "xpath_snapshot": "//input",
            "value_template": "{{username}}",
        }
    ]

    # Row 0
    compiled_row0 = build_compiled_steps(
        composition_items=[{
            "business_module_id": 1,
            "business_module_name": "Login",
            "effective_dataset_id": 5,
            "binding_json": {"row_index": 0},
        }],
        module_steps_by_id={1: module_steps},
        dataset_payloads={5: dataset_payload},
        resolve_object=lambda _: None,
    )

    # Row 1
    compiled_row1 = build_compiled_steps(
        composition_items=[{
            "business_module_id": 1,
            "business_module_name": "Login",
            "effective_dataset_id": 5,
            "binding_json": {"row_index": 1},
        }],
        module_steps_by_id={1: module_steps},
        dataset_payloads={5: dataset_payload},
        resolve_object=lambda _: None,
    )

    assert compiled_row0[0]["values"] == "alice"
    assert compiled_row1[0]["values"] == "bob"


def test_column_oriented_excel_payload_maps_columns_to_full_step_contexts():
    dataset_payload = [
        {"https_www_ixigo_com_flights": "https://www.ixigo.com/flights", "https_www_ixigo_com_flights_2": "https://www.ixigo.com/flights"},
        {"https_www_ixigo_com_flights": "Mumbai", "https_www_ixigo_com_flights_2": "Delhi"},
        {"https_www_ixigo_com_flights": "Goa", "https_www_ixigo_com_flights_2": "Hyderabad"},
        {"https_www_ixigo_com_flights": "1", "https_www_ixigo_com_flights_2": "2"},
    ]
    module_steps = [
        {
            "step_order": 1,
            "step_description": "Open Browser",
            "page_name": "Ixigo",
            "object_name": "Browser",
            "action_type": "OPEN_BROWSER",
            "xpath_snapshot": "N/A",
            "value_template": "{{browser}}",
        },
        {
            "step_order": 2,
            "step_description": "Enter departure city",
            "page_name": "Ixigo",
            "object_name": "From",
            "action_type": "CLICK_AND_SELECT",
            "xpath_snapshot": "//from",
            "value_template": "{{from}}",
        },
        {
            "step_order": 3,
            "step_description": "Enter destination city",
            "page_name": "Ixigo",
            "object_name": "To",
            "action_type": "CLICK_AND_SELECT",
            "xpath_snapshot": "//to",
            "value_template": "{{to}}",
        },
        {
            "step_order": 4,
            "step_description": "Select number of adults",
            "page_name": "Ixigo",
            "object_name": "AdultCount",
            "action_type": "SELECT_COUNT",
            "xpath_snapshot": "//adults",
            "value_template": "{{adultcount}}",
        },
    ]

    assert count_dataset_records_for_module(dataset_payload, module_steps) == 2
    assert select_dataset_record_for_module(dataset_payload, {"row_index": 1}, module_steps) == {
        "browser": "https://www.ixigo.com/flights",
        "from": "Delhi",
        "to": "Hyderabad",
        "adultcount": "2",
    }

    compiled = build_compiled_steps(
        composition_items=[{
            "business_module_id": 1,
            "business_module_name": "Ixigo Flights",
            "effective_dataset_id": 5,
            "binding_json": {"row_index": 1},
        }],
        module_steps_by_id={1: module_steps},
        dataset_payloads={5: dataset_payload},
        resolve_object=lambda _: None,
    )

    assert [step["values"] for step in compiled] == [
        "https://www.ixigo.com/flights",
        "Delhi",
        "Hyderabad",
        "2",
    ]


def test_render_template_value_preserves_unmatched_placeholders():
    """Placeholders not in context should remain untouched."""
    rendered = render_template_value("Hello {{name}}, you live in {{city}}", {"name": "Alice"})
    assert rendered == "Hello Alice, you live in {{city}}"


def test_count_dataset_records_handles_edge_cases():
    assert count_dataset_records(None) == 0
    assert count_dataset_records("") == 0
    assert count_dataset_records({}) == 0
    # Non-JSON strings are parsed through normalize_json_payload which raises;
    # valid JSON strings that resolve to a non-empty dict/list are counted.
    assert count_dataset_records('{"key": "value"}') == 1
    assert count_dataset_records('[{"a": 1}, {"b": 2}, {"c": 3}]') == 3
    assert count_dataset_records([{"a": 1}, {"b": 2}, {"c": 3}]) == 3


def test_derive_dataset_key_handles_numeric_prefix():
    existing: set[str] = set()
    key = derive_dataset_key("123abc", 1, existing)
    assert key.startswith("step_")  # numeric prefix gets prefixed with step_
    assert key in existing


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


# ---------------------------------------------------------------------------
# Phase 2 tests: transition_module_status, get_version_diff,
# check_governed_object_duplicates, apply_impact_sync,
# compile_testcase_composition_for_execution
# ---------------------------------------------------------------------------


def test_transition_module_status_rejects_invalid_transition(monkeypatch):
    """Should raise ValueError for an unrecognised target status."""
    from catalog.design_service import transition_module_status

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_business_module",
        lambda *args, **kwargs: {
            "id": 5,
            "module_name": "Search Flights",
            "status": "active",
            "steps": [{"step_order": 1}],
            "current_version": 2,
        },
    )

    conn = _RecordingConnection()
    try:
        transition_module_status(
            conn,
            business_module_id=5,
            new_status="unknown_state",
            actor_email="qa@test.com",
            is_admin=True,
        )
    except ValueError as err:
        assert "Cannot transition" in str(err)
    else:
        raise AssertionError("Expected ValueError for invalid status transition")


def test_transition_module_status_rejects_activation_with_no_steps(monkeypatch):
    """Cannot activate a module that has no steps."""
    from catalog.design_service import transition_module_status

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_business_module",
        lambda *args, **kwargs: {
            "id": 6,
            "module_name": "Empty Module",
            "status": "draft",
            "steps": [],
            "current_version": 1,
        },
    )

    conn = _RecordingConnection()
    try:
        transition_module_status(
            conn,
            business_module_id=6,
            new_status="active",
            actor_email="qa@test.com",
            is_admin=True,
        )
    except ValueError as err:
        assert "no steps" in str(err).lower()
    else:
        raise AssertionError("Expected ValueError when activating module with no steps")


def test_transition_module_status_valid_transition_commits(monkeypatch):
    """A valid draft→deprecated transition should persist and commit."""
    from catalog.design_service import transition_module_status

    conn = _RecordingConnection()

    # transition_module_status calls _fetch_owned_business_module twice with
    # include_steps=True: once to validate current status, once to read the
    # result after the UPDATE. Use a counter to distinguish the two calls.
    _fetch_call_count = [0]

    def _stateful_fetch(*args, **kwargs):
        _fetch_call_count[0] += 1
        if _fetch_call_count[0] == 1:
            # First call: initial state before the transition
            return {
                "id": 7,
                "module_name": "Old Module",
                "status": "draft",
                "steps": [{"step_order": 1}],
                "current_version": 2,
            }
        # Subsequent calls: state after the update
        return {
            "id": 7,
            "module_name": "Old Module",
            "status": "deprecated",
            "steps": [{"step_order": 1}],
            "current_version": 3,
        }

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr("catalog.design_service._fetch_owned_business_module", _stateful_fetch)
    monkeypatch.setattr("catalog.design_service._record_asset_version", lambda *args, **kwargs: None)

    result = transition_module_status(
        conn,
        business_module_id=7,
        new_status="deprecated",
        actor_email="qa@test.com",
        is_admin=True,
    )

    assert result["previous_status"] == "draft"
    assert result["new_status"] == "deprecated"
    assert conn.commit_count == 1


def test_transition_module_status_supports_review_request(monkeypatch):
    from catalog.design_service import transition_module_status

    conn = _RecordingConnection()
    calls = [0]

    def _fetch(*args, **kwargs):
        calls[0] += 1
        return {
            "id": 8,
            "module_name": "Payment Module",
            "status": "draft" if calls[0] == 1 else "review_requested",
            "steps": [{"step_order": 1}],
            "current_version": 1 if calls[0] == 1 else 2,
        }

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr("catalog.design_service._fetch_owned_business_module", _fetch)
    monkeypatch.setattr("catalog.design_service._record_asset_version", lambda *args, **kwargs: None)

    result = transition_module_status(
        conn,
        business_module_id=8,
        new_status="review_requested",
        actor_email="qa@test.com",
        is_admin=False,
    )

    assert result["previous_status"] == "draft"
    assert result["new_status"] == "review_requested"
    assert conn.commit_count == 1


def test_transition_module_status_requires_admin_for_approval(monkeypatch):
    from catalog.design_service import transition_module_status

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_business_module",
        lambda *args, **kwargs: {
            "id": 9,
            "module_name": "Review Module",
            "status": "review_requested",
            "steps": [{"step_order": 1}],
            "current_version": 2,
        },
    )

    try:
        transition_module_status(
            _RecordingConnection(),
            business_module_id=9,
            new_status="active",
            actor_email="qa@test.com",
            is_admin=False,
        )
    except ValueError as err:
        assert "admin" in str(err).lower()
    else:
        raise AssertionError("Expected non-admin approval to be rejected")


def test_get_version_diff_detects_changed_fields_with_mock_cursor(monkeypatch):
    """get_version_diff should produce structured field-level diff."""
    from catalog.design_service import get_version_diff

    class _VersionCursor:
        def __init__(self):
            self._rows = [
                type("Row", (), {
                    "version_number": 1,
                    "change_type": "created",
                    "snapshot_json": '{"module_name":"Login","status":"draft","step_count":2}',
                    "created_by": "qa@test.com",
                    "created_at": None,
                })(),
                type("Row", (), {
                    "version_number": 2,
                    "change_type": "updated",
                    "snapshot_json": '{"module_name":"Login","status":"active","step_count":5}',
                    "created_by": "qa@test.com",
                    "created_at": None,
                })(),
            ]

        def execute(self, sql, params):
            return self

        def fetchall(self):
            return self._rows

    class _VersionConn:
        def cursor(self):
            return _VersionCursor()

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)

    result = get_version_diff(
        _VersionConn(),
        asset_type="business_module",
        asset_id=5,
        from_version=1,
        to_version=2,
    )

    assert result["from_version"] == 1
    assert result["to_version"] == 2
    assert result["diff"]["has_changes"] is True
    assert "status" in result["diff"]["changed"]
    assert result["diff"]["changed"]["status"]["old"] == "draft"
    assert result["diff"]["changed"]["status"]["new"] == "active"
    assert "step_count" in result["diff"]["changed"]
    assert "module_name" in result["diff"]["unchanged"]


def test_get_version_diff_raises_when_neither_version_found(monkeypatch):
    """Should raise ValueError when neither requested version exists."""
    from catalog.design_service import get_version_diff

    class _EmptyCursor:
        def execute(self, sql, params):
            return self

        def fetchall(self):
            return []

    class _EmptyConn:
        def cursor(self):
            return _EmptyCursor()

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)

    try:
        get_version_diff(_EmptyConn(), asset_type="business_module", asset_id=99, from_version=1, to_version=2)
    except ValueError as err:
        assert "not found" in str(err).lower() or "neither" in str(err).lower()
    else:
        raise AssertionError("Expected ValueError when versions are missing")


def test_get_asset_versions_requires_owned_asset_for_non_admin(monkeypatch):
    from catalog.design_service import get_asset_versions

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr("catalog.design_service._fetch_owned_business_module", lambda *args, **kwargs: None)

    try:
        get_asset_versions(
            _RecordingConnection(),
            asset_type="business_module",
            asset_id=44,
            actor_email="qa@test.com",
            is_admin=False,
        )
    except ValueError as err:
        assert "not found" in str(err).lower()
    else:
        raise AssertionError("Expected non-owned version history access to fail")


def test_check_governed_object_duplicates_finds_exact_name(monkeypatch):
    """Duplicate detector should report exact name matches."""
    from catalog.design_service import check_governed_object_duplicates

    class _DupCursor:
        def __init__(self):
            self._call = 0

        def execute(self, sql, params):
            self._call += 1
            return self

        def fetchall(self):
            if self._call == 1:
                return [
                    type("Row", (), {
                        "id": 99,
                        "page_name": "Login Page",
                        "object_name": "username_input",
                        "xpath": "//input[@id='user']",
                    })()
                ]
            return []

    class _DupConn:
        def cursor(self):
            return _DupCursor()

    result = check_governed_object_duplicates(
        _DupConn(),
        page_name="Login Page",
        object_name="username_input",
        xpath="//input[@id='username']",
        actor_email="qa@test.com",
        is_admin=True,
        exclude_id=None,
    )

    assert result["has_duplicates"] is True
    assert any(d["match_type"] == "exact_name" for d in result["duplicates"])
    assert len(result["warnings"]) > 0


def test_check_governed_object_duplicates_no_matches(monkeypatch):
    """Returns has_duplicates=False when no duplicates exist."""
    from catalog.design_service import check_governed_object_duplicates

    class _NoDupCursor:
        def execute(self, sql, params):
            return self

        def fetchall(self):
            return []

    class _NoDupConn:
        def cursor(self):
            return _NoDupCursor()

    result = check_governed_object_duplicates(
        _NoDupConn(),
        page_name="Search Page",
        object_name="origin_input",
        xpath="//input[@name='origin']",
        actor_email="qa@test.com",
        is_admin=True,
        exclude_id=None,
    )

    assert result["has_duplicates"] is False
    assert result["duplicates"] == []
    assert result["warnings"] == []


def test_apply_impact_sync_filters_to_selected_testcase_ids(monkeypatch):
    """apply_impact_sync with testcase_ids should only sync those specific tests."""
    from catalog.design_service import apply_impact_sync

    conn = _RecordingConnection()
    synced: list = []

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_impacted_testcases_for_business_modules",
        lambda *args, **kwargs: [
            {"id": 101, "name": "Login Test", "project_name": "Proj", "module_name": "Auth"},
            {"id": 202, "name": "Search Test", "project_name": "Proj", "module_name": "Search"},
            {"id": 303, "name": "Checkout Test", "project_name": "Proj", "module_name": "Cart"},
        ],
    )

    def _fake_resync(conn, testcases):
        synced.extend(testcases)
        return [{"testcase_id": tc["id"]} for tc in testcases]

    monkeypatch.setattr("catalog.design_service._resync_testcases", _fake_resync)

    result = apply_impact_sync(
        conn,
        asset_type="business_module",
        asset_id=10,
        actor_email="qa@test.com",
        is_admin=True,
        testcase_ids=[101, 303],
    )

    assert result["total_impacted"] == 3
    assert result["synced_count"] == 2
    assert {tc["id"] for tc in synced} == {101, 303}
    assert conn.commit_count == 1


def test_apply_impact_sync_syncs_all_when_no_ids_given(monkeypatch):
    """apply_impact_sync without testcase_ids should sync every impacted test."""
    from catalog.design_service import apply_impact_sync

    conn = _RecordingConnection()
    synced_ids: list = []

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_impacted_testcases_for_dataset",
        lambda *args, **kwargs: [
            {"id": 10, "name": "TC A", "project_name": "P", "module_name": "M"},
            {"id": 11, "name": "TC B", "project_name": "P", "module_name": "M"},
        ],
    )

    def _fake_resync(conn, testcases):
        synced_ids.extend(tc["id"] for tc in testcases)
        return [{"testcase_id": tc["id"]} for tc in testcases]

    monkeypatch.setattr("catalog.design_service._resync_testcases", _fake_resync)

    result = apply_impact_sync(
        conn,
        asset_type="dataset",
        asset_id=8,
        actor_email="qa@test.com",
        is_admin=True,
        testcase_ids=None,
    )

    assert result["synced_count"] == 2
    assert set(synced_ids) == {10, 11}


def test_apply_impact_sync_rejects_unsupported_asset_type(monkeypatch):
    """apply_impact_sync should raise ValueError for an unrecognised asset_type."""
    from catalog.design_service import apply_impact_sync

    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)

    try:
        apply_impact_sync(
            _RecordingConnection(),
            asset_type="unknown_type",
            asset_id=1,
            actor_email="qa@test.com",
            is_admin=True,
        )
    except ValueError as err:
        assert "unsupported" in str(err).lower()
    else:
        raise AssertionError("Expected ValueError for unsupported asset_type")


def test_compile_testcase_composition_for_execution_returns_not_found_when_no_items(monkeypatch):
    """Should return found=False when no composition items exist for the testcase."""
    from catalog.design_service import compile_testcase_composition_for_execution

    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_info_unscoped",
        lambda *args, **kwargs: {
            "id": 55,
            "name": "Empty Testcase",
            "testcase_id": "EMPTY001",
            "project_name": "Proj",
            "module_name": "Mod",
        },
    )
    monkeypatch.setattr("catalog.design_service._fetch_testcase_composition_items", lambda *args, **kwargs: [])

    result = compile_testcase_composition_for_execution(
        None,
        testcase_id=55,
        actor_email=None,
        is_admin=True,
    )

    assert result["found"] is False
    assert result["compiled_steps"] == []
    assert result["items"] == []


def test_compile_testcase_composition_for_execution_returns_compiled_steps(monkeypatch):
    """Should compile and return steps when a composition exists."""
    from catalog.design_service import compile_testcase_composition_for_execution

    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_info_unscoped",
        lambda *args, **kwargs: {
            "id": 60,
            "name": "Login Testcase",
            "testcase_id": "LOGIN001",
            "project_name": "Demo",
            "module_name": "Auth",
        },
    )
    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_composition_items",
        lambda *args, **kwargs: [
            {
                "business_module_id": 1,
                "business_module_name": "Login",
                "effective_dataset_id": 5,
                "binding_json": {"row_index": 0},
            }
        ],
    )
    monkeypatch.setattr(
        "catalog.design_service._compile_testcase_composition",
        lambda *args, **kwargs: [
            {
                "id": "1-1-1",
                "step_no": 1,
                "test_step_description": "Enter username",
                "page": "Login Page",
                "element_name": "username_input",
                "action_type": "TYPE",
                "xpath": "//input",
                "values": "alice",
                "business_module_id": 1,
            }
        ],
    )

    result = compile_testcase_composition_for_execution(
        None,
        testcase_id=60,
        actor_email=None,
        is_admin=True,
    )

    assert result["found"] is True
    assert len(result["compiled_steps"]) == 1
    assert result["compiled_steps"][0]["values"] == "alice"


def test_save_testcase_composition_rejects_deprecated_module(monkeypatch):
    monkeypatch.setattr(
        "catalog.design_service._fetch_testcase_info",
        lambda *args, **kwargs: {
            "id": 70,
            "name": "Checkout",
            "testcase_id": "CHECKOUT001",
            "project_name": "Demo",
            "module_name": "Cart",
        },
    )
    monkeypatch.setattr("catalog.design_service.ensure_reusable_design_schema", lambda conn: None)
    monkeypatch.setattr("catalog.design_service._fetch_testcase_composition_record", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "catalog.design_service._fetch_owned_business_module",
        lambda *args, **kwargs: {
            "id": 12,
            "module_name": "Old Checkout",
            "status": "deprecated",
        },
    )

    try:
        save_testcase_composition(
            _RecordingConnection(),
            testcase_id=70,
            items=[{"business_module_id": 12, "dataset_id": None}],
            actor_email="qa@test.com",
            is_admin=False,
        )
    except ValueError as err:
        assert "deprecated" in str(err).lower()
    else:
        raise AssertionError("Expected deprecated module composition to be rejected")
