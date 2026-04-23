"""
Phase 4 – AI-assisted authoring & maintenance.

1. AI BRD summarization → draft business modules
2. AI locator healing with confidence scoring
3. AI failure triage (root-cause classification)
4. AI suggestions for impacted tests after UI changes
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
    get_brd_runtime_config,
)
from common.db import get_db_connection
from common.runtime_helpers import format_timestamp

logger = logging.getLogger(__name__)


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
# 1b. AI Requirement & Feasibility Analysis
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
        logger.warning("AI feasibility analysis unavailable; using local fallback: %s", exc)
        return _fallback_requirement_feasibility(
            brd_text=brd_text,
            project_name=project_name,
            model_used=f"{runtime_config.model} (fallback)",
            error=str(exc),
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
            "AI analysis timed out, so QA-talyst generated a local feasibility review from the uploaded BRD text. "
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
