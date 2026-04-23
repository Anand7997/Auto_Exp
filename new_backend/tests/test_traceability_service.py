"""Unit tests for reporting.traceability_service (Phase 4A).

These tests exercise the pure-logic helpers without hitting a live database.
"""

from __future__ import annotations

import pytest
from reporting.traceability_service import (
    _error_signature,
    _stability_score,
    normalize_requirement_sources,
)


class TestStabilityScore:
    def test_empty_runs(self):
        assert _stability_score([]) == 0.0

    def test_all_passing(self):
        runs = [{"status": "PASS"}] * 10
        assert _stability_score(runs) == 1.0

    def test_all_failing(self):
        runs = [{"status": "FAIL"}] * 10
        assert _stability_score(runs) == 0.0

    def test_alternating_is_penalized(self):
        runs = [{"status": s} for s in ["PASS", "FAIL"] * 5]
        score = _stability_score(runs)
        assert 0.0 < score < 0.5

    def test_mostly_passing_with_one_fail(self):
        runs = [{"status": "PASS"}] * 9 + [{"status": "FAIL"}]
        score = _stability_score(runs)
        assert 0.7 < score <= 1.0


class TestErrorSignature:
    def test_same_message_same_sig(self):
        msg = "Element not found at line 42 for session abc123"
        assert _error_signature(msg) == _error_signature(msg)

    def test_normalized_ignores_ids(self):
        msg1 = "Element not found at line 42 for session abc123"
        msg2 = "Element not found at line 99 for session def456"
        assert _error_signature(msg1) == _error_signature(msg2)

    def test_empty_returns_unknown(self):
        assert _error_signature("") == "unknown_error"
        assert _error_signature(None) == "unknown_error"


class TestRequirementSourceNormalization:
    def test_ai_requirement_sources_are_preserved(self):
        testcase = {
            "source_requirements": [
                {
                    "brd_id": 12,
                    "requirement_ref": "REQ-004",
                    "requirement_title": "User login",
                    "requirement_text": "Users must authenticate before checkout.",
                    "confidence": 0.91,
                }
            ]
        }
        sources = [{"id": 12, "original_name": "Checkout BRD.docx"}]

        links = normalize_requirement_sources(testcase, sources)

        assert links == [
            {
                "brd_id": 12,
                "requirement_ref": "REQ-004",
                "requirement_title": "User login",
                "requirement_text": "Users must authenticate before checkout.",
                "source_confidence": 0.91,
            }
        ]

    def test_missing_requirement_sources_fallback_to_each_brd(self):
        links = normalize_requirement_sources(
            {},
            [
                {"id": 10, "original_name": "Core BRD.pdf"},
                {"id": 11, "original_name": "Payments BRD.pdf"},
            ],
        )

        assert [link["requirement_ref"] for link in links] == ["BRD-10", "BRD-11"]
        assert [link["brd_id"] for link in links] == [10, 11]

    def test_string_requirement_refs_are_split_and_deduped(self):
        links = normalize_requirement_sources(
            {"source_requirements": "REQ-1, REQ-2\nREQ-1"},
            [{"id": 7, "original_name": "BRD.docx"}],
        )

        assert [link["requirement_ref"] for link in links] == ["REQ-1", "REQ-2"]
        assert all(link["brd_id"] == 7 for link in links)
