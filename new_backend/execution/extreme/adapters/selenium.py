"""Selenium-native adapter for EXtreme."""

from __future__ import annotations

import time
import uuid
import os
from typing import Any, Callable

from .base import BaseExecutorAdapter
from ..contracts import CommandEnvelope, ExecutionContext, ExecutionSession
from ..shared import parse_key_sequence


class _ExtremeSeleniumRuntime:
    """Minimal Selenium runtime owned by EXtreme."""

    def __init__(self, *, grid_url: str | None = None, headless: bool = True) -> None:
        self.grid_url = grid_url
        self.headless = headless
        self.driver = None

    def launch_browser(self) -> bool:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options as ChromeOptions

        options = ChromeOptions()
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1920,1080")

        if self.grid_url:
            self.driver = webdriver.Remote(command_executor=self.grid_url, options=options)
        else:
            self.driver = webdriver.Chrome(options=options)
        return self.driver is not None

    def close_browser(self) -> None:
        if self.driver is not None:
            self.driver.quit()
            self.driver = None


class SeleniumExecutorAdapter(BaseExecutorAdapter):
    """Run Selenium commands without depending on the legacy Selenium executor."""

    def __init__(self, factory: Callable[..., Any], **default_kwargs: Any) -> None:
        super().__init__(
            name="selenium",
            mode="grid",
            display_name="Selenium WebDriver Adapter",
            factory=factory,
            default_kwargs=default_kwargs,
            feature_flags=(
                "cross-browser",
                "grid-friendly",
                "remote-execution",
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
        """Translate a CommandEnvelope into a Selenium WebDriver call."""

        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.support.ui import Select, WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        executor = self.build_executor()
        self._require_executor_fields(executor, "driver")
        driver = executor.driver
        operation = str(command.operation or "").upper().strip()
        selector = self._selector_value(command)
        args = command.args or {}
        values = str(args.get("values") or "")
        element_name = args.get("element_name") or ""

        data: dict[str, Any] = {"operation": operation, "selector": selector}
        artifacts: list[dict[str, Any]] = []

        def _find(sel: str):
            """Locate an element using XPath or CSS."""
            if not sel:
                raise ValueError("No selector provided")
            if sel.startswith("/") or sel.startswith("(") or sel.startswith(".//"):
                return WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.XPATH, sel))
                )
            return WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, sel))
            )

        # --- Navigation ---
        if operation in {"NAVIGATE_TO_URL", "OPEN_URL", "OPEN_BROWSER"}:
            url = str(values or selector or "").strip()
            if url:
                driver.get(url)
                data["url"] = url
                data["page_title"] = driver.title

        # --- Click family ---
        elif operation == "CLICK":
            el = _find(selector)
            el.click()
            data["clicked"] = selector

        elif operation == "DOUBLE_CLICK":
            el = _find(selector)
            ActionChains(driver).double_click(el).perform()
            data["double_clicked"] = selector

        elif operation == "RIGHT_CLICK":
            el = _find(selector)
            ActionChains(driver).context_click(el).perform()
            data["right_clicked"] = selector

        elif operation == "MOUSE_OVER":
            el = _find(selector)
            ActionChains(driver).move_to_element(el).perform()
            data["hovered"] = selector

        # --- Text entry ---
        elif operation in {"CLICK_AND_TYPE", "TYPE", "INPUT", "ENTER_TEXT"}:
            el = _find(selector)
            el.click()
            el.send_keys(values)
            data["typed"] = values

        elif operation == "CLEAR_AND_TYPE":
            el = _find(selector)
            el.clear()
            el.send_keys(values)
            data["cleared_and_typed"] = values

        # --- Selection ---
        elif operation in {"CLICK_AND_SELECT", "SELECT_OPTION"}:
            el = _find(selector)
            sel_obj = Select(el)
            try:
                sel_obj.select_by_visible_text(values)
            except Exception:
                sel_obj.select_by_value(values)
            data["selected"] = values

        elif operation == "RADIO_BUTTON":
            el = _find(selector)
            if not el.is_selected():
                el.click()
            data["radio_checked"] = selector

        elif operation == "HANDLE_CHECKBOX":
            el = _find(selector)
            if not el.is_selected():
                el.click()
                data["checkbox"] = "checked"
            else:
                el.click()
                data["checkbox"] = "unchecked"

        # --- Keyboard ---
        elif operation == "PRESS_KEY":
            key_tokens = parse_key_sequence(values or "ENTER")
            selenium_keys = []
            for token in key_tokens:
                mapped = getattr(Keys, token.upper(), token)
                selenium_keys.append(mapped)
            ActionChains(driver).send_keys(*selenium_keys).perform()
            data["key_pressed"] = values

        # --- Wait ---
        elif operation in {"WAIT", "SMART_WAIT"}:
            try:
                wait_ms = int(float(values or "1000"))
            except (ValueError, TypeError):
                wait_ms = 1000
            time.sleep(wait_ms / 1000)
            data["waited_ms"] = wait_ms

        # --- Verification ---
        elif operation == "VERIFY_TEXT":
            el = _find(selector)
            actual = el.text
            expected = values
            if expected not in actual:
                raise AssertionError(
                    f"VERIFY_TEXT failed: expected '{expected}' in '{actual}'"
                )
            data["verified_text"] = actual

        elif operation == "VERIFY_INPUT_VALUE":
            el = _find(selector)
            actual = el.get_attribute("value") or ""
            if actual != values:
                raise AssertionError(
                    f"VERIFY_INPUT_VALUE failed: expected '{values}', got '{actual}'"
                )
            data["verified_value"] = actual

        elif operation in {"VERIFY_EXISTS", "VERIFY_ELEMENT"}:
            el = _find(selector)
            data["element_found"] = el is not None

        elif operation == "VERIFY_VISIBLE":
            el = _find(selector)
            if not el.is_displayed():
                raise AssertionError(f"VERIFY_VISIBLE failed: element not visible: {selector}")
            data["visible"] = True

        elif operation == "VERIFY_ENABLED":
            el = _find(selector)
            if not el.is_enabled():
                raise AssertionError(f"VERIFY_ENABLED failed: element not enabled: {selector}")
            data["enabled"] = True

        elif operation == "VERIFY_URL_CONTAINS":
            current_url = driver.current_url
            if values.lower() not in current_url.lower():
                raise AssertionError(
                    f"VERIFY_URL_CONTAINS failed: '{values}' not in '{current_url}'"
                )
            data["current_url"] = current_url

        elif operation == "VERIFY_PAGE_TITLE":
            title = driver.title
            if values.lower() not in title.lower():
                raise AssertionError(
                    f"VERIFY_PAGE_TITLE failed: expected '{values}' in '{title}'"
                )
            data["page_title"] = title

        elif operation == "VERIFY_ATTRIBUTE":
            if "=" in values:
                attr_name, attr_val = [p.strip() for p in values.split("=", 1)]
                el = _find(selector)
                actual_attr = el.get_attribute(attr_name) or ""
                if actual_attr != attr_val:
                    raise AssertionError(
                        f"VERIFY_ATTRIBUTE failed: {attr_name}='{actual_attr}' != '{attr_val}'"
                    )
                data["attribute"] = {attr_name: actual_attr}
            else:
                raise ValueError("VERIFY_ATTRIBUTE requires 'attribute=value' format")

        # --- Screenshot ---
        elif operation == "SCREENSHOT":
            artifact_id = uuid.uuid4().hex[:12]
            path = f"artifacts/extreme/extreme-shot-{artifact_id}.png"
            os.makedirs("artifacts/extreme", exist_ok=True)
            driver.save_screenshot(path)
            artifact = {
                "artifact_id": artifact_id,
                "kind": "screenshot",
                "name": f"extreme-shot-{artifact_id}.png",
                "path": path,
            }
            artifacts.append(artifact)
            data["screenshot_path"] = path

        # --- File upload ---
        elif operation == "UPLOAD":
            file_path = values.strip()
            if selector and file_path:
                el = _find(selector)
                el.send_keys(file_path)
            data["uploaded_file"] = file_path

        # --- Page navigation ---
        elif operation == "REFRESH_PAGE":
            driver.refresh()
            data["refreshed"] = True

        elif operation == "GO_BACK":
            driver.back()
            data["navigated"] = "back"

        elif operation == "GO_FORWARD":
            driver.forward()
            data["navigated"] = "forward"

        # --- Iframe ---
        elif operation in {"SWITCH_TO_IFRAME", "SWITCH_FRAME"}:
            if selector:
                el = _find(selector)
                driver.switch_to.frame(el)
            data["switched_to_iframe"] = selector

        elif operation in {"SWITCH_TO_DEFAULT_CONTENT", "SWITCH_DEFAULT_CONTENT"}:
            driver.switch_to.default_content()
            data["switched_to_default"] = True

        # --- Drag and drop ---
        elif operation == "DRAG_AND_DROP":
            target_selector = values.strip()
            if selector and target_selector:
                source = _find(selector)
                target = _find(target_selector)
                ActionChains(driver).drag_and_drop(source, target).perform()
            data["dragged"] = selector
            data["dropped_on"] = target_selector

        # --- Scroll ---
        elif operation in {"SCROLL_DOWN", "SCROLL_UP", "SCROLL"}:
            direction = -300 if "UP" in operation else 300
            driver.execute_script(f"window.scrollBy(0, {direction});")
            data["scrolled"] = operation

        # --- GET_TEXT ---
        elif operation == "GET_TEXT":
            if selector:
                el = _find(selector)
                data["text"] = el.text

        # --- Fallback ---
        else:
            data["note"] = f"Operation '{operation}' not explicitly handled by SeleniumAdapter; passed through"

        return data, artifacts
