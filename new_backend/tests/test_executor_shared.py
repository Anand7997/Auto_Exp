"""Tests for shared executor locator and action helpers."""

from __future__ import annotations

import pytest

from execution.executors.shared import (
    clean_xpath,
    normalize_action_type,
    normalize_key_name,
    parse_locator,
    to_cypress_key,
    to_playwright_key,
    to_playwright_selector,
)


def test_clean_xpath_repairs_concatenated_indexed_xpath():
    raw = "//select[@id='child-age'] (//select[@data-testid='child-age-selector'])[1]"

    assert clean_xpath(raw) == "(//select[@data-testid='child-age-selector'])[1]"


def test_clean_xpath_preserves_relative_axis_xpath():
    raw = "ancestor::div[@role='dialog']"

    assert clean_xpath(raw) == raw


@pytest.mark.parametrize(
    ("raw_action", "expected"),
    [
        ("double click", "DOUBLE_CLICK"),
        ("hover", "MOUSE_OVER"),
        ("drag & drop", "DRAG_AND_DROP"),
        ("switch default content", "SWITCH_TO_DEFAULT_CONTENT"),
        ("wait_for_page", "WAIT"),
        ("key", "PRESS_KEY"),
    ],
)
def test_normalize_action_type_handles_shared_aliases(raw_action, expected):
    assert normalize_action_type(raw_action) == expected


def test_normalize_action_type_leaves_legacy_select_actions_untouched_by_default():
    assert normalize_action_type("CLICK_BUS_QUICK_DATE") == "CLICK_BUS_QUICK_DATE"


def test_normalize_action_type_uses_plugin_legacy_select_actions():
    legacy_actions = {
        "CLICK_AND_SELECT_DATE",
        "CLICK_QUICK_DATE",
        "CLICK_BUS_QUICK_DATE",
        "CLICK_AND_SELECT_AGE",
    }

    assert normalize_action_type("CLICK_BUS_QUICK_DATE", legacy_actions) == "CLICK_AND_SELECT"
    assert normalize_action_type("click and select age", legacy_actions) == "CLICK_AND_SELECT"


@pytest.mark.parametrize(
    ("locator", "strategy", "value"),
    [
        ("(//button[@type='submit'])[1]", "xpath", "(//button[@type='submit'])[1]"),
        ("css=button.primary", "css", "button.primary"),
        ("id=search-input", "id", "search-input"),
        ("name=origin", "name", "origin"),
    ],
)
def test_parse_locator_handles_common_locator_forms(locator, strategy, value):
    parsed = parse_locator(locator)

    assert parsed is not None
    assert parsed.strategy == strategy
    assert parsed.value == value


def test_to_playwright_selector_converts_generic_locators():
    assert to_playwright_selector("(//button[@type='submit'])[1]") == "xpath=(//button[@type='submit'])[1]"
    assert to_playwright_selector("id=search-input") == '[id="search-input"]'


def test_key_normalization_maps_runner_specific_tokens():
    assert normalize_key_name("esc") == "ESCAPE"
    assert to_playwright_key("page down") == "PageDown"
    assert to_cypress_key("arrow_up") == "{uparrow}"
    assert to_cypress_key("A") == "A"
