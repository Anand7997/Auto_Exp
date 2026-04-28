"""
Phase 4 – AI-assisted authoring & maintenance.

1. AI BRD summarization → draft business modules
2. AI locator healing with confidence scoring
3. AI failure triage (root-cause classification)
4. AI suggestions for impacted tests after UI changes
5. AI test case generation from requirement text, optionally enriched by screenshot OCR
"""

from __future__ import annotations

import json
import logging
import re
import traceback
from typing import Any

from ai.service import (
    AIServiceError,
    create_chat_completion,
    generate_test_value,
    get_brd_runtime_config,
)
from common.db import get_db_connection
from common.runtime_helpers import format_timestamp
from config import get_settings

logger = logging.getLogger(__name__)
_vision_service = None
_STEP_ACTIONS = {"NAVIGATE", "CLICK", "TYPE", "SELECT", "VERIFY", "WAIT", "SCROLL"}
_POSITIONAL_INDEXES = {
    "first": 1,
    "1st": 1,
    "one": 1,
    "second": 2,
    "2nd": 2,
    "two": 2,
    "third": 3,
    "3rd": 3,
    "three": 3,
    "fourth": 4,
    "4th": 4,
    "four": 4,
    "fifth": 5,
    "5th": 5,
    "five": 5,
}


def _is_timeout_error(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        name = type(current).__name__.lower()
        module = type(current).__module__.lower()
        message = str(current).lower()
        if "timeout" in name or "timeout" in module or "timed out" in message:
            return True
        current = current.__cause__ or current.__context__
    return False


def _format_ai_failure_reason(exc: BaseException) -> str:
    if _is_timeout_error(exc):
        return "AI analysis exceeded the configured timeout"
    text = str(exc).strip() or type(exc).__name__
    return f"AI analysis failed: {text[:220]}"


def _get_vision_service():
    global _vision_service
    if _vision_service is None:
        from ai.vision_service import VisionService

        _vision_service = VisionService()
    return _vision_service


# ---------------------------------------------------------------------------
# 1. AI BRD Summarization → Draft Business Modules
# ---------------------------------------------------------------------------

def ai_summarize_brd_to_modules(
    *,
    brd_text: str,
    project_name: str = "",
    max_modules: int = 8,
    selected_model: str | None = None,
) -> dict[str, Any]:
    """
    Sends the raw BRD text to the AI and asks it to produce a set of
    *draft* reusable business modules (name, description, steps outline).

    The caller is responsible for persisting (after human review).
    """
    if not brd_text or not brd_text.strip():
        raise AIServiceError("No BRD content provided for summarization")

    runtime_config = get_brd_runtime_config(selected_model)

    system_prompt = (
        "You are a senior QA architect. Given a BRD (Business Requirements Document), "
        "identify the key reusable business workflows and produce a JSON array of "
        "draft business modules that a test automation team can use.\n\n"
        "Each module must have: module_name, description, suggested_steps (array of "
        "{step_order, step_description, suggested_action_type, suggested_page_hint}).\n"
        "Focus on reusability — extract common journeys like login, search, checkout, form-fill.\n"
        "Return valid JSON only."
    )

    user_prompt = f"""
Analyze the following BRD content and extract up to {max_modules} reusable business modules.

Project: {project_name or "Unknown"}

BRD CONTENT (truncated to 12 000 chars):
{brd_text[:12000]}

OUTPUT JSON SHAPE:
{{
  "modules": [
    {{
      "module_name": "Login Flow",
      "description": "Standard user authentication workflow",
      "suggested_steps": [
        {{
          "step_order": 1,
          "step_description": "Navigate to login page",
          "suggested_action_type": "NAVIGATE",
          "suggested_page_hint": "Login Page"
        }}
      ]
    }}
  ],
  "summary": "Brief BRD summary in 2-3 sentences"
}}

RULES:
1. Return valid JSON only.
2. Up to {max_modules} modules.
3. Each module should have 3-8 steps.
4. suggested_action_type must be one of: NAVIGATE, CLICK, TYPE, SELECT, VERIFY, WAIT, SCROLL.
5. Do not invent fields outside the required shape.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=4000,
            selected_model=selected_model,
        )

        parsed = _extract_json(raw)
        modules = parsed.get("modules", [])
        brd_summary = parsed.get("summary", "")

        for idx, mod in enumerate(modules):
            mod.setdefault("module_name", f"Module {idx + 1}")
            mod.setdefault("description", "")
            mod.setdefault("suggested_steps", [])
            for step_idx, step in enumerate(mod["suggested_steps"]):
                step.setdefault("step_order", step_idx + 1)
                step.setdefault("suggested_action_type", "CLICK")
                step.setdefault("suggested_page_hint", "")

        return {
            "modules": modules,
            "brd_summary": brd_summary,
            "model_used": runtime_config.model,
            "module_count": len(modules),
        }
    except AIServiceError:
        raise
    except Exception as exc:
        logger.exception("AI BRD summarization failed")
        raise AIServiceError(f"BRD summarization failed: {exc}") from exc


# ---------------------------------------------------------------------------
# 1a. Vision-enhanced Test Case Generation
# ---------------------------------------------------------------------------

def ai_generate_test_case(
    *,
    requirement: str,
    screenshot: str | None = None,
    selected_model: str | None = None,
) -> dict[str, Any]:
    """Generate a structured test case from requirement text and optional screenshot OCR."""
    requirement = str(requirement or "").strip()
    if not requirement:
        raise AIServiceError("Requirement is required")

    runtime_config = get_brd_runtime_config(selected_model)
    vision_analysis: dict[str, Any] | None = None
    vision_warning = ""

    if screenshot:
        try:
            vision_analysis = _get_vision_service().analyze_screenshot_base64(str(screenshot))
        except Exception as exc:
            vision_warning = str(exc)
            logger.warning("Screenshot analysis skipped: %s", exc)

    system_prompt = (
        "You are a senior QA test designer. Generate one practical, automation-ready "
        "test case from a requirement. If screenshot observations are provided, use them "
        "to improve page names, UI elements, validation points, and expected results. "
        "Return valid JSON only."
    )

    screenshot_context = (
        json.dumps(vision_analysis, ensure_ascii=True, default=str)[:4000]
        if vision_analysis
        else "No usable screenshot analysis was provided."
    )

    user_prompt = f"""
Requirement:
{requirement[:6000]}

Screenshot observations:
{screenshot_context}

OUTPUT JSON SHAPE:
{{
  "name": "Short test case name",
  "description": "What this test validates",
  "priority": "High|Medium|Low",
  "type": "positive|negative|boundary|validation|regression",
  "preconditions": ["Required setup or state"],
  "test_steps": [
    {{
      "step_no": 1,
      "step_description": "Clear human-readable step",
      "page": "Page or screen name",
      "element_name": "UI element if applicable",
      "action_type": "NAVIGATE|CLICK|TYPE|SELECT|VERIFY|WAIT|SCROLL",
      "test_data": "Input value if applicable",
      "expected_result": "Observable pass/fail outcome"
    }}
  ],
  "expected_result": "Overall expected outcome",
  "automation_notes": ["Selector, data, timing, or assertion guidance"]
}}

RULES:
1. Return valid JSON only.
2. Produce exactly one test case.
3. Include 3 to 8 meaningful steps.
4. Use screenshot text only as supporting evidence; do not invent credentials, URLs, or hidden business rules.
5. Keep every expected result observable and testable.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=2200,
            selected_model=selected_model,
        )
        parsed = _extract_json(raw)
        steps = parsed.get("test_steps")
        if not isinstance(steps, list):
            steps = []

        normalized_steps: list[dict[str, Any]] = []
        for idx, step in enumerate(steps[:8], start=1):
            if not isinstance(step, dict):
                continue
            normalized_steps.append({
                "step_no": int(step.get("step_no") or idx),
                "step_description": str(step.get("step_description") or "").strip(),
                "page": str(step.get("page") or "").strip(),
                "element_name": str(step.get("element_name") or "").strip(),
                "action_type": _normalize_choice(
                    step.get("action_type"),
                    {"navigate", "click", "type", "select", "verify", "wait", "scroll"},
                    "verify",
                ).upper(),
                "test_data": str(step.get("test_data") or "").strip(),
                "expected_result": str(step.get("expected_result") or "").strip(),
            })

        if not normalized_steps:
            raise AIServiceError("AI did not return any test steps")

        return {
            "test_case": {
                "name": str(parsed.get("name") or "Generated Test Case").strip(),
                "description": str(parsed.get("description") or "").strip(),
                "priority": _normalize_choice(parsed.get("priority"), {"high", "medium", "low"}, "medium").title(),
                "type": _normalize_choice(
                    parsed.get("type"),
                    {"positive", "negative", "boundary", "validation", "regression"},
                    "positive",
                ),
                "preconditions": _string_list(parsed.get("preconditions")),
                "test_steps": normalized_steps,
                "expected_result": str(parsed.get("expected_result") or "").strip(),
                "automation_notes": _string_list(parsed.get("automation_notes")),
            },
            "used_vision": bool(vision_analysis),
            "vision_warning": vision_warning,
            "vision_analysis": vision_analysis,
            "model_used": runtime_config.model,
        }
    except AIServiceError:
        raise
    except Exception as exc:
        logger.exception("AI test case generation failed")
        raise AIServiceError(f"Test case generation failed: {exc}") from exc


# ---------------------------------------------------------------------------
# 1b. AI Test Step Generation for Workflow Orchestration
# ---------------------------------------------------------------------------

def ai_generate_test_steps(
    *,
    prompt: str,
    project_name: str = "",
    module_name: str = "",
    testcase_name: str = "",
    known_page_objects: list[dict[str, Any]] | None = None,
    selected_model: str | None = None,
    source_label: str = "Natural language prompt",
) -> dict[str, Any]:
    prompt = str(prompt or "").strip()
    if not prompt:
        raise AIServiceError("Prompt is required to generate test steps")

    runtime_config = get_brd_runtime_config(selected_model)
    catalog = known_page_objects or []
    catalog_summary = _summarize_page_object_catalog(catalog)

    system_prompt = (
        "You are a senior QA automation architect. Convert requirements into automation-ready "
        "test steps that can be persisted directly into a test-step repository. Reuse the supplied "
        "page and object names whenever possible. Return valid JSON only."
    )

    user_prompt = f"""
Project: {project_name or "Unknown"}
Module: {module_name or "Unknown"}
Test Case: {testcase_name or "Unknown"}
Input Source: {source_label}

KNOWN PAGE OBJECT REPOSITORY:
{catalog_summary}

REQUIREMENT / INSTRUCTIONS:
{_compact_requirement_text(prompt, limit=9000)}

OUTPUT JSON:
{{
  "steps": [
    {{
      "step_no": 1,
      "test_step_description": "Human-readable action",
      "page": "Page name from repository when possible",
      "element_name": "Object name from repository when possible",
      "action_type": "NAVIGATE|CLICK|TYPE|SELECT|VERIFY|WAIT|SCROLL",
      "values": "Input or selection value when applicable",
      "expected_result": "Observable result",
      "assertion_type": "Optional assertion label",
      "secondary_action": "Optional follow-up action",
      "secondary_value": "Optional follow-up value",
      "positional_hint": "first|second|third|4th|5th or empty",
      "confidence": 0.84
    }}
  ],
  "warnings": ["Optional warning"],
  "confidence_score": 0.81
}}

RULES:
1. Return valid JSON only.
2. Generate 3 to 10 steps.
3. Prefer page and object names from the KNOWN PAGE OBJECT REPOSITORY.
4. When the step refers to repeated UI elements, set positional_hint.
5. Keep expected_result observable and concise.
6. Do not invent hidden credentials or business rules.
7. action_type must be one of: NAVIGATE, CLICK, TYPE, SELECT, VERIFY, WAIT, SCROLL.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=2800,
            selected_model=selected_model,
        )
        parsed = _extract_json(raw)
        raw_steps = parsed.get("steps", [])
        if not isinstance(raw_steps, list):
            raw_steps = []

        normalized_steps = _normalize_generated_steps(
            raw_steps,
            known_page_objects=catalog,
            selected_model=selected_model,
        )
        if not normalized_steps:
            raise AIServiceError("AI did not return any usable test steps")

        warnings = _string_list(parsed.get("warnings"))
        if not catalog:
            warnings.append("No page-object repository entries were available, so locator enrichment was limited.")
        elif any(not str(step.get("xpath") or "").strip() for step in normalized_steps):
            warnings.append("Some steps could not be matched to a stored page object and may need locator review.")

        raw_confidence = parsed.get("confidence_score")
        if isinstance(raw_confidence, (int, float)):
            confidence_score = max(0.0, min(1.0, float(raw_confidence)))
        else:
            confidence_score = round(
                sum(float(step.get("confidence") or 0.0) for step in normalized_steps) / len(normalized_steps),
                4,
            )

        return {
            "steps": normalized_steps,
            "warnings": list(dict.fromkeys(warnings)),
            "confidence_score": confidence_score,
            "model_used": runtime_config.model,
        }
    except AIServiceError:
        raise
    except Exception as exc:
        logger.exception("AI test step generation failed")
        raise AIServiceError(f"Test step generation failed: {exc}") from exc


# ---------------------------------------------------------------------------
# 1c. AI Requirement & Feasibility Analysis
# ---------------------------------------------------------------------------

def ai_analyze_requirement_feasibility(
    *,
    brd_text: str,
    project_name: str = "",
    selected_model: str | None = None,
) -> dict[str, Any]:
    """
    Produces a senior QA/automation feasibility review for a BRD.

    The output is intentionally structured so the UI can render scorecards,
    gaps, risks, and downstream test-design recommendations.
    """
    if not brd_text or not brd_text.strip():
        raise AIServiceError("No BRD content provided for feasibility analysis")

    runtime_config = get_brd_runtime_config(selected_model)

    system_prompt = (
        "You are a principal QA architect and automation feasibility analyst. "
        "Evaluate requirements like a review board: clarity, testability, technical feasibility, "
        "automation readiness, dependencies, risks, acceptance criteria, gaps, and edge cases. "
        "Be specific and practical. Return valid JSON only."
    )

    brd_excerpt = _compact_requirement_text(brd_text, limit=9000)

    user_prompt = f"""
Analyze this BRD for requirement quality and feasibility.

Project: {project_name or "Unknown"}

BRD CONTENT (compacted to 9 000 chars):
{brd_excerpt}

OUTPUT JSON SHAPE:
{{
  "executive_summary": "3-5 sentence decision-grade summary",
  "overall_recommendation": "proceed|needs_clarification|not_feasible_yet",
  "overall_score": 82,
  "scorecards": {{
    "requirement_quality": {{"score": 80, "level": "high", "reason": "Clear reason"}},
    "technical_feasibility": {{"score": 75, "level": "medium", "reason": "Clear reason"}},
    "automation_feasibility": {{"score": 70, "level": "medium", "reason": "Clear reason"}},
    "testability": {{"score": 85, "level": "high", "reason": "Clear reason"}},
    "risk": {{"score": 35, "level": "medium", "reason": "Lower score means lower risk"}}
  }},
  "requirements": [
    {{
      "id": "REQ-001",
      "title": "Short title",
      "description": "Requirement summary",
      "priority": "must|should|could",
      "quality": "clear|ambiguous|incomplete|conflicting",
      "testability": "high|medium|low",
      "automation_feasibility": "high|medium|low",
      "risk_level": "critical|high|medium|low",
      "missing_acceptance_criteria": ["Specific missing pass/fail condition"],
      "dependencies": ["API, UI, data, role, integration, environment dependency"],
      "suggested_acceptance_criteria": ["Given/When/Then or measurable pass/fail condition"],
      "suggested_test_scenarios": ["Positive, negative, boundary, permission, integration scenario"],
      "edge_cases": ["Concrete edge case"],
      "clarifying_questions": ["Question stakeholders must answer"]
    }}
  ],
  "cross_cutting": {{
    "non_functional_requirements": ["Performance/security/accessibility/reliability concern"],
    "data_needs": ["Specific test data required"],
    "environment_needs": ["Specific environment or integration setup"],
    "automation_blockers": ["Selector, data, environment, captcha, external dependency blocker"],
    "regression_impact": ["Areas likely to need regression"]
  }},
  "top_risks": [
    {{"risk": "Concrete risk", "impact": "high|medium|low", "mitigation": "Actionable mitigation"}}
  ],
  "next_actions": ["Most important next action"]
}}

RULES:
1. Return valid JSON only.
2. Scores are integers from 0 to 100.
3. scorecards.*.level must be critical, high, medium, or low.
4. risk score means risk severity, where 100 is highest risk.
5. Requirements should be extracted from the BRD, not invented.
6. If IDs are missing, create stable IDs like REQ-001.
7. Use concrete findings; do not use placeholders such as TBD, N/A, unknown, or varies.
8. Return no more than 12 requirements and no more than 4 items in each nested list.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=2800,
            selected_model=selected_model,
            timeout_seconds=get_settings().ai.feasibility_timeout_seconds,
        )
        parsed = _extract_json(raw)

        scorecards = parsed.get("scorecards") if isinstance(parsed.get("scorecards"), dict) else {}
        normalized_scorecards: dict[str, dict[str, Any]] = {}
        for key in [
            "requirement_quality",
            "technical_feasibility",
            "automation_feasibility",
            "testability",
            "risk",
        ]:
            card = scorecards.get(key) if isinstance(scorecards.get(key), dict) else {}
            score = _coerce_score(card.get("score"), 50)
            level = str(card.get("level") or _level_from_score(score)).lower()
            if level not in {"critical", "high", "medium", "low"}:
                level = _level_from_score(score)
            normalized_scorecards[key] = {
                "score": score,
                "level": level,
                "reason": str(card.get("reason") or ""),
            }

        requirements = parsed.get("requirements")
        if not isinstance(requirements, list):
            requirements = []
        normalized_requirements: list[dict[str, Any]] = []
        for idx, req in enumerate(requirements[:30], start=1):
            if not isinstance(req, dict):
                continue
            normalized_requirements.append({
                "id": str(req.get("id") or f"REQ-{idx:03d}"),
                "title": str(req.get("title") or f"Requirement {idx}"),
                "description": str(req.get("description") or ""),
                "priority": _normalize_choice(req.get("priority"), {"must", "should", "could"}, "should"),
                "quality": _normalize_choice(req.get("quality"), {"clear", "ambiguous", "incomplete", "conflicting"}, "incomplete"),
                "testability": _normalize_choice(req.get("testability"), {"high", "medium", "low"}, "medium"),
                "automation_feasibility": _normalize_choice(req.get("automation_feasibility"), {"high", "medium", "low"}, "medium"),
                "risk_level": _normalize_choice(req.get("risk_level"), {"critical", "high", "medium", "low"}, "medium"),
                "missing_acceptance_criteria": _string_list(req.get("missing_acceptance_criteria")),
                "dependencies": _string_list(req.get("dependencies")),
                "suggested_acceptance_criteria": _string_list(req.get("suggested_acceptance_criteria")),
                "suggested_test_scenarios": _string_list(req.get("suggested_test_scenarios")),
                "edge_cases": _string_list(req.get("edge_cases")),
                "clarifying_questions": _string_list(req.get("clarifying_questions")),
            })

        cross_cutting = parsed.get("cross_cutting") if isinstance(parsed.get("cross_cutting"), dict) else {}
        top_risks = parsed.get("top_risks") if isinstance(parsed.get("top_risks"), list) else []

        return {
            "executive_summary": str(parsed.get("executive_summary") or ""),
            "overall_recommendation": _normalize_choice(
                parsed.get("overall_recommendation"),
                {"proceed", "needs_clarification", "not_feasible_yet"},
                "needs_clarification",
            ),
            "overall_score": _coerce_score(parsed.get("overall_score"), 50),
            "scorecards": normalized_scorecards,
            "requirements": normalized_requirements,
            "cross_cutting": {
                "non_functional_requirements": _string_list(cross_cutting.get("non_functional_requirements")),
                "data_needs": _string_list(cross_cutting.get("data_needs")),
                "environment_needs": _string_list(cross_cutting.get("environment_needs")),
                "automation_blockers": _string_list(cross_cutting.get("automation_blockers")),
                "regression_impact": _string_list(cross_cutting.get("regression_impact")),
            },
            "top_risks": [
                {
                    "risk": str(item.get("risk") or ""),
                    "impact": _normalize_choice(item.get("impact"), {"high", "medium", "low"}, "medium"),
                    "mitigation": str(item.get("mitigation") or ""),
                }
                for item in top_risks[:12]
                if isinstance(item, dict)
            ],
            "next_actions": _string_list(parsed.get("next_actions")),
            "model_used": runtime_config.model,
        }
    except Exception as exc:
        failure_reason = _format_ai_failure_reason(exc)
        logger.warning("AI feasibility analysis unavailable; using local fallback: %s", failure_reason)
        return _fallback_requirement_feasibility(
            brd_text=brd_text,
            project_name=project_name,
            model_used=f"{runtime_config.model} (fallback)",
            error=failure_reason,
        )


# ---------------------------------------------------------------------------
# 2. AI Locator Healing with Confidence Scoring
# ---------------------------------------------------------------------------

def ai_heal_locator(
    *,
    page_name: str,
    object_name: str,
    current_xpath: str,
    page_html_snippet: str = "",
    error_message: str = "",
    selected_model: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> dict[str, Any]:
    """
    Given a broken locator, ask the AI to suggest healed alternatives
    with a confidence score (0.0–1.0).

    The result is *never* auto-applied — the human reviews and accepts.
    """
    runtime_config = get_brd_runtime_config(selected_model)

    system_prompt = (
        "You are a web automation locator specialist. A test locator has broken. "
        "Suggest up to 3 healed XPath/CSS alternatives ranked by confidence (0.0–1.0). "
        "Return valid JSON only."
    )

    user_prompt = f"""
The following locator is broken:

Page: {page_name}
Object Name: {object_name}
Current XPath: {current_xpath}
Error: {error_message[:500] if error_message else "Element not found"}
Page HTML Snippet (partial): {page_html_snippet[:3000] if page_html_snippet else "Not provided"}

Produce healed locator suggestions.

OUTPUT JSON:
{{
  "suggestions": [
    {{
      "xpath": "//button[@data-testid='submit-btn']",
      "css_selector": "button[data-testid='submit-btn']",
      "confidence": 0.85,
      "reasoning": "The element appears to have a stable data-testid attribute",
      "strategy": "data-testid"
    }}
  ],
  "root_cause_guess": "The element ID was dynamically generated and changed after a deploy"
}}

RULES:
1. Return valid JSON only.
2. Each suggestion must have xpath, confidence (0.0–1.0), reasoning.
3. Rank by confidence descending.
4. Do NOT return the same xpath that was passed in.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=2000,
            selected_model=selected_model,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        parsed = _extract_json(raw)
        suggestions = parsed.get("suggestions", [])

        for s in suggestions:
            s["confidence"] = max(0.0, min(1.0, float(s.get("confidence", 0.5))))
            s.setdefault("xpath", "")
            s.setdefault("css_selector", "")
            s.setdefault("reasoning", "")
            s.setdefault("strategy", "unknown")

        suggestions.sort(key=lambda s: s["confidence"], reverse=True)

        return {
            "page_name": page_name,
            "object_name": object_name,
            "original_xpath": current_xpath,
            "suggestions": suggestions[:3],
            "root_cause_guess": parsed.get("root_cause_guess", ""),
            "model_used": runtime_config.model,
            "auto_applied": False,
        }
    except AIServiceError:
        raise
    except Exception as exc:
        if _is_timeout_error(exc):
            logger.warning("AI locator healing timed out")
            raise AIServiceError("Locator healing timed out") from exc
        logger.exception("AI locator healing failed")
        raise AIServiceError(f"Locator healing failed: {exc}") from exc


# ---------------------------------------------------------------------------
# 3. AI Failure Triage
# ---------------------------------------------------------------------------

_TRIAGE_CATEGORIES = [
    "locator_broken",
    "timing_flaky",
    "environment_issue",
    "test_data_issue",
    "application_bug",
    "network_error",
    "infrastructure",
    "unknown",
]


def ai_triage_failure(
    *,
    testcase_name: str,
    error_message: str,
    step_details: Any = None,
    executor_type: str = "selenium",
    recent_history: list[dict[str, Any]] | None = None,
    selected_model: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> dict[str, Any]:
    """
    Classify a test failure into a root-cause category and suggest a fix.
    """
    runtime_config = get_brd_runtime_config(selected_model)

    step_context = ""
    if step_details:
        parsed_steps = step_details if isinstance(step_details, list) else _safe_json(step_details)
        failed_steps = [s for s in (parsed_steps or []) if str(s.get("status", "")).upper() == "FAIL"]
        if failed_steps:
            step_context = json.dumps(failed_steps[:5], default=str)[:2000]

    history_context = ""
    if recent_history:
        last_5 = recent_history[:5]
        history_context = ", ".join(
            f"{h.get('status', '?')} on {h.get('created_date', '?')}" for h in last_5
        )

    system_prompt = (
        "You are a test failure analysis AI. Classify the root cause of a test failure "
        "and suggest a concrete fix. Return valid JSON only."
    )

    user_prompt = f"""
Test Case: {testcase_name}
Executor: {executor_type}
Error Message: {error_message[:1500]}
Failed Step Details: {step_context or "Not available"}
Recent Run History: {history_context or "Not available"}

Classify the failure and suggest a fix.

VALID CATEGORIES: {', '.join(_TRIAGE_CATEGORIES)}

OUTPUT JSON:
{{
  "category": "locator_broken",
  "confidence": 0.82,
  "summary": "One-line human-readable summary",
  "root_cause": "Detailed explanation",
  "suggested_fix": "Concrete actionable suggestion",
  "is_flaky": false,
  "severity": "high"
}}

RULES:
1. Return valid JSON only.
2. category must be one of the valid categories above.
3. confidence between 0.0 and 1.0.
4. severity must be one of: critical, high, medium, low.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=1500,
            selected_model=selected_model,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        parsed = _extract_json(raw)

        category = str(parsed.get("category", "unknown")).lower()
        if category not in _TRIAGE_CATEGORIES:
            category = "unknown"

        return {
            "testcase_name": testcase_name,
            "category": category,
            "confidence": max(0.0, min(1.0, float(parsed.get("confidence", 0.5)))),
            "summary": str(parsed.get("summary", "")),
            "root_cause": str(parsed.get("root_cause", "")),
            "suggested_fix": str(parsed.get("suggested_fix", "")),
            "is_flaky": bool(parsed.get("is_flaky", False)),
            "severity": str(parsed.get("severity", "medium")),
            "model_used": runtime_config.model,
        }
    except AIServiceError:
        raise
    except Exception as exc:
        if _is_timeout_error(exc):
            logger.warning("AI failure triage timed out")
            raise AIServiceError("Failure triage timed out") from exc
        logger.exception("AI failure triage failed")
        raise AIServiceError(f"Failure triage failed: {exc}") from exc


# ---------------------------------------------------------------------------
# 4. AI Suggestions for Impacted Tests After UI Changes
# ---------------------------------------------------------------------------

def ai_suggest_impacted_tests(
    *,
    page_name: str,
    changed_objects: list[dict[str, Any]],
    selected_model: str | None = None,
) -> dict[str, Any]:
    """
    After a page-object change, ask AI to summarize impact and suggest
    which tests need attention.

    ``changed_objects`` should be a list of
    {object_name, old_xpath, new_xpath, affected_testcase_count, module_usage_count}.
    """
    runtime_config = get_brd_runtime_config(selected_model)

    # Also pull live DB data about impacted compositions
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        impacted_tc_names: list[str] = []
        for obj in changed_objects:
            obj_name = obj.get("object_name", "")
            if not obj_name:
                continue
            cursor.execute(
                """
                SELECT DISTINCT tc.name
                FROM ReusableBusinessModuleSteps step_ref
                INNER JOIN TestCaseCompositionItems item ON item.business_module_id = step_ref.business_module_id
                INNER JOIN TestCaseCompositions comp ON comp.id = item.composition_id
                INNER JOIN TestCases tc ON tc.id = comp.testcase_id
                WHERE step_ref.object_name = ? OR step_ref.page_name = ?
                """,
                (obj_name, page_name),
            )
            for row in cursor.fetchall():
                if row[0] and row[0] not in impacted_tc_names:
                    impacted_tc_names.append(row[0])
    finally:
        conn.close()

    changes_summary = json.dumps(changed_objects[:20], default=str)[:3000]

    system_prompt = (
        "You are a QA impact analyst. UI locators on a page have changed. "
        "Analyze the changes and recommend which test cases need review or update. "
        "Return valid JSON only."
    )

    user_prompt = f"""
Page: {page_name}
Changed Objects: {changes_summary}
Known Impacted Test Cases (from composition data): {json.dumps(impacted_tc_names[:30])}

Analyze the impact and provide recommendations.

OUTPUT JSON:
{{
  "impact_summary": "Brief summary of the change impact",
  "risk_level": "high",
  "recommendations": [
    {{
      "testcase_name": "Test Case Name",
      "action": "review|rerun|update_locator|no_action",
      "reason": "Why this test is affected",
      "priority": "high|medium|low"
    }}
  ],
  "general_advice": "Any general maintenance advice"
}}

RULES:
1. Return valid JSON only.
2. risk_level: critical, high, medium, low.
3. action must be one of: review, rerun, update_locator, no_action.
"""

    try:
        raw = create_chat_completion(
            system_prompt,
            user_prompt,
            max_tokens=2500,
            selected_model=selected_model,
        )
        parsed = _extract_json(raw)

        recommendations = parsed.get("recommendations", [])
        for rec in recommendations:
            rec.setdefault("action", "review")
            rec.setdefault("priority", "medium")
            rec.setdefault("reason", "")

        return {
            "page_name": page_name,
            "changed_object_count": len(changed_objects),
            "known_impacted_testcases": impacted_tc_names,
            "impact_summary": str(parsed.get("impact_summary", "")),
            "risk_level": str(parsed.get("risk_level", "medium")),
            "recommendations": recommendations,
            "general_advice": str(parsed.get("general_advice", "")),
            "model_used": runtime_config.model,
        }
    except AIServiceError:
        raise
    except Exception as exc:
        logger.exception("AI impact suggestion failed")
        raise AIServiceError(f"Impact suggestion failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _normalize_generated_steps(
    raw_steps: list[Any],
    *,
    known_page_objects: list[dict[str, Any]],
    selected_model: str | None = None,
) -> list[dict[str, Any]]:
    normalized_steps: list[dict[str, Any]] = []
    for idx, step in enumerate(raw_steps[:12], start=1):
        if not isinstance(step, dict):
            continue

        description = str(step.get("test_step_description") or step.get("description") or "").strip()
        if not description:
            continue

        page = str(step.get("page") or "").strip()
        element_name = str(step.get("element_name") or "").strip()
        action_type = _infer_action_type(step.get("action_type"), description)
        positional_hint = _normalize_positional_hint(
            step.get("positional_hint") or _infer_positional_hint(description, element_name)
        )
        match = _match_page_object(
            known_page_objects,
            page_name=page,
            element_name=element_name,
            step_description=description,
            action_type=action_type,
        )

        browser_url = ""
        xpath = str(step.get("xpath") or "").strip()
        if match:
            page = str(match.get("page_name") or page).strip()
            browser_url = str(match.get("browser_url") or "").strip()
            if not element_name and not bool(match.get("is_browser")):
                element_name = str(match.get("object_name") or "").strip()
            if bool(match.get("is_browser")) and action_type == "NAVIGATE":
                element_name = "BROWSER"
            if not xpath:
                xpath = str(match.get("xpath") or "").strip()

        if positional_hint and xpath:
            xpath = _apply_positional_hint_to_xpath(xpath, positional_hint)

        values = str(step.get("values") or step.get("value") or "").strip()
        if not values:
            values = _derive_step_value(
                description=description,
                element_name=element_name,
                action_type=action_type,
                page=page,
                browser_url=browser_url,
                selected_model=selected_model,
            )

        expected_result = str(step.get("expected_result") or "").strip()
        if not expected_result:
            expected_result = _derive_expected_result(
                description=description,
                action_type=action_type,
                page=page,
                element_name=element_name,
                values=values,
            )

        assertion_type = str(step.get("assertion_type") or "").strip()
        if not assertion_type and action_type == "VERIFY":
            assertion_type = "VISIBLE"

        confidence = _derive_step_confidence(
            raw_confidence=step.get("confidence"),
            page=page,
            element_name=element_name,
            xpath=xpath,
            action_type=action_type,
            values=values,
        )

        normalized_steps.append({
            "step_no": int(step.get("step_no") or idx),
            "test_step_description": description,
            "page": page,
            "element_name": element_name,
            "action_type": action_type,
            "assertion_type": assertion_type,
            "secondary_action": str(step.get("secondary_action") or "").strip() or None,
            "secondary_value": str(step.get("secondary_value") or "").strip() or None,
            "xpath": xpath,
            "values": values,
            "expected_result": expected_result,
            "confidence": confidence,
            "positional_hint": positional_hint,
        })

    return normalized_steps


def _summarize_page_object_catalog(page_objects: list[dict[str, Any]]) -> str:
    if not page_objects:
        return "No saved pages or objects were provided."

    grouped: dict[str, list[str]] = {}
    browser_pages: dict[str, str] = {}
    for item in page_objects[:250]:
        page_name = str(item.get("page_name") or "").strip()
        object_name = str(item.get("object_name") or "").strip()
        if not page_name:
            continue
        if str(item.get("browser_url") or "").strip():
            browser_pages[page_name] = str(item.get("browser_url") or "").strip()
        if object_name and object_name != "BROWSER":
            grouped.setdefault(page_name, [])
            if object_name not in grouped[page_name]:
                grouped[page_name].append(object_name)

    parts: list[str] = []
    for page_name in sorted(set(grouped) | set(browser_pages)):
        objects = grouped.get(page_name, [])
        browser_url = browser_pages.get(page_name)
        browser_text = f" Browser URL: {browser_url}." if browser_url else ""
        object_text = ", ".join(objects[:10]) if objects else "No named objects"
        parts.append(f"- {page_name}:{browser_text} Objects: {object_text}")
    return "\n".join(parts[:60])


def _match_page_object(
    known_page_objects: list[dict[str, Any]],
    *,
    page_name: str,
    element_name: str,
    step_description: str,
    action_type: str,
) -> dict[str, Any] | None:
    if not known_page_objects:
        return None

    normalized_page = _normalize_lookup_key(page_name)
    normalized_element = _normalize_lookup_key(element_name)
    description_tokens = _tokenize_for_lookup(f"{element_name} {step_description}")

    candidates: list[tuple[int, dict[str, Any]]] = []
    for item in known_page_objects:
        candidate_page = str(item.get("page_name") or "").strip()
        candidate_object = str(item.get("object_name") or "").strip()
        is_browser = bool(item.get("is_browser"))
        if action_type == "NAVIGATE" and not is_browser:
            continue
        if action_type != "NAVIGATE" and is_browser:
            continue

        score = 0
        page_key = _normalize_lookup_key(candidate_page)
        object_key = _normalize_lookup_key(candidate_object)
        object_tokens = _tokenize_for_lookup(candidate_object)

        if normalized_page and page_key == normalized_page:
            score += 9
        elif normalized_page and normalized_page in page_key:
            score += 6
        elif not normalized_page and any(token in _tokenize_for_lookup(candidate_page) for token in description_tokens):
            score += 3

        if normalized_element and object_key == normalized_element:
            score += 12
        elif normalized_element and (normalized_element in object_key or object_key in normalized_element):
            score += 8

        overlap = len(description_tokens & object_tokens)
        score += min(overlap * 2, 6)

        if action_type == "NAVIGATE" and score >= 3:
            score += 4

        if score > 0:
            candidates.append((score, item))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_match = candidates[0]
    return best_match if best_score >= 5 else None


def _infer_action_type(raw_action: Any, description: str) -> str:
    normalized = str(raw_action or "").strip().upper()
    if normalized in _STEP_ACTIONS:
        return normalized

    lowered = description.lower()
    if any(keyword in lowered for keyword in ["open ", "launch ", "navigate", "go to", "visit "]):
        return "NAVIGATE"
    if any(keyword in lowered for keyword in ["enter ", "type ", "input ", "fill "]):
        return "TYPE"
    if any(keyword in lowered for keyword in ["select ", "choose ", "pick "]):
        return "SELECT"
    if any(keyword in lowered for keyword in ["verify", "validate", "assert", "check", "ensure"]):
        return "VERIFY"
    if "wait" in lowered:
        return "WAIT"
    if "scroll" in lowered:
        return "SCROLL"
    return "CLICK"


def _infer_positional_hint(description: str, element_name: str) -> str:
    text = f"{description} {element_name}".lower()
    for token, index in _POSITIONAL_INDEXES.items():
        if re.search(rf"\b{re.escape(token)}\b", text):
            return token if index > 3 else {1: "first", 2: "second", 3: "third"}[index]

    match = re.search(r"\b(\d+)(?:st|nd|rd|th)\b", text)
    if match:
        return match.group(0)
    return ""


def _normalize_positional_hint(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if text in _POSITIONAL_INDEXES:
        index = _POSITIONAL_INDEXES[text]
        return {1: "first", 2: "second", 3: "third"}.get(index, text)
    return text


def _positional_hint_to_index(positional_hint: str) -> int | None:
    if not positional_hint:
        return None
    lowered = positional_hint.lower().strip()
    if lowered in _POSITIONAL_INDEXES:
        return _POSITIONAL_INDEXES[lowered]
    match = re.search(r"(\d+)", lowered)
    if match:
        return max(1, int(match.group(1)))
    return None


def _apply_positional_hint_to_xpath(xpath: str, positional_hint: str) -> str:
    index = _positional_hint_to_index(positional_hint)
    cleaned = str(xpath or "").strip()
    if not index or not cleaned or cleaned.upper() == "N/A":
        return cleaned
    if re.search(r"\)\[\d+\]$", cleaned):
        return cleaned
    return f"({cleaned})[{index}]"


def _derive_step_value(
    *,
    description: str,
    element_name: str,
    action_type: str,
    page: str,
    browser_url: str,
    selected_model: str | None = None,
) -> str:
    if action_type == "NAVIGATE":
        extracted_url = re.search(r"https?://\S+", description)
        if extracted_url:
            return extracted_url.group(0).rstrip(".,)")
        return browser_url

    if action_type not in {"TYPE", "SELECT"}:
        return ""

    hint = f"{element_name} {description}".lower()
    heuristic_pairs = [
        (["email"], "qa.talyst@example.com"),
        (["password", "passcode"], "P@ssw0rd!"),
        (["otp", "one time password"], "123456"),
        (["phone", "mobile"], "9876543210"),
        (["pin", "zipcode", "postal"], "560001"),
        (["date"], "2026-05-15"),
        (["origin", "from city", "departure"], "Bengaluru"),
        (["destination", "to city", "arrival"], "Mumbai"),
        (["search"], "automation sample"),
        (["name", "full name"], "QA Talyst User"),
        (["username", "user id"], "qa.talyst.user"),
        (["count", "quantity", "traveller", "passenger", "adult"], "2"),
        (["amount", "price", "fare"], "1000"),
        (["code"], "AUTO123"),
    ]
    for keywords, value in heuristic_pairs:
        if any(keyword in hint for keyword in keywords):
            return value

    try:
        value, _model = generate_test_value(
            element_name=element_name,
            test_step_description=description,
            action_type=action_type,
            page=page,
            selected_model=selected_model,
        )
        return value
    except Exception:
        return ""


def _derive_expected_result(
    *,
    description: str,
    action_type: str,
    page: str,
    element_name: str,
    values: str,
) -> str:
    target = element_name or page or "the application"
    if action_type == "NAVIGATE":
        return f"{page or 'The target page'} opens successfully."
    if action_type == "TYPE":
        value_text = f'"{values}" ' if values else ""
        return f"{value_text}is entered into {target}."
    if action_type == "SELECT":
        value_text = f'"{values}" ' if values else ""
        return f"{value_text}is selected for {target}."
    if action_type == "VERIFY":
        return f"The expected state for {target} is visible and matches the requirement."
    if action_type == "WAIT":
        return f"{target} is ready for the next automation step."
    if action_type == "SCROLL":
        return f"The relevant section containing {target} is visible."
    if description:
        return f"{target} responds correctly after the action is performed."
    return "The step completes successfully."


def _derive_step_confidence(
    *,
    raw_confidence: Any,
    page: str,
    element_name: str,
    xpath: str,
    action_type: str,
    values: str,
) -> float:
    if isinstance(raw_confidence, (int, float)):
        return round(max(0.0, min(1.0, float(raw_confidence))), 4)

    confidence = 0.52
    if page:
        confidence += 0.12
    if element_name:
        confidence += 0.14
    if xpath:
        confidence += 0.14
    if action_type in {"TYPE", "SELECT", "NAVIGATE"} and values:
        confidence += 0.08
    return round(min(confidence, 0.97), 4)


def _normalize_lookup_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _tokenize_for_lookup(value: Any) -> set[str]:
    return {token for token in _normalize_lookup_key(value).split() if token}

def _extract_json(raw_text: str) -> dict[str, Any]:
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    if cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()
    if not cleaned:
        raise AIServiceError("AI returned empty response")
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1
        if start == -1 or end <= start:
            raise AIServiceError(f"Invalid JSON from AI: {cleaned[:200]}")
        return json.loads(cleaned[start:end])


def _safe_json(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _compact_requirement_text(text: str, limit: int = 9000) -> str:
    cleaned_lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in str(text or "").splitlines()
        if re.sub(r"\s+", " ", line).strip()
    ]
    compacted = "\n".join(cleaned_lines)
    if len(compacted) <= limit:
        return compacted
    head = compacted[: int(limit * 0.7)]
    tail = compacted[-int(limit * 0.3):]
    return f"{head}\n\n--- Middle content omitted for faster analysis ---\n\n{tail}"


def _fallback_requirement_feasibility(
    *,
    brd_text: str,
    project_name: str,
    model_used: str,
    error: str = "",
) -> dict[str, Any]:
    candidates = _extract_requirement_candidates(brd_text)
    vague_terms = ["fast", "quick", "easy", "user-friendly", "secure", "robust", "seamless", "appropriate"]
    lower_text = brd_text.lower()
    vague_hits = sorted({term for term in vague_terms if term in lower_text})
    has_acceptance = _contains_any(lower_text, ["acceptance criteria", "given ", "when ", "then ", "expected result", "shall"])
    has_nfr = _contains_any(lower_text, ["performance", "security", "accessibility", "availability", "reliability", "response time"])
    has_roles = _contains_any(lower_text, ["admin", "user", "role", "permission", "access"])
    has_integrations = _contains_any(lower_text, ["api", "integration", "third-party", "payment", "email", "sms", "service"])

    requirement_quality_score = 72
    if vague_hits:
        requirement_quality_score -= min(18, len(vague_hits) * 4)
    if not has_acceptance:
        requirement_quality_score -= 12
    if len(candidates) < 3:
        requirement_quality_score -= 8

    technical_score = 74 - (8 if has_integrations else 0)
    automation_score = 70 - (10 if not has_acceptance else 0) - (6 if has_integrations else 0)
    testability_score = 76 - (12 if not has_acceptance else 0) - (6 if vague_hits else 0)
    risk_score = 38 + (14 if not has_acceptance else 0) + (10 if has_integrations else 0) + (8 if vague_hits else 0)

    normalized_requirements: list[dict[str, Any]] = []
    for idx, candidate in enumerate(candidates[:10], start=1):
        item_lower = candidate.lower()
        depends = []
        if has_roles or _contains_any(item_lower, ["role", "permission", "access", "login"]):
            depends.append("Role and permission matrix")
        if has_integrations or _contains_any(item_lower, ["api", "service", "integration"]):
            depends.append("Stable integration/API contract")
        if _contains_any(item_lower, ["data", "record", "form", "field", "upload"]):
            depends.append("Representative test data")
        if not depends:
            depends.append("Reviewed UI flow and expected result")

        normalized_requirements.append({
            "id": f"REQ-{idx:03d}",
            "title": candidate[:80],
            "description": candidate,
            "priority": "must" if idx <= 3 else "should",
            "quality": "ambiguous" if any(term in item_lower for term in vague_terms) else ("incomplete" if not has_acceptance else "clear"),
            "testability": "medium" if not has_acceptance else "high",
            "automation_feasibility": "medium",
            "risk_level": "high" if not has_acceptance and idx <= 2 else "medium",
            "missing_acceptance_criteria": [] if has_acceptance else [
                "Expected outcome is not expressed as a measurable pass/fail condition."
            ],
            "dependencies": depends[:4],
            "suggested_acceptance_criteria": [
                f"Given the user is in the required state, when they complete '{candidate[:60]}', then the system shows the expected outcome.",
                "The behavior must be validated for success, failure, and permission-restricted paths.",
            ],
            "suggested_test_scenarios": [
                "Happy path using valid data",
                "Negative path using invalid or missing data",
                "Boundary path for minimum and maximum allowed values",
                "Permission path for unauthorized or restricted users",
            ],
            "edge_cases": [
                "Empty input or missing required data",
                "Duplicate submission or repeated action",
                "Network/API delay during the operation",
            ],
            "clarifying_questions": [
                "What exact message, status, or data change proves this requirement passed?",
                "Which roles and environments are in scope for validation?",
            ],
        })

    if not normalized_requirements:
        normalized_requirements.append({
            "id": "REQ-001",
            "title": project_name or "Uploaded requirement document",
            "description": "The document could not be split into clear requirement statements, so stakeholder review is needed before test design.",
            "priority": "must",
            "quality": "incomplete",
            "testability": "low",
            "automation_feasibility": "medium",
            "risk_level": "high",
            "missing_acceptance_criteria": ["Clear requirement statements and expected outcomes are missing."],
            "dependencies": ["Stakeholder clarification", "Reviewed acceptance criteria"],
            "suggested_acceptance_criteria": ["Each requirement should include actor, trigger, expected result, and measurable pass/fail condition."],
            "suggested_test_scenarios": ["Create scenarios after requirements are decomposed."],
            "edge_cases": ["Ambiguous scope may cause missed validation paths."],
            "clarifying_questions": ["Can the BRD be decomposed into numbered functional requirements?"],
        })

    return {
        "executive_summary": (
            f"{error or 'AI analysis was unavailable'}, so QA-talyst generated a local feasibility review from the uploaded BRD text. "
            "The document can be reviewed, but acceptance criteria and automation dependencies should be tightened before large-scale test generation. "
            "Use the requirement-level questions below to close ambiguity quickly."
        ),
        "overall_recommendation": "needs_clarification" if risk_score >= 45 else "proceed",
        "overall_score": _coerce_score((requirement_quality_score + technical_score + automation_score + testability_score + (100 - risk_score)) / 5, 60),
        "scorecards": {
            "requirement_quality": {
                "score": _coerce_score(requirement_quality_score, 60),
                "level": _level_from_score(requirement_quality_score),
                "reason": "Scored from clarity signals, vague wording, and presence of measurable acceptance criteria.",
            },
            "technical_feasibility": {
                "score": _coerce_score(technical_score, 65),
                "level": _level_from_score(technical_score),
                "reason": "Based on visible integration, role, data, and environment dependencies.",
            },
            "automation_feasibility": {
                "score": _coerce_score(automation_score, 60),
                "level": _level_from_score(automation_score),
                "reason": "Automation readiness depends on stable flows, test data, and explicit expected outcomes.",
            },
            "testability": {
                "score": _coerce_score(testability_score, 60),
                "level": _level_from_score(testability_score),
                "reason": "Testability improves when each requirement has clear pass/fail acceptance criteria.",
            },
            "risk": {
                "score": _coerce_score(risk_score, 50),
                "level": "high" if risk_score >= 70 else "medium" if risk_score >= 40 else "low",
                "reason": "Risk is driven by ambiguity, missing acceptance criteria, and external dependencies.",
            },
        },
        "requirements": normalized_requirements,
        "cross_cutting": {
            "non_functional_requirements": (
                ["Security/accessibility/performance expectations are mentioned and should be converted into measurable thresholds."]
                if has_nfr else
                ["No explicit non-functional thresholds were detected; add performance, security, accessibility, and reliability criteria where relevant."]
            ),
            "data_needs": ["Valid, invalid, duplicate, boundary, and role-specific test data sets."],
            "environment_needs": ["Stable test environment with configured users, integrations, and seeded baseline data."],
            "automation_blockers": [
                "Missing measurable acceptance criteria" if not has_acceptance else "Acceptance criteria should be mapped to automated assertions",
                "External integrations need mocks or reliable test endpoints" if has_integrations else "Stable selectors and predictable test data are required",
            ],
            "regression_impact": ["Core workflow regression", "Role and permission regression", "Data validation regression"],
        },
        "top_risks": [
            {
                "risk": "Ambiguous expected outcomes may produce weak or incorrect automated tests.",
                "impact": "high" if not has_acceptance else "medium",
                "mitigation": "Convert each requirement into Given/When/Then acceptance criteria before generation.",
            },
            {
                "risk": "External dependencies can make automation flaky.",
                "impact": "medium" if has_integrations else "low",
                "mitigation": "Use stable test endpoints, mocks, or contract checks for dependent systems.",
            },
        ],
        "next_actions": [
            "Review the missing acceptance criteria list with stakeholders.",
            "Confirm test data, roles, and environment dependencies.",
            "Approve requirement-level scenarios before generating automated test cases.",
        ],
        "model_used": model_used,
        "fallback_reason": error[:300],
    }


def _extract_requirement_candidates(text: str) -> list[str]:
    candidates: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" -\t")
        if len(line) < 18:
            continue
        if re.match(r"^(req[-_ ]?\d+|\d+[\.)]|[a-z][\.)])", line, flags=re.IGNORECASE):
            candidates.append(line)
        elif _contains_any(line.lower(), [" shall ", " must ", " should ", " user can ", " user should ", " system will ", " system shall "]):
            candidates.append(line)

    deduped: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate.lower()[:120]
        if key not in seen:
            seen.add(key)
            deduped.append(candidate)
    return deduped[:20]


def _contains_any(text: str, needles: list[str]) -> bool:
    return any(needle in text for needle in needles)


def _coerce_score(value: Any, default: int) -> int:
    try:
        return max(0, min(100, int(round(float(value)))))
    except Exception:
        return default


def _level_from_score(score: int) -> str:
    if score >= 80:
        return "high"
    if score >= 55:
        return "medium"
    return "low"


def _normalize_choice(value: Any, allowed: set[str], default: str) -> str:
    normalized = str(value or "").strip().lower()
    return normalized if normalized in allowed else default


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        candidates = re.split(r"[\n;]+", value)
    elif isinstance(value, list):
        candidates = value
    else:
        candidates = []
    return [str(item).strip() for item in candidates if str(item or "").strip()]
