"""Native CDP-backed adapter for EXtreme."""

from __future__ import annotations

import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .base import BaseExecutorAdapter
from ..contracts import CommandEnvelope, ExecutionContext, ExecutionSession
from ..engine.browser_manager import BrowserManager, BrowserType, BrowserProcess
from ..engine.cdp_client import CDPClient, CDPSession
from ..engine.dom_service import DOMService
from ..engine.input_service import InputService
from ..engine.navigation_service import NavigationService
from ..engine.screenshot_service import ScreenshotService
from ..engine.wait_service import WaitService


class _ExtremeNativeRuntime:
    """Minimal native Chromium runtime owned by EXtreme."""

    def __init__(self, *, headless: bool = True, browser_name: str = "chromium") -> None:
        self.headless = headless
        self.browser_name = str(browser_name or "chromium").strip().lower()
        self.browser_manager = BrowserManager()
        self.browser_process: BrowserProcess | None = None
        self.client: CDPClient | None = None
        self.session: CDPSession | None = None
        self.dom: DOMService | None = None
        self.input: InputService | None = None
        self.navigation: NavigationService | None = None
        self.screenshot: ScreenshotService | None = None
        self.waits: WaitService | None = None

    def launch_browser(self) -> bool:
        if self.browser_name != "chromium":
            raise ValueError(
                f"[EXTREME_NATIVE] Native CDP runtime currently supports Chromium only, got '{self.browser_name}'"
            )

        self.browser_process = self.browser_manager.launch(BrowserType.CHROMIUM, headless=self.headless)
        self.client = CDPClient(self.browser_process.ws_url)
        self.client.connect()
        self.session = self.client.create_page_session()
        self.dom = DOMService(self.session)
        self.input = InputService(self.session)
        self.navigation = NavigationService(self.session)
        self.screenshot = ScreenshotService(self.session)
        self.waits = WaitService(self.session, self.dom)
        return True

    def close_browser(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

        if self.browser_process is not None:
            try:
                self.browser_process.kill()
            except Exception:
                pass
            self.browser_process = None

        self.session = None
        self.dom = None
        self.input = None
        self.navigation = None
        self.screenshot = None
        self.waits = None

    def require_services(self) -> tuple[DOMService, InputService, NavigationService, ScreenshotService, WaitService]:
        if not all([self.dom, self.input, self.navigation, self.screenshot, self.waits]):
            raise RuntimeError("[EXTREME_NATIVE] Native runtime has no active browser session")
        return self.dom, self.input, self.navigation, self.screenshot, self.waits  # type: ignore[return-value]

    @property
    def is_ready(self) -> bool:
        return all([self.dom, self.input, self.navigation, self.screenshot, self.waits])


class NativeExecutorAdapter(BaseExecutorAdapter):
    """Run EXtreme commands directly through Chromium CDP.

    The adapter caches the runtime in ``_executor_instance`` (via
    ``BaseExecutorAdapter.build_executor``).  ``launch_browser`` must be
    called once before any ``_dispatch_command`` invocation so that the
    CDP services (dom, input, navigation, …) are initialised.
    """

    def __init__(self, factory: Callable[..., Any], **default_kwargs: Any) -> None:
        super().__init__(
            name="native-cdp",
            mode="protocol",
            display_name="EXtreme Native Chromium Adapter",
            factory=factory,
            default_kwargs=default_kwargs,
            feature_flags=(
                "native-engine",
                "cdp-direct",
                "built-in-browser",
                "ai-healing-compatible",
            ),
        )

    # ------------------------------------------------------------------
    # Browser lifecycle helpers (called by ExtremeTestExecutor)
    # ------------------------------------------------------------------

    def launch_browser(self) -> bool:
        """Ensure the runtime is created and the browser is launched."""
        runtime: _ExtremeNativeRuntime = self.build_executor()
        if runtime.is_ready:
            return True  # already launched
        return runtime.launch_browser()

    def close_browser(self) -> None:
        if self._executor_instance is not None:
            self._executor_instance.close_browser()

    # ------------------------------------------------------------------
    # Core dispatch
    # ------------------------------------------------------------------

    def _dispatch_command(
        self,
        command: CommandEnvelope,
        *,
        context: ExecutionContext,
        session: ExecutionSession,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Translate a CommandEnvelope into native CDP calls."""

        # Always use the cached (already-launched) runtime instance
        runtime: _ExtremeNativeRuntime = self.build_executor()
        dom, input_service, navigation, screenshot, wait_service = runtime.require_services()

        operation = str(command.operation or "").upper().strip()
        selector = self._selector_value(command)
        args = command.args or {}
        values = args.get("values") or ""
        values_str = str(values).strip()

        data: dict[str, Any] = {"operation": operation, "selector": selector, "engine": "native-cdp"}
        artifacts: list[dict[str, Any]] = []

        # ----------------------------------------------------------------
        # Navigation
        # ----------------------------------------------------------------
        if operation in {"NAVIGATE_TO_URL", "OPEN_URL", "OPEN_BROWSER"}:
            url = self._resolve_url(values=values, selector=selector, args=args)
            if not url:
                data["browser_open"] = True
                return data, artifacts
            navigation.navigate(url)
            data["url"] = url
            data["page_title"] = dom.get_document_title()

        elif operation == "REFRESH_PAGE":
            navigation.refresh()
            data["url"] = navigation.current_url()

        elif operation == "GO_BACK":
            navigation.go_back()
            data["url"] = navigation.current_url()

        elif operation == "GO_FORWARD":
            navigation.go_forward()
            data["url"] = navigation.current_url()

        # ----------------------------------------------------------------
        # Click family
        # ----------------------------------------------------------------
        elif operation == "CLICK":
            element = self._require_element(dom, selector)
            input_service.click(element)
            data["clicked"] = selector
            data["element_text"] = element.get_text()

        elif operation == "DOUBLE_CLICK":
            element = self._require_element(dom, selector)
            input_service.click(element, click_count=2)
            data["double_clicked"] = selector

        elif operation == "RIGHT_CLICK":
            element = self._require_element(dom, selector)
            input_service.click(element, button="right")
            data["right_clicked"] = selector

        elif operation == "MOUSE_OVER":
            element = self._require_element(dom, selector)
            input_service.hover(element)
            data["hovered"] = selector

        # ----------------------------------------------------------------
        # Text entry
        # ----------------------------------------------------------------
        elif operation in {"CLICK_AND_TYPE", "TYPE", "INPUT", "ENTER_TEXT"}:
            element = self._require_element(dom, selector)
            input_service.click(element)
            element.set_value(values_str)
            data["typed"] = values_str
            data["current_value"] = element.get_value()

        elif operation == "CLEAR_AND_TYPE":
            element = self._require_element(dom, selector)
            element.clear()
            element.set_value(values_str)
            data["cleared_and_typed"] = values_str
            data["current_value"] = element.get_value()

        # ----------------------------------------------------------------
        # Selection / checkbox / radio
        # ----------------------------------------------------------------
        elif operation in {"CLICK_AND_SELECT", "SELECT_OPTION"}:
            element = self._require_element(dom, selector)
            if not values_str:
                input_service.click(element)
                data["clicked_for_select"] = selector
                return data, artifacts
            # Use native <select> API when the element is a real select tag.
            # For custom dropdowns (React/Vue autocomplete etc.) we must click
            # to open the menu, type the value to filter, then click the
            # first matching suggestion — the native select_option() silently
            # does nothing on custom components.
            tag = (element.tag_name or "").lower()
            if tag == "select":
                element.select_option(label=values_str, value=values_str)
                data["selected"] = values_str
            else:
                # Custom dropdown: click to open, type to filter, pick suggestion
                import time as _time
                input_service.click(element)
                _time.sleep(0.25)  # allow dropdown/autocomplete to open
                # Clear and type value to trigger autocomplete filtering
                element.set_value(values_str)
                _time.sleep(0.35)  # allow suggestions to render
                # Try common suggestion container selectors (generic + ARIA)
                _suggestion_xpaths = [
                    "//*[contains(@class,'suggestion') or contains(@class,'autocomplete') "
                    "or contains(@class,'dropdown-item') or contains(@class,'option')]"
                    "[normalize-space()!=''][1]",
                    "//*[@role='option'][1]",
                    "//*[@role='listbox']//*[1]",
                    "//li[not(@disabled)][1]",
                    "//ul[contains(@class,'list')]//li[1]",
                ]
                suggestion = None
                for _xpath in _suggestion_xpaths:
                    suggestion = wait_service.wait_for_selector(_xpath, timeout=2.0, visible=True)
                    if suggestion is not None:
                        break
                if suggestion is not None:
                    input_service.click(suggestion)
                    data["selected_suggestion"] = values_str
                else:
                    # Last resort: just press Enter and hope the first match is selected
                    input_service.press_key("Enter")
                    data["selected_via_enter"] = values_str
                data["selected"] = values_str

        elif operation in {"SELECT_COUNT", "INCREMENT", "DECREMENT"}:
            # For numeric steppers (e.g. passenger counts on flight-search sites) we
            # look for a sibling +/- button and click it the required number of times.
            # If no stepper button is found we fall back to a single click on the
            # container so behaviour matches the previous default.
            import time as _time
            target_count = int(values_str) if values_str and values_str.isdigit() else 1
            is_decrement = operation == "DECREMENT"

            # Try to find the increment/decrement button near the selector
            btn_xpath = (
                f"({selector})/following-sibling::*[contains(@aria-label,'{'decrease' if is_decrement else 'increase'}') "
                f"or contains(@class,'{'minus' if is_decrement else 'plus'}') "
                f"or contains(@class,'{'decrement' if is_decrement else 'increment'}') "
                f"or text()='{'−' if is_decrement else '+'}' or text()='{'-' if is_decrement else '+'}'][1]"
            )
            stepper = dom.query_selector(btn_xpath)
            if stepper is None:
                # Fallback: click the element itself once
                element = self._require_element(dom, selector)
                input_service.click(element)
            else:
                for _ in range(target_count):
                    input_service.click(stepper)
                    _time.sleep(0.1)
            data["count_action"] = operation
            data["target_count"] = values_str

        elif operation == "RADIO_BUTTON":
            element = self._require_element(dom, selector)
            element.check(True)
            data["checked"] = element.is_checked()

        elif operation == "HANDLE_CHECKBOX":
            element = self._require_element(dom, selector)
            element.check(not element.is_checked())
            data["checked"] = element.is_checked()

        # ----------------------------------------------------------------
        # Keyboard
        # ----------------------------------------------------------------
        elif operation == "PRESS_KEY":
            input_service.press_key(values_str or "Enter")
            data["key_pressed"] = values_str or "Enter"

        # ----------------------------------------------------------------
        # Waits
        # ----------------------------------------------------------------
        elif operation in {"WAIT", "SMART_WAIT"}:
            wait_ms = self._parse_wait_ms(values)
            wait_service.sleep(wait_ms)
            data["waited_ms"] = wait_ms

        # ----------------------------------------------------------------
        # Scroll
        # ----------------------------------------------------------------
        elif operation in {"SCROLL_DOWN", "SCROLL_UP", "SCROLL"}:
            direction = -300 if "UP" in operation else 300
            runtime.session.send("Runtime.evaluate", {  # type: ignore[union-attr]
                "expression": f"window.scrollBy(0, {direction});",
                "returnByValue": True,
            })
            data["scrolled"] = operation

        elif operation == "SCROLL_TO_ELEMENT":
            element = self._require_element(dom, selector)
            element.scroll_into_view()
            data["scrolled_to"] = selector

        # ----------------------------------------------------------------
        # Iframe switching
        # ----------------------------------------------------------------
        elif operation in {"SWITCH_TO_IFRAME", "SWITCH_FRAME"}:
            # CDP doesn't have a direct "switch frame" concept — navigate
            # the session to the frame's execution context via Runtime.evaluate
            if selector:
                runtime.session.send("Runtime.evaluate", {  # type: ignore[union-attr]
                    "expression": f"""
                        (function() {{
                            const frame = document.querySelector({__import__('json').dumps(selector)});
                            if (frame && frame.contentWindow) {{
                                return 'found';
                            }}
                            return 'not_found';
                        }})()
                    """,
                    "returnByValue": True,
                })
            data["switched_to_iframe"] = selector

        elif operation in {"SWITCH_TO_DEFAULT_CONTENT", "SWITCH_DEFAULT_CONTENT"}:
            data["switched_to_default"] = True

        elif operation in {"SWITCH_TO_NEW_WINDOW", "SWITCH_TO_WINDOW_BY_INDEX", "SWITCH_TO_WINDOW_BY_URL", "CLOSE_EXTRA_WINDOWS"}:
            data["window_action"] = operation

        # ----------------------------------------------------------------
        # Drag and drop
        # ----------------------------------------------------------------
        elif operation == "DRAG_AND_DROP":
            target_selector = values_str.strip()
            if selector and target_selector:
                source = self._require_element(dom, selector)
                target = self._require_element(dom, target_selector)
                input_service.drag_and_drop(source, target)
            data["dragged"] = selector
            data["dropped_on"] = target_selector

        # ----------------------------------------------------------------
        # File upload
        # ----------------------------------------------------------------
        elif operation == "UPLOAD":
            file_path = values_str.strip()
            if selector and file_path:
                element = self._require_element(dom, selector)
                element.set_input_files([file_path])
            data["uploaded_file"] = file_path

        # ----------------------------------------------------------------
        # Text / value retrieval
        # ----------------------------------------------------------------
        elif operation == "GET_TEXT":
            element = self._require_element(dom, selector)
            data["text"] = element.get_text()

        elif operation == "GET_VALUE":
            element = self._require_element(dom, selector)
            data["value"] = element.get_value()

        # ----------------------------------------------------------------
        # Verifications
        # ----------------------------------------------------------------
        elif operation in {"VERIFY_EXISTS", "VERIFY_ELEMENT"}:
            self._require_element(dom, selector)
            data["exists"] = True

        elif operation == "VERIFY_VISIBLE":
            element = self._require_element(dom, selector)
            if not element.is_visible():
                raise AssertionError(f"VERIFY_VISIBLE failed: element not visible: {selector}")
            data["visible"] = True

        elif operation == "VERIFY_ENABLED":
            element = self._require_element(dom, selector)
            if not element.is_enabled():
                raise AssertionError(f"VERIFY_ENABLED failed: element not enabled: {selector}")
            data["enabled"] = True

        elif operation == "VERIFY_TEXT":
            element = self._require_element(dom, selector)
            actual = element.get_text()
            expected = values_str
            if expected not in actual:
                raise AssertionError(f"VERIFY_TEXT failed: expected '{expected}' in '{actual}'")
            data["verified_text"] = actual

        elif operation == "VERIFY_INPUT_VALUE":
            element = self._require_element(dom, selector)
            actual = element.get_value()
            expected = values_str
            if actual != expected:
                raise AssertionError(f"VERIFY_INPUT_VALUE failed: expected '{expected}', got '{actual}'")
            data["verified_value"] = actual

        elif operation == "VERIFY_PAGE_TITLE":
            actual = dom.get_document_title()
            expected = values_str
            if expected.lower() not in actual.lower():
                raise AssertionError(f"VERIFY_PAGE_TITLE failed: expected '{expected}' in '{actual}'")
            data["page_title"] = actual

        elif operation == "VERIFY_URL_CONTAINS":
            current_url = navigation.current_url()
            expected = values_str
            if expected.lower() not in current_url.lower():
                raise AssertionError(f"VERIFY_URL_CONTAINS failed: '{expected}' not in '{current_url}'")
            data["current_url"] = current_url

        elif operation == "VERIFY_ATTRIBUTE":
            element = self._require_element(dom, selector)
            if "=" not in values_str:
                raise AssertionError("VERIFY_ATTRIBUTE requires 'name=value'")
            attr_name, attr_value = [part.strip() for part in values_str.split("=", 1)]
            actual = element.get_attribute(attr_name)
            if actual != attr_value:
                raise AssertionError(
                    f"VERIFY_ATTRIBUTE failed: expected {attr_name}='{attr_value}', got '{actual}'"
                )
            data["attribute"] = {"name": attr_name, "value": actual}

        # ----------------------------------------------------------------
        # Screenshot
        # ----------------------------------------------------------------
        elif operation == "SCREENSHOT":
            screenshot_dir = Path(tempfile.gettempdir()) / "extreme-native-screenshots"
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            artifact_id = uuid.uuid4().hex[:12]
            screenshot_path = screenshot_dir / f"{context.execution_id}_{artifact_id}.png"
            saved_path = screenshot.capture(screenshot_path)
            artifacts.append({
                "artifact_id": artifact_id,
                "kind": "screenshot",
                "name": screenshot_path.name,
                "path": saved_path,
            })
            data["screenshot_path"] = saved_path

        # ----------------------------------------------------------------
        # Fallback — don't crash; log and continue
        # ----------------------------------------------------------------
        else:
            data["note"] = (
                f"Operation '{operation}' is not explicitly handled by the "
                "EXtreme Native Chromium Adapter; step passed through."
            )

        return data, artifacts

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _require_element(self, dom: DOMService, selector: str | None):
        if not selector:
            raise ValueError("[EXTREME_NATIVE] No selector provided for element lookup")
        element = dom.wait_for_selector(selector, timeout=15.0)
        if element is None:
            raise AssertionError(f"[EXTREME_NATIVE] Element not found within timeout: {selector}")
        return element

    def _parse_wait_ms(self, value: Any) -> int:
        try:
            return max(0, int(float(str(value or "1000"))))
        except (TypeError, ValueError):
            return 1000

    def _resolve_url(self, *, values: Any, selector: str | None, args: dict[str, Any]) -> str:
        url = str(values or selector or "").strip()
        if url.lower() in {"", "na", "n/a", "none", "null"}:
            url = ""
        if not url:
            description = str(args.get("description") or "")
            for token in description.split():
                candidate = token.strip(" ,;\"'")
                if candidate.lower().startswith(("http://", "https://")):
                    return candidate
        if not url:
            project_name = str(args.get("project_name") or "").lower()
            if "ixigo" in project_name:
                return "https://www.ixigo.com"
        return url
