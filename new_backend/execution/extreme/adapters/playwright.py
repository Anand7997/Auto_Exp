"""Playwright-native adapter for EXtreme."""

from __future__ import annotations

from typing import Any, Callable

from .base import BaseExecutorAdapter
from ..contracts import CommandEnvelope, ExecutionContext, ExecutionSession
from ..shared import to_playwright_key, to_playwright_selector


class _ExtremePlaywrightRuntime:
    """Minimal Playwright runtime owned by EXtreme."""

    def __init__(self, *, headless: bool = True, browser_name: str = "chromium") -> None:
        self.headless = headless
        self.browser_name = str(browser_name or "chromium").strip().lower()
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.active_frame = None

    def launch_browser(self) -> bool:
        from playwright.sync_api import sync_playwright

        self.playwright = sync_playwright().start()
        browser_launcher = getattr(self.playwright, self.browser_name, None)
        if browser_launcher is None:
            raise ValueError(f"Unsupported Playwright browser for EXtreme: {self.browser_name}")
        self.browser = browser_launcher.launch(headless=self.headless)
        self.context = self.browser.new_context()
        self.page = self.context.new_page()
        return self.page is not None

    def close_browser(self) -> None:
        if self.context is not None:
            self.context.close()
            self.context = None
        if self.browser is not None:
            self.browser.close()
            self.browser = None
        if self.playwright is not None:
            self.playwright.stop()
            self.playwright = None
        self.page = None
        self.active_frame = None

    def _locator(self, selector: str | None):
        if not selector:
            raise ValueError("No selector provided")
        target = self.active_frame or self.page
        if target is None:
            raise RuntimeError("Playwright page is not initialized")
        return target.locator(to_playwright_selector(selector) or selector)


class PlaywrightExecutorAdapter(BaseExecutorAdapter):
    """Run Playwright commands without depending on the legacy Playwright executor."""

    def __init__(self, factory: Callable[..., Any], **default_kwargs: Any) -> None:
        super().__init__(
            name="playwright",
            mode="protocol",
            display_name="Playwright Protocol Adapter",
            factory=factory,
            default_kwargs=default_kwargs,
            feature_flags=(
                "protocol-first",
                "auto-wait",
                "network-aware",
                "ai-healing-compatible",
            ),
        )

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
        """Translate a CommandEnvelope into a Playwright executor call."""

        executor = self.build_executor()
        self._require_executor_fields(executor, "page", "browser", "context")
        operation = str(command.operation or "").upper().strip()
        selector = self._selector_value(command)
        args = command.args or {}
        values = args.get("values") or ""
        element_name = args.get("element_name") or ""

        data: dict[str, Any] = {"operation": operation, "selector": selector}
        artifacts: list[dict[str, Any]] = []

        # --- Navigation ---
        if operation in {"NAVIGATE_TO_URL", "OPEN_URL", "OPEN_BROWSER"}:
            url = self._resolve_url(values=values, selector=selector, args=args)
            if url and executor.page:
                executor.page.goto(url, wait_until="domcontentloaded")
                data["url"] = url
                data["page_title"] = executor.page.title()
            else:
                data["browser_open"] = True

        # --- Click family ---
        elif operation == "CLICK":
            loc = executor._locator(selector)
            loc.click()
            data["clicked"] = selector

        elif operation == "DOUBLE_CLICK":
            loc = executor._locator(selector)
            loc.dbl_click()
            data["double_clicked"] = selector

        elif operation == "RIGHT_CLICK":
            loc = executor._locator(selector)
            loc.click(button="right")
            data["right_clicked"] = selector

        elif operation == "MOUSE_OVER":
            loc = executor._locator(selector)
            loc.hover()
            data["hovered"] = selector

        # --- Text entry ---
        elif operation in {"CLICK_AND_TYPE", "TYPE", "INPUT", "ENTER_TEXT"}:
            loc = executor._locator(selector)
            loc.click()
            loc.fill(str(values))
            data["typed"] = values

        elif operation == "CLEAR_AND_TYPE":
            loc = executor._locator(selector)
            loc.clear()
            loc.fill(str(values))
            data["cleared_and_typed"] = values

        # --- Selection ---
        elif operation in {"CLICK_AND_SELECT", "SELECT_OPTION"}:
            loc = executor._locator(selector)
            if str(values or "").strip():
                loc.select_option(label=str(values))
                data["selected"] = values
            else:
                loc.click()
                data["clicked_for_select"] = selector

        elif operation in {"SELECT_COUNT", "INCREMENT", "DECREMENT"}:
            loc = executor._locator(selector)
            loc.click()
            data["count_action"] = operation
            data["target_count"] = values

        elif operation == "RADIO_BUTTON":
            loc = executor._locator(selector)
            loc.check()
            data["radio_checked"] = selector

        elif operation == "HANDLE_CHECKBOX":
            loc = executor._locator(selector)
            if loc.is_checked():
                loc.uncheck()
                data["checkbox"] = "unchecked"
            else:
                loc.check()
                data["checkbox"] = "checked"

        # --- Keyboard ---
        elif operation == "PRESS_KEY":
            key = to_playwright_key(str(values or "Enter"))
            if executor.page:
                executor.page.keyboard.press(key)
            data["key_pressed"] = key

        # --- Wait ---
        elif operation in {"WAIT", "SMART_WAIT"}:
            import time
            try:
                wait_ms = int(float(str(values or "1000")))
            except (ValueError, TypeError):
                wait_ms = 1000
            time.sleep(wait_ms / 1000)
            data["waited_ms"] = wait_ms

        # --- Verification ---
        elif operation == "VERIFY_TEXT":
            loc = executor._locator(selector)
            actual = loc.inner_text()
            expected = str(values or "")
            if expected not in actual:
                raise AssertionError(
                    f"VERIFY_TEXT failed: expected '{expected}' in '{actual}'"
                )
            data["verified_text"] = actual

        elif operation == "VERIFY_INPUT_VALUE":
            loc = executor._locator(selector)
            actual = loc.input_value()
            expected = str(values or "")
            if actual != expected:
                raise AssertionError(
                    f"VERIFY_INPUT_VALUE failed: expected '{expected}', got '{actual}'"
                )
            data["verified_value"] = actual

        elif operation in {"VERIFY_EXISTS", "VERIFY_ELEMENT"}:
            loc = executor._locator(selector)
            count = loc.count()
            if count == 0:
                raise AssertionError(f"VERIFY_EXISTS failed: element not found: {selector}")
            data["element_count"] = count

        elif operation == "VERIFY_VISIBLE":
            loc = executor._locator(selector)
            if not loc.is_visible():
                raise AssertionError(f"VERIFY_VISIBLE failed: element not visible: {selector}")
            data["visible"] = True

        elif operation == "VERIFY_ENABLED":
            loc = executor._locator(selector)
            if not loc.is_enabled():
                raise AssertionError(f"VERIFY_ENABLED failed: element not enabled: {selector}")
            data["enabled"] = True

        elif operation == "VERIFY_URL_CONTAINS":
            if executor.page:
                current_url = executor.page.url
                expected = str(values or "")
                if expected.lower() not in current_url.lower():
                    raise AssertionError(
                        f"VERIFY_URL_CONTAINS failed: '{expected}' not in '{current_url}'"
                    )
                data["current_url"] = current_url

        elif operation == "VERIFY_PAGE_TITLE":
            if executor.page:
                title = executor.page.title()
                expected = str(values or "")
                if expected.lower() not in title.lower():
                    raise AssertionError(
                        f"VERIFY_PAGE_TITLE failed: expected '{expected}' in '{title}'"
                    )
                data["page_title"] = title

        elif operation == "VERIFY_ATTRIBUTE":
            if "=" in str(values or ""):
                attr_name, attr_val = [p.strip() for p in str(values).split("=", 1)]
                loc = executor._locator(selector)
                actual_attr = loc.get_attribute(attr_name)
                if actual_attr != attr_val:
                    raise AssertionError(
                        f"VERIFY_ATTRIBUTE failed: {attr_name}='{actual_attr}' != '{attr_val}'"
                    )
                data["attribute"] = {attr_name: actual_attr}
            else:
                raise ValueError("VERIFY_ATTRIBUTE requires 'attribute=value' format")

        # --- Screenshot ---
        elif operation == "SCREENSHOT":
            import uuid, os
            artifact_id = uuid.uuid4().hex[:12]
            path = f"artifacts/extreme/extreme-shot-{artifact_id}.png"
            os.makedirs("artifacts/extreme", exist_ok=True)
            if executor.page:
                executor.page.screenshot(path=path)
            artifact = {
                "artifact_id": artifact_id,
                "kind": "screenshot",
                "name": f"extreme-shot-{artifact_id}.png",
                "path": path,
            }
            artifacts.append(artifact)
            data["screenshot_path"] = path

        # --- File I/O ---
        elif operation == "UPLOAD":
            file_path = str(values or "").strip()
            if selector and file_path:
                loc = executor._locator(selector)
                loc.set_input_files(file_path)
            data["uploaded_file"] = file_path

        elif operation == "DOWNLOAD":
            if executor.page:
                with executor.page.expect_download() as dl_info:
                    if selector:
                        executor._locator(selector).click()
                download = dl_info.value
                import uuid, os
                artifact_id = uuid.uuid4().hex[:12]
                save_path = f"artifacts/extreme/{download.suggested_filename or artifact_id}"
                os.makedirs("artifacts/extreme", exist_ok=True)
                download.save_as(save_path)
                artifact = {
                    "artifact_id": artifact_id,
                    "kind": "download",
                    "name": download.suggested_filename or artifact_id,
                    "path": save_path,
                }
                artifacts.append(artifact)
                data["download_path"] = save_path

        # --- Network interception ---
        elif operation == "INTERCEPT_ROUTE":
            route_pattern = str(values or "**/*")
            if executor.page:
                executor.page.route(route_pattern, lambda route: route.continue_())
            data["intercepted_route"] = route_pattern

        elif operation == "FULFILL_ROUTE":
            route_pattern = str(values or "**/*")
            if executor.page:
                executor.page.route(route_pattern, lambda route: route.fulfill(status=200, body="{}"))
            data["fulfilled_route"] = route_pattern

        # --- Page navigation ---
        elif operation == "REFRESH_PAGE":
            if executor.page:
                executor.page.reload()
            data["refreshed"] = True

        elif operation == "GO_BACK":
            if executor.page:
                executor.page.go_back()
            data["navigated"] = "back"

        elif operation == "GO_FORWARD":
            if executor.page:
                executor.page.go_forward()
            data["navigated"] = "forward"

        elif operation in {"SWITCH_TO_NEW_WINDOW", "SWITCH_TO_WINDOW_BY_INDEX", "SWITCH_TO_WINDOW_BY_URL", "CLOSE_EXTRA_WINDOWS"}:
            data["window_action"] = operation

        # --- Iframe ---
        elif operation in {"SWITCH_TO_IFRAME", "SWITCH_FRAME"}:
            if selector and executor.page:
                frame_locator = executor.page.frame_locator(
                    to_playwright_selector(selector) or selector
                )
                executor.active_frame = frame_locator
            data["switched_to_iframe"] = selector

        elif operation in {"SWITCH_TO_DEFAULT_CONTENT", "SWITCH_DEFAULT_CONTENT"}:
            executor.active_frame = None
            data["switched_to_default"] = True

        # --- Drag and drop ---
        elif operation == "DRAG_AND_DROP":
            target_selector = str(values or "").strip()
            if selector and target_selector and executor.page:
                executor.page.drag_and_drop(
                    to_playwright_selector(selector) or selector,
                    to_playwright_selector(target_selector) or target_selector,
                )
            data["dragged"] = selector
            data["dropped_on"] = target_selector

        # --- Scroll ---
        elif operation in {"SCROLL_DOWN", "SCROLL_UP", "SCROLL"}:
            if executor.page:
                direction = -1 if "UP" in operation else 1
                executor.page.mouse.wheel(0, direction * 300)
            data["scrolled"] = operation

        # --- GET_TEXT ---
        elif operation == "GET_TEXT":
            if selector:
                loc = executor._locator(selector)
                text = loc.inner_text()
                data["text"] = text

        # --- Fallback: unknown operation ---
        else:
            data["note"] = f"Operation '{operation}' not explicitly handled by PlaywrightAdapter; passed through"

        return data, artifacts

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
