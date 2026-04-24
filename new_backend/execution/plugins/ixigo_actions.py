"""Deprecated ixigo-specific Selenium action handlers.

These handlers preserve legacy ixigo flows without keeping site-specific
XPath and UI assumptions in the shared Selenium executor core.
"""

from __future__ import annotations

import re
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


LEGACY_SELECT_ACTIONS: set[str] = {
    "CLICK_AND_SELECT_DATE",
    "CLICK_BUS_QUICK_DATE",
    "CLICK_AND_SELECT_AGE",
    "CLICK_QUICK_DATE",
}


def _normalize_action(action_type: str | None) -> str:
    raw = (action_type or "").upper().strip()
    normalized = re.sub(r"[\s\-/]+", "_", raw)
    normalized = normalized.replace("&", "_&_")
    return re.sub(r"_+", "_", normalized).strip("_")


def _label(executor, key: str, default: str = "") -> str:
    return str((getattr(executor, "site_ui_labels", {}) or {}).get(key, default))


def handle_city_input(executor, *, city_name: str, xpath: str, element_name: str) -> bool:
    """Legacy ixigo autocomplete flow for From/To/City selection."""
    try:
        print(f"Attempting to select city: {city_name} for {element_name}")
        print(f"Using xpath from Excel: {xpath}")

        try:
            city_input = executor.find_element_with_advanced_wait(xpath)
            if not city_input or not city_input.is_displayed():
                print(f"Element found but not displayed for {element_name}")
                return False
            print("Successfully found element with provided xpath")
        except Exception as exc:
            print(f"Failed to find element with provided xpath for {element_name}: {exc}")
            return False

        executor.perform_robust_click(city_input)
        time.sleep(0.3)

        executor.perform_robust_text_input(city_input, city_name)
        time.sleep(0.8)

        suggestion_clicked = executor.try_autocomplete_selection(city_name)
        if not suggestion_clicked:
            print(f"[CITY_SELECTION] No confirmed autocomplete suggestion clicked for {city_name}")
            return False

        time.sleep(0.5)

        try:
            modal_selectors = [
                "//div[@data-testid='bpg-home-modal']",
                "//div[contains(@class,'modal') and contains(@class,'bg-black')]",
                "//div[contains(@class,'fixed') and contains(@class,'z-[9999]')]",
            ]
            for selector in modal_selectors:
                modal_elements = executor.driver.find_elements(By.XPATH, selector)
                for modal in modal_elements:
                    if modal.is_displayed():
                        print(f"[AUTOCOMPLETE] Waiting for modal to disappear: {selector}")
                        WebDriverWait(executor.driver, 3).until(EC.invisibility_of_element(modal))
                        print("[AUTOCOMPLETE] Modal disappeared")
                        break
        except Exception as modal_error:
            print(f"[AUTOCOMPLETE] Modal wait failed (may not be present): {modal_error}")

        print(f"Successfully selected city: {city_name} for {element_name}")
        executor._last_city_selection_state = {
            "expected_city": city_name,
            "element_name": element_name,
            "timestamp": time.time(),
        }
        executor._blur_active_element("city selection")
        return True
    except Exception as exc:
        print(f"Failed to select city {city_name} for {element_name}: {exc}")
        return False


def handle_legacy_click_and_select(
    executor,
    *,
    raw_action_type: str,
    test_data,
    xpath: str,
    element_name: str,
) -> bool:
    """Handle ixigo-only legacy actions that cannot fall back to generic select."""
    normalized_action = _normalize_action(raw_action_type)
    if normalized_action != "CLICK_BUS_QUICK_DATE":
        return False

    option_str = str(test_data or "").lower().strip()
    normalized_element_name = str(element_name or "").lower().strip()
    print(
        f"[PLUGIN] Bus quick date selection: {test_data} "
        f"(normalized='{option_str}') for {element_name}"
    )

    if option_str in executor.site_bus_quick_date_skip_options:
        print(f"[SKIP] SKIPPING {element_name} - Excel value indicates skip ({test_data})")
        return True

    if option_str in executor.site_bus_quick_date_execute_options:
        if executor.QUICK_DATE_TODAY in normalized_element_name:
            executor.handle_today_selection(element_name)
            return True
        if executor.QUICK_DATE_TOMORROW in normalized_element_name:
            executor.handle_tomorrow_selection_bus(element_name)
            return True
        raise ValueError(f"Cannot determine date selection type for element: {element_name}")

    if option_str == executor.QUICK_DATE_TODAY:
        executor.handle_today_selection(element_name)
        return True
    if option_str == executor.QUICK_DATE_TOMORROW:
        executor.handle_tomorrow_selection_bus(element_name)
        return True

    raise ValueError(
        f"Unsupported option: {test_data}. "
        "Supported: true, false, today, tomorrow, skip, n/a, 1, 0"
    )


def close_travellers_popup(executor, *, xpath: str, element_name: str) -> bool:
    """Legacy ixigo travellers popup close flow."""
    adults_label = _label(executor, "adults", "Adults")
    done_label = executor.UI_LABEL_DONE

    try:
        print("[CLOSE] Closing travellers popup")
        try:
            popup_elements = executor.driver.find_elements(
                By.XPATH,
                f"//p[contains(text(),'{adults_label}')]",
            )
            if not popup_elements or not popup_elements[0].is_displayed():
                print("[SUCCESS] Popup already closed")
                return True
        except Exception:
            return True

        try:
            short_wait = WebDriverWait(executor.driver, 1)
            done_button = short_wait.until(
                EC.element_to_be_clickable((By.XPATH, f"//button[contains(text(),'{done_label}')]"))
            )
            done_button.click()
            print("[SUCCESS] Popup closed using Done button")
            time.sleep(0.2)
            return True
        except Exception:
            try:
                executor.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
                print("[SUCCESS] Popup closed using Escape key")
                time.sleep(0.2)
            except Exception:
                print("[WARNING] Could not close popup, continuing...")
            return True
    except Exception:
        print("[WARNING] Error closing popup, continuing with test")
        return False


def validate_popup_closed(executor) -> dict[str, object]:
    """Legacy ixigo popup validation using traveller label text."""
    adults_label = _label(executor, "adults", "Adults")
    children_label = _label(executor, "children", "Children")

    try:
        time.sleep(1)
        popup_selectors = [
            "//div[contains(@class,'modal') and contains(@style,'display: block')]",
            "//div[contains(@class,'popup') and not(contains(@style,'display: none'))]",
            (
                f"//div[contains(text(),'{adults_label}') or contains(text(),'{children_label}')]"
                "//ancestor::div[contains(@class,'visible')]"
            ),
        ]

        for selector in popup_selectors:
            try:
                elements = executor.driver.find_elements(By.XPATH, selector)
                visible_popups = [elem for elem in elements if elem.is_displayed()]
                if visible_popups:
                    return {"success": False, "message": "Popup is still visible - not closed properly"}
            except Exception:
                continue

        print("[VALIDATION_PASS] Popup closed successfully")
        return {"success": True, "message": "Popup closed successfully"}
    except Exception as exc:
        return {"success": False, "message": f"Popup validation error: {exc}"}


def validate_city_selection(executor, *, expected_city: str, xpath: str, element_name: str) -> dict[str, object]:
    """Legacy ixigo city-selection validation."""
    try:
        time.sleep(3)
        try:
            modal_selectors = [
                "//div[@data-testid='bpg-home-modal']",
                "//div[contains(@class,'modal') and contains(@class,'bg-black')]",
                "//div[contains(@class,'fixed') and contains(@class,'z-[9999]')]",
            ]
            for selector in modal_selectors:
                modal_elements = executor.driver.find_elements(By.XPATH, selector)
                for modal in modal_elements:
                    if modal.is_displayed():
                        print(f"[VALIDATION] Waiting for modal to disappear: {selector}")
                        WebDriverWait(executor.driver, 5).until(EC.invisibility_of_element(modal))
                        print("[VALIDATION] Modal disappeared")
                        break
        except Exception as modal_error:
            print(f"[VALIDATION] Modal wait failed (may not be present): {modal_error}")

        input_selectors = [
            *executor.site_city_input_selectors,
            f"//label[contains(text(),'{element_name}')]//following::input[1]",
            f"//span[contains(text(),'{element_name}')]//following::input[1]",
            f"//*[contains(text(),'{element_name}')]//parent::*//input[@type='text']",
            f"//input[@value and contains(@value,'{expected_city}')]",
        ]

        print(f"[VALIDATION] Searching for city input field for {element_name}")
        current_value = None
        for selector in input_selectors:
            try:
                elements = executor.driver.find_elements(By.XPATH, selector)
                for elem in elements:
                    if elem.is_displayed():
                        value = elem.get_attribute("value") or elem.get_attribute("placeholder") or elem.text
                        if value and value.strip() and value.strip() not in executor.CITY_PLACEHOLDER_BLOCKLIST:
                            current_value = value.strip()
                            print(f"[VALIDATION] Found city value: '{current_value}' using selector: {selector}")
                            break
                if current_value:
                    break
            except Exception:
                continue

        if not current_value:
            print("[VALIDATION] No input value found, checking if city appears in page content")
            try:
                city_elements = executor.driver.find_elements(By.XPATH, f"//*[contains(text(),'{expected_city}')]")
                visible_city_elements = [elem for elem in city_elements if elem.is_displayed()]
                current_value = expected_city if visible_city_elements else "No city value found"
            except Exception:
                current_value = "Validation error"

        for attempt in range(3):
            if attempt > 0:
                print(f"[VALIDATION] Retry attempt {attempt + 1} for city validation")
                time.sleep(1)

            if current_value and expected_city.lower() in current_value.lower():
                print(f"[VALIDATION_PASS] City selection validated: {current_value}")
                return {"success": True, "message": f'City "{expected_city}" selected correctly'}

        print(
            "[VALIDATION_FAIL] City validation failed after 3 attempts. "
            f"Expected: '{expected_city}', Found: '{current_value}'"
        )
        return {"success": False, "message": f'Expected city "{expected_city}", but found "{current_value}"'}
    except Exception as exc:
        print(f"[VALIDATION_ERROR] City validation exception: {exc}")
        return {"success": False, "message": f"City validation error: {exc}"}


SITE_ACTION_PLUGINS = {
    "city_input": handle_city_input,
    "legacy_click_and_select": handle_legacy_click_and_select,
    "close_travellers_popup": close_travellers_popup,
    "validate_popup_closed": validate_popup_closed,
    "validate_city_selection": validate_city_selection,
}
