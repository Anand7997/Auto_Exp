"""
Helper utilities for the Debugging Analysis Service.

Contains error classification, severity assessment, code snippet builders,
and other pure-function helpers used by the main service module.
"""

from __future__ import annotations

import json
import re
from typing import Any

# ---------------------------------------------------------------------------
# Error classification patterns
# ---------------------------------------------------------------------------

_ERROR_PATTERNS: list[tuple[str, str, str]] = [
    # (regex_pattern, category, human_label)
    (r"NoSuchElementException|ElementNotFound|no such element|Could not find element",
     "locator_broken", "Broken Locator / Element Not Found"),
    (r"StaleElementReferenceException|stale element|element is not attached",
     "locator_broken", "Stale Element Reference"),
    (r"ElementClickInterceptedException|element click intercepted|Other element would receive",
     "locator_broken", "Element Click Intercepted"),
    (r"TimeoutException|Timeout|timed out|waiting for.*exceeded",
     "timing_flaky", "Timeout / Flaky Timing"),
    (r"ElementNotInteractableException|element not interactable",
     "timing_flaky", "Element Not Interactable"),
    (r"AssertionError|Expected.*but got|assert.*failed|Assertion",
     "assertion_failure", "Assertion Failure"),
    (r"NavigationError|ERR_CONNECTION|net::ERR|page\.goto.*failed|navigation",
     "navigation_error", "Navigation Error"),
    (r"WebDriverException|SessionNotCreatedException|chrome not reachable|browser.*crash",
     "environment_issue", "Environment / Browser Issue"),
    (r"InvalidSelectorException|invalid selector|xpath.*syntax",
     "locator_broken", "Invalid Selector Syntax"),
    (r"FileNotFoundError|PermissionError|OSError",
     "environment_issue", "File System Error"),
    (r"KeyError|IndexError|TypeError|ValueError",
     "test_data_issue", "Test Data Issue"),
]


def classify_error(error_message: str) -> tuple[str, str]:
    """Return (category, label) for an error message."""
    if not error_message:
        return "unknown", "Unknown Error"
    for pattern, category, label in _ERROR_PATTERNS:
        if re.search(pattern, error_message, re.IGNORECASE):
            return category, label
    return "unknown", "Unknown Error"


def assess_severity(category: str, error_message: str) -> str:
    """Return severity level: critical / high / medium / low."""
    critical = {"environment_issue"}
    high = {"locator_broken", "navigation_error"}
    medium = {"timing_flaky", "assertion_failure"}
    if category in critical:
        return "critical"
    if category in high:
        return "high"
    if category in medium:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Code-snippet builders
# ---------------------------------------------------------------------------

def build_wait_snippet(xpath: str, executor_type: str) -> str:
    """Explicit-wait snippet for a given locator."""
    if executor_type == "playwright":
        return (
            f"# Playwright: Explicit wait\n"
            f"await page.locator('{xpath}').wait_for(state='visible', timeout=10000)\n"
            f"await page.locator('{xpath}').click()"
        )
    return (
        f"# Selenium: Explicit wait\n"
        f"element = WebDriverWait(driver, 10).until(\n"
        f'    EC.visibility_of_element_located((By.XPATH, "{xpath}"))\n'
        f")\nelement.click()"
    )


def build_retry_snippet(xpath: str, executor_type: str) -> str:
    """Retry-with-relocation snippet."""
    if executor_type == "playwright":
        return (
            f"# Playwright: Retry with re-location\n"
            f"for attempt in range(3):\n"
            f"    try:\n"
            f"        await page.locator('{xpath}').click()\n"
            f"        break\n"
            f"    except Exception:\n"
            f"        await page.wait_for_timeout(1000)"
        )
    return (
        f"# Selenium: Retry with stale element handling\n"
        f"for attempt in range(3):\n"
        f"    try:\n"
        f'        driver.find_element(By.XPATH, "{xpath}").click()\n'
        f"        break\n"
        f"    except StaleElementReferenceException:\n"
        f"        time.sleep(1)"
    )


def build_dynamic_wait_snippet(xpath: str, executor_type: str) -> str:
    """Dynamic-wait with polling snippet."""
    if executor_type == "playwright":
        return (
            f"# Playwright: Dynamic wait\n"
            f"await page.locator('{xpath}').wait_for(state='attached', timeout=15000)\n"
            f"await page.locator('{xpath}').click(timeout=5000)"
        )
    return (
        f"# Selenium: Dynamic wait with polling\n"
        f"wait = WebDriverWait(driver, 15, poll_frequency=0.5)\n"
        f'element = wait.until(EC.element_to_be_clickable((By.XPATH, "{xpath}")))\n'
        f"element.click()"
    )


def build_nav_retry_snippet(executor_type: str) -> str:
    """Navigation-retry snippet."""
    if executor_type == "playwright":
        return (
            "# Playwright: Navigation retry\n"
            "for attempt in range(3):\n"
            "    try:\n"
            "        await page.goto(url, wait_until='domcontentloaded', timeout=30000)\n"
            "        break\n"
            "    except Exception:\n"
            "        await page.wait_for_timeout(2000)"
        )
    return (
        "# Selenium: Navigation retry\n"
        "for attempt in range(3):\n"
        "    try:\n"
        "        driver.get(url)\n"
        "        WebDriverWait(driver, 10).until(\n"
        "            lambda d: d.execute_script('return document.readyState') == 'complete'\n"
        "        )\n"
        "        break\n"
        "    except Exception:\n"
        "        time.sleep(2)"
    )


# ---------------------------------------------------------------------------
# JSON / parsing helpers
# ---------------------------------------------------------------------------

def extract_json(raw_text: str) -> dict[str, Any]:
    """Best-effort extraction of a JSON object from LLM output."""
    cleaned = str(raw_text or "").strip()
    # Try direct parse
    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        pass
    # Try extracting from markdown code block
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            pass
    # Try finding first { ... }
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, ValueError):
            pass
    return {}


def parse_step_data(raw_json: Any) -> list[dict[str, Any]]:
    """Parse step_results JSON from a selenium_results row."""
    if isinstance(raw_json, list):
        return raw_json
    if isinstance(raw_json, str):
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                return parsed
        except (json.JSONDecodeError, ValueError):
            pass
    return []


# ---------------------------------------------------------------------------
# Flaw analysis on step data
# ---------------------------------------------------------------------------

def analyze_execution_flaws(steps: list[dict[str, Any]], result_id: str) -> list[dict[str, Any]]:
    """Walk step results and produce a list of flaw dicts."""
    flaws: list[dict[str, Any]] = []
    for step in steps:
        status = str(step.get("status") or "").upper()
        if status not in ("FAIL", "ERROR", "TIMEOUT"):
            continue
        error_msg = str(step.get("error_message") or step.get("error") or "")
        category, label = classify_error(error_msg)
        severity = assess_severity(category, error_msg)
        step_no = step.get("step_no") or step.get("step_number") or 0
        flaw = {
            "flaw_id": f"{result_id}_step{step_no}",
            "result_id": result_id,
            "step_no": step_no,
            "status": status,
            "category": category,
            "category_label": label,
            "severity": severity,
            "error_message": error_msg[:2000],
            "xpath": step.get("xpath") or step.get("locator") or "",
            "element_name": step.get("element_name") or "",
            "page_name": step.get("page") or step.get("page_name") or "",
            "action_type": step.get("action_type") or step.get("action") or "",
            "screenshot_before": step.get("before_screenshot") or "",
            "screenshot_after": step.get("after_screenshot") or "",
        }
        flaws.append(flaw)
    return flaws


# ---------------------------------------------------------------------------
# Code-technique solution generation
# ---------------------------------------------------------------------------

def generate_code_technique_solutions(
    *,
    category: str,
    xpath: str,
    executor_type: str,
) -> list[dict[str, Any]]:
    """Return a list of code-technique solution dicts based on flaw category."""
    solutions: list[dict[str, Any]] = []
    xt = executor_type or "selenium"

    if category == "locator_broken":
        solutions.append({
            "solution_id": "code_explicit_wait",
            "type": "code_technique",
            "title": "Add Explicit Wait Before Interaction",
            "description": "Use an explicit wait to ensure the element is visible before interacting.",
            "code_snippet": build_wait_snippet(xpath or "//XPATH", xt),
            "confidence": 0.85,
        })
        solutions.append({
            "solution_id": "code_retry_logic",
            "type": "code_technique",
            "title": "Add Retry Logic with Re-location",
            "description": "Retry the action with element re-location to handle stale references.",
            "code_snippet": build_retry_snippet(xpath or "//XPATH", xt),
            "confidence": 0.80,
        })

    elif category == "timing_flaky":
        solutions.append({
            "solution_id": "code_dynamic_wait",
            "type": "code_technique",
            "title": "Dynamic Wait with Polling",
            "description": "Use a dynamic wait with polling to handle timing issues.",
            "code_snippet": build_dynamic_wait_snippet(xpath or "//XPATH", xt),
            "confidence": 0.90,
        })
        solutions.append({
            "solution_id": "code_retry_logic",
            "type": "code_technique",
            "title": "Add Retry Logic",
            "description": "Retry the action multiple times with a delay.",
            "code_snippet": build_retry_snippet(xpath or "//XPATH", xt),
            "confidence": 0.75,
        })

    elif category == "navigation_error":
        solutions.append({
            "solution_id": "code_nav_retry",
            "type": "code_technique",
            "title": "Navigation Retry with Readiness Check",
            "description": "Retry navigation and verify page readiness.",
            "code_snippet": build_nav_retry_snippet(xt),
            "confidence": 0.85,
        })

    elif category == "assertion_failure":
        solutions.append({
            "solution_id": "code_explicit_wait",
            "type": "code_technique",
            "title": "Wait for Expected State Before Assertion",
            "description": "Ensure the element reaches the expected state before asserting.",
            "code_snippet": build_wait_snippet(xpath or "//XPATH", xt),
            "confidence": 0.70,
        })

    else:
        solutions.append({
            "solution_id": "code_explicit_wait",
            "type": "code_technique",
            "title": "Add Explicit Wait",
            "description": "Add an explicit wait as a general stability improvement.",
            "code_snippet": build_wait_snippet(xpath or "//XPATH", xt),
            "confidence": 0.60,
        })

    return solutions
