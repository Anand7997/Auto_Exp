from __future__ import annotations

from common.runtime_helpers import resolve_testcase_storage_metadata
from files.routes import _find_testcase_for_mapping


class _CursorSequence:
    def __init__(self, rows):
        self._rows = list(rows)
        self.executed: list[tuple[str, tuple]] = []
        self._current = None

    def execute(self, sql, params):
        self.executed.append((sql, params))
        self._current = self._rows.pop(0) if self._rows else None
        return self

    def fetchone(self):
        return self._current


class _Actor:
    def __init__(self, email: str, role: str = "User"):
        self.email = email
        self.role = role


def test_resolve_testcase_storage_metadata_uses_authoritative_project_and_module_names():
    cursor = _CursorSequence(
        [
            (
                12,
                "Search Flight",
                "IxigoFlights_FlightSearch_SearchFlight_TC001",
                "Ixigo Flights",
                "Flight Search",
            )
        ]
    )

    metadata = resolve_testcase_storage_metadata(cursor, 12)

    assert metadata == {
        "id": 12,
        "name": "Search Flight",
        "testcase_id": "IxigoFlights_FlightSearch_SearchFlight_TC001",
        "project_name": "Ixigo Flights",
        "module_name": "Flight Search",
        "table_name": "Ixigo_Flights_Flight_Search_Search_Flight",
    }


def test_resolve_testcase_storage_metadata_falls_back_to_sanitized_testcase_name():
    cursor = _CursorSequence(
        [
            (
                24,
                "Search Flight",
                "IxigoFlights_FlightSearch_SearchFlight_TC001",
                None,
                None,
            )
        ]
    )

    metadata = resolve_testcase_storage_metadata(cursor, 24)

    assert metadata["table_name"] == "Search_Flight"


def test_find_testcase_for_mapping_prefers_testcase_id_with_owner_filter():
    cursor = _CursorSequence([(55, "searchingfl")])

    testcase = _find_testcase_for_mapping(
        cursor,
        "searchingfl",
        testcase_id=55,
        actor=_Actor("qa@example.com"),
    )

    assert testcase == (55, "searchingfl")
    assert "id = ?" in cursor.executed[0][0]
    assert "owner_email = ?" in cursor.executed[0][0]
    assert cursor.executed[0][1] == (55, "qa@example.com")


def test_find_testcase_for_mapping_falls_back_to_case_insensitive_name_lookup():
    cursor = _CursorSequence([None, (77, "SearchingFL")])

    testcase = _find_testcase_for_mapping(
        cursor,
        "searchingfl",
        actor=_Actor("qa@example.com", role="Admin"),
    )

    assert testcase == (77, "SearchingFL")
    assert "name = ?" in cursor.executed[0][0]
    assert "LOWER(name) = LOWER(?)" in cursor.executed[1][0]
