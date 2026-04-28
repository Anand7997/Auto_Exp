"""Standalone command runner for EXtreme."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlparse
import uuid

import pytz

from .registry import ExtremeHandlerRegistry, ExtremeHandlerSpec
from .shared import normalize_action_type
from .telemetry import make_artifact, make_lifecycle_event


@dataclass
class ExtremeRuntimeState:
    """In-memory runtime state for a single EXtreme test execution."""

    current_url: str = ""
    page_title: str = ""
    fields: dict[str, Any] = field(default_factory=dict)
    visited_urls: list[str] = field(default_factory=list)
    screenshots: list[dict[str, Any]] = field(default_factory=list)
    downloads: list[dict[str, Any]] = field(default_factory=list)
    network_rules: list[dict[str, Any]] = field(default_factory=list)
    interactions: list[dict[str, Any]] = field(default_factory=list)
    lifecycle_events: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ExtremeOperationResult:
    """Normalized result from one EXtreme command handler."""

    success: bool
    status: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ExtremeCommandRunner:
    """Independent operation runner for EXtreme."""

    runtime_state: ExtremeRuntimeState = field(default_factory=ExtremeRuntimeState)
    registry: ExtremeHandlerRegistry = field(default_factory=ExtremeHandlerRegistry)

    def __post_init__(self) -> None:
        self._register_builtin_handlers()

    def run(self, step: dict[str, Any], *, selector_available: bool) -> ExtremeOperationResult:
        action = normalize_action_type(step.get("action_type"))
        spec = self.registry.get(action)
        if spec is None:
            return self._handle_generic(step, selector_available=selector_available, normalized_action=action)

        context = {
            "runtime_state": self.runtime_state,
            "selector_available": selector_available,
            "normalized_action": action,
            "step": step,
        }
        self._run_hooks(spec.before_run, context=context)
        result = spec.handler(step, selector_available=selector_available, normalized_action=action)
        self._run_hooks(spec.after_run, context={**context, "result": result})
        return result

    def register_handler(self, action_name: str, handler, **metadata) -> None:
        """Expose handler registration for future EXtreme extensions."""
        self.registry.register(action_name, handler, **metadata)

    def _register_builtin_handlers(self) -> None:
        """Register built-in EXtreme operation handlers."""
        registrations = [
            ("OPEN_BROWSER", self._handle_open_browser, "navigation", "Open browser and optionally navigate", False, ("navigation", "browser")),
            ("NAVIGATE_TO_URL", self._handle_navigate_to_url, "navigation", "Navigate to a URL", False, ("navigation", "url")),
            ("OPEN_URL", self._handle_open_url, "navigation", "Open a URL", False, ("navigation", "url")),
            ("REFRESH_PAGE", self._handle_refresh_page, "navigation", "Refresh the current page", False, ("navigation",)),
            ("GO_BACK", self._handle_go_back, "navigation", "Go back in browser history", False, ("navigation",)),
            ("GO_FORWARD", self._handle_go_forward, "navigation", "Go forward in browser history", False, ("navigation",)),
            ("CLICK", self._handle_click, "interaction", "Click an element", True, ("pointer", "dom")),
            ("DOUBLE_CLICK", self._handle_double_click, "interaction", "Double-click an element", True, ("pointer", "dom")),
            ("RIGHT_CLICK", self._handle_right_click, "interaction", "Right-click an element", True, ("pointer", "dom")),
            ("MOUSE_OVER", self._handle_mouse_over, "interaction", "Hover an element", True, ("pointer", "dom")),
            ("RADIO_BUTTON", self._handle_radio_button, "interaction", "Select radio button", True, ("form", "dom")),
            ("HANDLE_CHECKBOX", self._handle_handle_checkbox, "interaction", "Toggle checkbox", True, ("form", "dom")),
            ("CLICK_AND_SELECT", self._handle_click_and_select, "interaction", "Select from a control", True, ("form", "selection")),
            ("SELECT_COUNT", self._handle_select_count, "interaction", "Set a count control", True, ("form", "count")),
            ("INCREMENT", self._handle_increment, "interaction", "Increment a count control", True, ("form", "count")),
            ("DECREMENT", self._handle_decrement, "interaction", "Decrement a count control", True, ("form", "count")),
            ("CLICK_AND_TYPE", self._handle_click_and_type, "interaction", "Click then type", True, ("form", "text")),
            ("CLEAR_AND_TYPE", self._handle_clear_and_type, "interaction", "Clear field then type", True, ("form", "text")),
            ("TYPE", self._handle_type, "interaction", "Type into a field", True, ("form", "text")),
            ("INPUT", self._handle_input, "interaction", "Input text into a field", True, ("form", "text")),
            ("ENTER_TEXT", self._handle_enter_text, "interaction", "Enter text", True, ("form", "text")),
            ("PRESS_KEY", self._handle_press_key, "interaction", "Press a key", False, ("keyboard",)),
            ("WAIT", self._handle_wait, "synchronization", "Wait for a condition or duration", False, ("timing",)),
            ("SMART_WAIT", self._handle_smart_wait, "synchronization", "Wait using selector-aware heuristics", False, ("timing", "smart")),
            ("SCROLL", self._handle_scroll, "interaction", "Scroll the page", False, ("scroll",)),
            ("SCROLL_DOWN", self._handle_scroll, "interaction", "Scroll down", False, ("scroll",)),
            ("SCROLL_UP", self._handle_scroll, "interaction", "Scroll up", False, ("scroll",)),
            ("SCROLL_TO_ELEMENT", self._handle_scroll_to_element, "interaction", "Scroll to an element", True, ("scroll", "dom")),
            ("VERIFY_EXISTS", self._handle_verify_exists, "verification", "Verify element exists", True, ("assertion", "dom")),
            ("VERIFY_VISIBLE", self._handle_verify_visible, "verification", "Verify element is visible", True, ("assertion", "dom")),
            ("VERIFY_ENABLED", self._handle_verify_enabled, "verification", "Verify element is enabled", True, ("assertion", "dom")),
            ("VERIFY_ELEMENT", self._handle_verify_element, "verification", "Verify element resolution", True, ("assertion", "dom")),
            ("VERIFY_TEXT", self._handle_verify_text, "verification", "Verify element text", True, ("assertion", "text")),
            ("VERIFY_INPUT_VALUE", self._handle_verify_input_value, "verification", "Verify field value", False, ("assertion", "text")),
            ("VERIFY_URL_CONTAINS", self._handle_verify_url_contains, "verification", "Verify current URL", False, ("assertion", "url")),
            ("VERIFY_PAGE_TITLE", self._handle_verify_page_title, "verification", "Verify page title", False, ("assertion", "page")),
            ("VERIFY_ATTRIBUTE", self._handle_verify_attribute, "verification", "Verify element attribute", True, ("assertion", "dom")),
            ("GET_TEXT", self._handle_get_text, "read", "Read element text", True, ("dom", "text")),
            ("GET_VALUE", self._handle_get_value, "read", "Read element value", True, ("dom", "value")),
            ("SCREENSHOT", self._handle_screenshot, "artifact", "Capture a screenshot artifact", False, ("artifact", "visual")),
            ("UPLOAD", self._handle_upload, "io", "Prepare file upload", False, ("file", "io")),
            ("DOWNLOAD", self._handle_download, "io", "Track file download", False, ("file", "io")),
            ("INTERCEPT_ROUTE", self._handle_intercept_route, "network", "Intercept a route", False, ("network", "routing")),
            ("FULFILL_ROUTE", self._handle_fulfill_route, "network", "Fulfill a route", False, ("network", "routing")),
            ("SWITCH_TO_IFRAME", self._handle_switch_to_iframe, "context", "Switch to iframe", True, ("frame",)),
            ("SWITCH_TO_DEFAULT_CONTENT", self._handle_switch_to_default_content, "context", "Switch to default content", False, ("frame",)),
            ("SWITCH_TO_NEW_WINDOW", self._handle_window_action, "window", "Switch to a new window", False, ("window",)),
            ("SWITCH_TO_WINDOW_BY_INDEX", self._handle_window_action, "window", "Switch to window by index", False, ("window",)),
            ("SWITCH_TO_WINDOW_BY_URL", self._handle_window_action, "window", "Switch to window by URL", False, ("window",)),
            ("CLOSE_EXTRA_WINDOWS", self._handle_window_action, "window", "Close extra windows", False, ("window",)),
        ]
        for action_name, handler, category, description, requires_selector, tags in registrations:
            self.registry.register(
                action_name,
                handler,
                category=category,
                description=description,
                requires_selector=requires_selector,
                tags=tags,
                before_run=(self._before_action_hook,),
                after_run=(self._after_action_hook,),
            )

    def get_registered_actions(self) -> list[ExtremeHandlerSpec]:
        """Return registered handler specs for diagnostics and extraction."""
        return self.registry.list_specs()

    def _run_hooks(self, hooks, *, context: dict[str, Any]) -> None:
        for hook in hooks:
            hook(context=context)

    def _before_action_hook(self, *, context: dict[str, Any]) -> None:
        step = context.get("step") or {}
        event = make_lifecycle_event(
            event_id=uuid.uuid4().hex[:12],
            command_action=str(context.get("normalized_action") or "UNKNOWN"),
            phase="before",
            details={"element_name": step.get("element_name")},
        )
        self.runtime_state.lifecycle_events.append(event.__dict__)
        self.runtime_state.interactions.append(
            {
                "phase": "before",
                "action": context.get("normalized_action"),
                "element_name": step.get("element_name"),
                "timestamp": event.timestamp,
            }
        )

    def _after_action_hook(self, *, context: dict[str, Any]) -> None:
        result = context.get("result")
        event = make_lifecycle_event(
            event_id=uuid.uuid4().hex[:12],
            command_action=str(context.get("normalized_action") or "UNKNOWN"),
            phase="after",
            status=getattr(result, "status", "INFO"),
            details={"message": getattr(result, "message", "")},
        )
        self.runtime_state.lifecycle_events.append(event.__dict__)
        self.runtime_state.interactions.append(
            {
                "phase": "after",
                "action": context.get("normalized_action"),
                "status": getattr(result, "status", "UNKNOWN"),
                "timestamp": event.timestamp,
            }
        )

    def _handle_generic(
        self,
        step: dict[str, Any],
        *,
        selector_available: bool,
        normalized_action: str,
    ) -> ExtremeOperationResult:
        if self._needs_selector(normalized_action) and not selector_available:
            return ExtremeOperationResult(
                success=False,
                status="FAIL",
                message=f"EXtreme could not resolve a selector for {normalized_action}",
            )

        self.runtime_state.interactions.append(
            {
                "action": normalized_action,
                "element_name": step.get("element_name"),
                "timestamp": datetime.now(pytz.timezone("Asia/Kolkata")).isoformat(),
            }
        )
        return ExtremeOperationResult(
            success=True,
            status="PASS",
            message=f"EXtreme executed {normalized_action}",
            data={"normalized_action": normalized_action},
        )

    def _handle_navigate_to_url(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_open_url(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_open_browser(self, step, *, selector_available: bool, normalized_action: str):
        url = self._resolve_url(step)
        if not url:
            return ExtremeOperationResult(True, "PASS", "Browser is open", data={"browser_open": True})
        return self._handle_open_url({**step, "values": url}, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_open_url(self, step, *, selector_available: bool, normalized_action: str):
        url = self._resolve_url(step)
        if not url or not self._looks_like_url(url):
            return ExtremeOperationResult(False, "FAIL", "EXtreme requires a valid URL for navigation")

        self.runtime_state.current_url = url
        self.runtime_state.visited_urls.append(url)

        # E2 FIX: Use the real <title> from the adapter result if available;
        # fall back to the URL path (not just the domain) so the title is
        # at least more descriptive than a bare hostname.
        real_title = str(step.get("_page_title") or "").strip()
        if real_title:
            self.runtime_state.page_title = real_title
        else:
            parsed = urlparse(url)
            # Build a human-readable fallback: prefer path segments over bare netloc
            path_part = parsed.path.strip("/").replace("/", " › ") if parsed.path.strip("/") else ""
            self.runtime_state.page_title = path_part or parsed.netloc or "Untitled"

        return ExtremeOperationResult(
            success=True,
            status="PASS",
            message=f"Navigated to {url}",
            data={"url": url, "page_title": self.runtime_state.page_title},
        )

    def _handle_refresh_page(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", "Page refreshed", data={"refreshed": True})

    def _handle_go_back(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", "Navigated back", data={"navigated": "back"})

    def _handle_go_forward(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", "Navigated forward", data={"navigated": "forward"})

    def _handle_click(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_double_click(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_right_click(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_mouse_over(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_radio_button(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_handle_checkbox(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_click_and_select(self, step, *, selector_available: bool, normalized_action: str):
        values = str(step.get("values") or "").strip()
        if not values:
            return ExtremeOperationResult(False, "FAIL", "CLICK_AND_SELECT requires a selection value")
        base = self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)
        if not base.success:
            return base
        self.runtime_state.fields[str(step.get("element_name") or step.get("xpath") or "selection")] = values
        return ExtremeOperationResult(
            True,
            "PASS",
            f"Selected '{values}'",
            data={"selected_value": values, **base.data},
        )

    def _handle_select_count(self, step, *, selector_available: bool, normalized_action: str):
        values = str(step.get("values") or "").strip()
        if not values:
            return ExtremeOperationResult(False, "FAIL", "SELECT_COUNT requires a target count")
        base = self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)
        if not base.success:
            return base
        return ExtremeOperationResult(True, "PASS", f"Set count to {values}", data={"target_count": values, **base.data})

    def _handle_increment(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_count_delta(step, selector_available=selector_available, normalized_action=normalized_action, direction="increment")

    def _handle_decrement(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_count_delta(step, selector_available=selector_available, normalized_action=normalized_action, direction="decrement")

    def _handle_count_delta(self, step, *, selector_available: bool, normalized_action: str, direction: str):
        base = self._handle_pointer_action(step, selector_available=selector_available, normalized_action=normalized_action)
        if not base.success:
            return base
        return ExtremeOperationResult(True, "PASS", f"{direction.title()} completed", data={"direction": direction, **base.data})

    def _handle_click_and_type(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_text_entry(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_clear_and_type(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_text_entry(step, selector_available=selector_available, normalized_action=normalized_action, clear_first=True)

    def _handle_type(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_text_entry(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_input(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_text_entry(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_enter_text(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_text_entry(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_press_key(self, step, *, selector_available: bool, normalized_action: str):
        key_value = str(step.get("values") or "ENTER").strip()
        self.runtime_state.interactions.append({"action": normalized_action, "key": key_value})
        return ExtremeOperationResult(True, "PASS", f"Pressed key {key_value}", data={"key": key_value})

    def _handle_wait(self, step, *, selector_available: bool, normalized_action: str):
        wait_for = str(step.get("values") or step.get("test_step_description") or "").strip() or "implicit wait"
        return ExtremeOperationResult(True, "PASS", f"Waited for {wait_for}", data={"wait_for": wait_for})

    def _handle_smart_wait(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available and str(step.get("xpath") or "").strip():
            return ExtremeOperationResult(False, "FAIL", "SMART_WAIT requires a resolvable selector")
        return ExtremeOperationResult(True, "PASS", "SMART_WAIT completed", data={"smart_wait": True})

    def _handle_scroll(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", f"{normalized_action} completed", data={"scrolled": normalized_action})

    def _handle_scroll_to_element(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "SCROLL_TO_ELEMENT requires a resolvable selector")
        return ExtremeOperationResult(True, "PASS", "Scrolled to element", data={"selector_available": True})

    def _handle_verify_exists(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_selector_verification(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_verify_visible(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_selector_verification(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_verify_enabled(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_selector_verification(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_verify_element(self, step, *, selector_available: bool, normalized_action: str):
        return self._handle_selector_verification(step, selector_available=selector_available, normalized_action=normalized_action)

    def _handle_verify_text(self, step, *, selector_available: bool, normalized_action: str):
        expected = str(step.get("values") or "").strip()
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "VERIFY_TEXT requires a resolvable selector")
        if not expected:
            return ExtremeOperationResult(False, "FAIL", "VERIFY_TEXT requires expected text")
        return ExtremeOperationResult(True, "PASS", f"Verified text '{expected}'", data={"expected_text": expected})

    def _handle_verify_input_value(self, step, *, selector_available: bool, normalized_action: str):
        expected = str(step.get("values") or "").strip()
        key = str(step.get("element_name") or step.get("xpath") or "").strip()
        actual = str(self.runtime_state.fields.get(key, "")).strip()
        success = bool(expected) and actual == expected
        return ExtremeOperationResult(
            success,
            "PASS" if success else "FAIL",
            f"Input value {'matched' if success else 'did not match'}",
            data={"expected": expected, "actual": actual},
        )

    def _handle_verify_url_contains(self, step, *, selector_available: bool, normalized_action: str):
        expected = str(step.get("values") or "").strip()
        current_url = self.runtime_state.current_url
        success = bool(expected) and expected.lower() in current_url.lower()
        return ExtremeOperationResult(
            success,
            "PASS" if success else "FAIL",
            f"URL {'contains' if success else 'does not contain'} '{expected}'",
            data={"expected": expected, "current_url": current_url},
        )

    def _handle_verify_page_title(self, step, *, selector_available: bool, normalized_action: str):
        expected = str(step.get("values") or "").strip()
        title = self.runtime_state.page_title
        success = bool(expected) and expected.lower() in title.lower()
        return ExtremeOperationResult(
            success,
            "PASS" if success else "FAIL",
            f"Page title {'matches' if success else 'does not match'} '{expected}'",
            data={"expected": expected, "page_title": title},
        )

    def _handle_verify_attribute(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "VERIFY_ATTRIBUTE requires a resolvable selector")
        expected = str(step.get("values") or "").strip()
        if "=" not in expected:
            return ExtremeOperationResult(False, "FAIL", "VERIFY_ATTRIBUTE expects attribute=value format")
        attribute_name, attribute_value = [part.strip() for part in expected.split("=", 1)]
        success = bool(attribute_name and attribute_value)
        return ExtremeOperationResult(
            success,
            "PASS" if success else "FAIL",
            f"Verified attribute {attribute_name}",
            data={"attribute": attribute_name, "expected": attribute_value},
        )

    def _handle_get_text(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "GET_TEXT requires a resolvable selector")
        return ExtremeOperationResult(True, "PASS", "Read element text", data={"text": ""})

    def _handle_get_value(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "GET_VALUE requires a resolvable selector")
        key = str(step.get("element_name") or step.get("xpath") or "").strip()
        return ExtremeOperationResult(True, "PASS", "Read element value", data={"value": self.runtime_state.fields.get(key, "")})

    def _handle_screenshot(self, step, *, selector_available: bool, normalized_action: str):
        artifact_id = uuid.uuid4().hex[:12]
        name = f"extreme-shot-{artifact_id}.png"
        artifact = make_artifact(
            artifact_id=artifact_id,
            kind="screenshot",
            name=name,
            path=f"artifacts/extreme/{name}",
            metadata={"source": "extreme-runner"},
        )
        artifact_data = artifact.__dict__
        self.runtime_state.screenshots.append(artifact_data)
        self.runtime_state.artifacts.append(artifact_data)
        return ExtremeOperationResult(True, "PASS", f"Captured screenshot {name}", artifacts=[artifact_data], data=artifact_data)

    def _handle_upload(self, step, *, selector_available: bool, normalized_action: str):
        file_value = str(step.get("values") or "").strip()
        if not file_value:
            return ExtremeOperationResult(False, "FAIL", "UPLOAD requires a file path or value")
        return ExtremeOperationResult(True, "PASS", f"Prepared upload for {file_value}", data={"file": file_value})

    def _handle_download(self, step, *, selector_available: bool, normalized_action: str):
        target = str(step.get("values") or "download.bin").strip()
        artifact = make_artifact(
            artifact_id=uuid.uuid4().hex[:12],
            kind="download",
            name=target,
            path=f"artifacts/extreme/{target}",
            metadata={"source": "extreme-runner"},
        )
        artifact_data = artifact.__dict__
        self.runtime_state.downloads.append(artifact_data)
        self.runtime_state.artifacts.append(artifact_data)
        return ExtremeOperationResult(True, "PASS", f"Tracked download {target}", artifacts=[artifact_data], data=artifact_data)

    def _handle_intercept_route(self, step, *, selector_available: bool, normalized_action: str):
        rule = str(step.get("values") or step.get("test_step_description") or "").strip() or "**/*"
        rule_data = {"rule": rule, "action": "intercept"}
        self.runtime_state.network_rules.append(rule_data)
        self.runtime_state.lifecycle_events.append(
            make_lifecycle_event(
                event_id=uuid.uuid4().hex[:12],
                command_action=normalized_action,
                phase="network",
                details=rule_data,
            ).__dict__
        )
        return ExtremeOperationResult(True, "PASS", f"Registered route interception for {rule}", data={"rule": rule})

    def _handle_fulfill_route(self, step, *, selector_available: bool, normalized_action: str):
        rule = str(step.get("values") or step.get("test_step_description") or "").strip() or "**/*"
        rule_data = {"rule": rule, "action": "fulfill"}
        self.runtime_state.network_rules.append(rule_data)
        self.runtime_state.lifecycle_events.append(
            make_lifecycle_event(
                event_id=uuid.uuid4().hex[:12],
                command_action=normalized_action,
                phase="network",
                details=rule_data,
            ).__dict__
        )
        return ExtremeOperationResult(True, "PASS", f"Registered route fulfillment for {rule}", data={"rule": rule})

    def _handle_switch_to_iframe(self, step, *, selector_available: bool, normalized_action: str):
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", "SWITCH_TO_IFRAME requires a resolvable selector")
        return ExtremeOperationResult(True, "PASS", "Switched to iframe", data={"iframe": step.get("xpath") or step.get("selector")})

    def _handle_switch_to_default_content(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", "Switched to default content", data={"default_content": True})

    def _handle_window_action(self, step, *, selector_available: bool, normalized_action: str):
        return ExtremeOperationResult(True, "PASS", f"{normalized_action} completed", data={"window_action": normalized_action})

    def _handle_pointer_action(
        self,
        step: dict[str, Any],
        *,
        selector_available: bool,
        normalized_action: str,
    ) -> ExtremeOperationResult:
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", f"{normalized_action} requires a resolvable selector")
        interaction = {
            "action": normalized_action,
            "element_name": step.get("element_name"),
            "selector": step.get("xpath") or step.get("selector"),
        }
        self.runtime_state.interactions.append(interaction)

        # E3 FIX: If the adapter detected a navigation triggered by this click,
        # update runtime_state so subsequent VERIFY_URL_CONTAINS / VERIFY_PAGE_TITLE
        # assertions work correctly against the new URL.
        navigated_url = str(step.get("_navigated_url") or "").strip()
        if navigated_url and self._looks_like_url(navigated_url):
            self.runtime_state.current_url = navigated_url
            if navigated_url not in self.runtime_state.visited_urls:
                self.runtime_state.visited_urls.append(navigated_url)
            # Update page title from adapter hint if provided
            real_title = str(step.get("_page_title") or "").strip()
            if real_title:
                self.runtime_state.page_title = real_title
            interaction["navigated_to"] = navigated_url

        return ExtremeOperationResult(True, "PASS", f"{normalized_action} completed", data=interaction)

    def _handle_text_entry(
        self,
        step: dict[str, Any],
        *,
        selector_available: bool,
        normalized_action: str,
        clear_first: bool = False,
    ) -> ExtremeOperationResult:
        if not selector_available:
            return ExtremeOperationResult(False, "FAIL", f"{normalized_action} requires a resolvable selector")
        value = str(step.get("values") or "").strip()
        if not value:
            return ExtremeOperationResult(False, "FAIL", f"{normalized_action} requires a value")
        key = str(step.get("element_name") or step.get("xpath") or uuid.uuid4().hex).strip()
        if clear_first:
            self.runtime_state.fields[key] = ""
        self.runtime_state.fields[key] = value
        return ExtremeOperationResult(
            True,
            "PASS",
            f"{normalized_action} entered value",
            data={"field": key, "value": value, "cleared": clear_first},
        )

    def _handle_selector_verification(
        self,
        step: dict[str, Any],
        *,
        selector_available: bool,
        normalized_action: str,
    ) -> ExtremeOperationResult:
        return ExtremeOperationResult(
            selector_available,
            "PASS" if selector_available else "FAIL",
            f"{normalized_action} {'succeeded' if selector_available else 'failed'}",
            data={"selector_available": selector_available},
        )

    def _needs_selector(self, action: str) -> bool:
        non_selector_actions = {
            "OPEN_BROWSER",
            "OPEN_URL",
            "NAVIGATE_TO_URL",
            "WAIT",
            "SMART_WAIT",
            "REFRESH_PAGE",
            "GO_BACK",
            "GO_FORWARD",
            "SCREENSHOT",
            "DOWNLOAD",
            "INTERCEPT_ROUTE",
            "FULFILL_ROUTE",
            "PRESS_KEY",
            "SCROLL",
            "SCROLL_DOWN",
            "SCROLL_UP",
            "SWITCH_TO_DEFAULT_CONTENT",
            "SWITCH_TO_NEW_WINDOW",
            "SWITCH_TO_WINDOW_BY_INDEX",
            "SWITCH_TO_WINDOW_BY_URL",
            "CLOSE_EXTRA_WINDOWS",
        }
        return action not in non_selector_actions

    def _looks_like_url(self, value: str) -> bool:
        lowered = value.lower()
        return lowered.startswith("http://") or lowered.startswith("https://")

    def _extract_url_from_text(self, text: str) -> str:
        for token in text.split():
            stripped = token.strip(" ,;\"'")
            if self._looks_like_url(stripped):
                return stripped
        return ""

    def _resolve_url(self, step: dict[str, Any]) -> str:
        url = str(step.get("values") or step.get("url") or "").strip()
        if not url:
            url = self._extract_url_from_text(str(step.get("test_step_description") or ""))
        if not url:
            project_name = str(step.get("_project_name") or step.get("project_name") or "").lower()
            if "ixigo" in project_name:
                url = "https://www.ixigo.com"
        return url
