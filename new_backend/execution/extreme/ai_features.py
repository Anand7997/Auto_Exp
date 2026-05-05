"""AI-oriented analysis helpers for the standalone EXtreme executor."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import time
from typing import Any

from ai.service import AIServiceError, create_chat_completion

from .contracts import CommandEnvelope, ExecutionMode, SelectorResolution
from .profiles import get_profile


def _extract_json_payload(raw: str) -> dict[str, Any]:
    """Parse a JSON object from an LLM response with a small fallback strategy."""
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except Exception:
                return {}
    return {}


# ---------------------------------------------------------------------------
# D1: AI response cache
# ---------------------------------------------------------------------------

@dataclass
class _AICacheEntry:
    payload: dict[str, Any]
    created_at: float = field(default_factory=time.monotonic)
    ttl_seconds: float = 300.0  # 5-minute TTL by default

    def is_valid(self) -> bool:
        return (time.monotonic() - self.created_at) < self.ttl_seconds


class _AIResponseCache:
    """Simple in-process LRU-style cache for AI analysis responses.

    Keyed by a hash of (operation, selector_strategy, selector_value, profile).
    Entries expire after `ttl_seconds` to avoid stale advice.
    """

    def __init__(self, max_size: int = 256, ttl_seconds: float = 300.0) -> None:
        self._store: dict[str, _AICacheEntry] = {}
        self._max_size = max_size
        self._ttl = ttl_seconds

    def _make_key(self, **kwargs: Any) -> str:
        canonical = json.dumps(kwargs, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode()).hexdigest()[:32]

    def get(self, **kwargs: Any) -> dict[str, Any] | None:
        key = self._make_key(**kwargs)
        entry = self._store.get(key)
        if entry is None:
            return None
        if not entry.is_valid():
            del self._store[key]
            return None
        return entry.payload

    def set(self, payload: dict[str, Any], **kwargs: Any) -> None:
        key = self._make_key(**kwargs)
        # Evict oldest entries when at capacity
        if len(self._store) >= self._max_size:
            oldest_key = min(self._store, key=lambda k: self._store[k].created_at)
            del self._store[oldest_key]
        self._store[key] = _AICacheEntry(payload=payload, ttl_seconds=self._ttl)

    def invalidate(self, **kwargs: Any) -> None:
        key = self._make_key(**kwargs)
        self._store.pop(key, None)

    def stats(self) -> dict[str, Any]:
        valid = sum(1 for e in self._store.values() if e.is_valid())
        return {"total_entries": len(self._store), "valid_entries": valid, "max_size": self._max_size}


# Module-level shared cache (one per process)
_GLOBAL_AI_CACHE = _AIResponseCache(max_size=256, ttl_seconds=300.0)


@dataclass
class ExtremeAIFeatures:
    """AI-first helper layer for EXtreme.

    The implementation is defensive: it always returns usable analysis even
    when no external AI model is configured or the request fails.
    """

    profile: str = "balanced"
    enable_native_ai: bool = True
    enable_binary_intelligence: bool = True

    def analyze_command(
        self,
        *,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
    ) -> dict[str, Any]:
        """Return enriched analysis for one normalized command."""

        heuristic = self._heuristic_analysis(command=command, selector_resolution=selector_resolution)
        if not self.enable_native_ai:
            return heuristic

        ai_payload = self._try_ai_analysis(command=command, selector_resolution=selector_resolution)
        if not ai_payload:
            return heuristic

        # Preserve deterministic baseline while allowing AI to enrich details.
        merged = {**heuristic, **ai_payload}
        merged["fallback_analysis"] = heuristic
        return merged

    def triage_failure(
        self,
        *,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
        error_message: str,
        trace: list[dict[str, Any]] | None = None,
        selector_history: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return EXtreme-local failure reasoning.

        D2: Now accepts `trace` (list of CommandTraceEvent dicts) and
        `selector_history` so the triage can reason about the full step
        context rather than just the single failing command.
        """

        category = "unknown"
        lowered = str(error_message or "").lower()
        if "selector" in lowered or "locator" in lowered or "element" in lowered:
            category = "selector_resolution"
        elif "timeout" in lowered or "wait" in lowered:
            category = "timing"
        elif "permission" in lowered or "auth" in lowered:
            category = "access"
        elif "network" in lowered or "connection" in lowered or "refused" in lowered:
            category = "network"
        elif "assert" in lowered or "expect" in lowered or "mismatch" in lowered:
            category = "assertion"

        # D2: Enrich triage with trace context
        _raw_trace = trace or []
        if isinstance(_raw_trace, dict):
            normalized_trace: list[dict[str, Any]] = [_raw_trace]
        elif isinstance(_raw_trace, list):
            normalized_trace = [item for item in _raw_trace if isinstance(item, dict)]
        else:
            normalized_trace = []

        trace_summary = self._summarize_trace(normalized_trace)
        history_summary = self._summarize_selector_history(selector_history or {})

        # D2: Determine if the failure is likely transient vs structural
        is_transient = category in {"timing", "network"}
        is_structural = category in {"selector_resolution", "assertion"}

        recommended_fix = self._recommend_fix(
            category=category,
            command=command,
            selector_resolution=selector_resolution,
            trace_summary=trace_summary,
            history_summary=history_summary,
        )

        base_result = {
            "category": category,
            "message": error_message,
            "candidate_count": len(selector_resolution.candidates),
            "had_selector": bool(command.selector),
            "is_transient": is_transient,
            "is_structural": is_structural,
            "recommended_fix": recommended_fix,
            "trace_summary": trace_summary,
            "selector_history_summary": history_summary,
        }

        # D2: Attempt AI-assisted triage if native AI is enabled and trace is available
        if self.enable_native_ai and (trace or selector_history):
            ai_triage = self._try_ai_triage(
                command=command,
                selector_resolution=selector_resolution,
                error_message=error_message,
                trace_summary=trace_summary,
                history_summary=history_summary,
            )
            if ai_triage:
                base_result.update(ai_triage)
                base_result["triage_source"] = "ai"
            else:
                base_result["triage_source"] = "heuristic"
        else:
            base_result["triage_source"] = "heuristic"

        return base_result

    # ------------------------------------------------------------------
    # D2: Trace and history summarization helpers
    # ------------------------------------------------------------------

    def _summarize_trace(self, trace: list[dict[str, Any]]) -> dict[str, Any]:
        """Produce a compact summary of the command trace for triage context."""
        if not trace:
            return {"step_count": 0, "last_steps": [], "failure_pattern": "no_trace"}

        total = len(trace)
        # Last 5 steps for context
        last_steps = [
            {
                "action": t.get("command_action") or t.get("action"),
                "status": t.get("status"),
                "duration_ms": t.get("duration_ms"),
                "error": t.get("error_message") or t.get("error"),
            }
            for t in trace[-5:]
        ]
        failed_steps = [t for t in trace if str(t.get("status") or "").upper() == "FAIL"]
        failure_pattern = "isolated" if len(failed_steps) <= 1 else "cascading"

        return {
            "step_count": total,
            "failed_step_count": len(failed_steps),
            "last_steps": last_steps,
            "failure_pattern": failure_pattern,
            "avg_duration_ms": (
                sum(float(t.get("duration_ms") or 0) for t in trace) / total
                if total > 0 else 0
            ),
        }

    def _summarize_selector_history(self, history: dict[str, Any]) -> dict[str, Any]:
        """Produce a compact summary of selector history for triage context."""
        if not history:
            return {"selector_count": 0, "unstable_selectors": []}

        unstable = [
            {"key": k, "stability": v.get("stability_score", 0.5), "trend": v.get("confidence_trend")}
            for k, v in history.items()
            if isinstance(v, dict) and float(v.get("stability_score", 1.0)) < 0.55
        ]
        return {
            "selector_count": len(history),
            "unstable_selectors": unstable[:5],
            "has_unstable": len(unstable) > 0,
        }

    def _recommend_fix(
        self,
        *,
        category: str,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
        trace_summary: dict[str, Any],
        history_summary: dict[str, Any],
    ) -> str:
        """Generate a context-aware fix recommendation."""
        if category == "selector_resolution":
            if history_summary.get("has_unstable"):
                return (
                    "Multiple selectors are unstable. Enable AI healing or update "
                    "locators to use data-testid attributes."
                )
            if len(selector_resolution.candidates) <= 1:
                return "Only one selector candidate available. Add fallback selectors or enable multi-candidate generation."
            return "Strengthen selector metadata or enable a richer healing context."

        if category == "timing":
            avg_ms = trace_summary.get("avg_duration_ms", 0)
            if avg_ms > 5000:
                return "Steps are slow (avg >5s). Increase step timeout or add explicit SMART_WAIT steps."
            return "Add explicit wait conditions before the failing step."

        if category == "network":
            return "Check network connectivity and ensure the target URL is reachable from the execution environment."

        if category == "assertion":
            if trace_summary.get("failure_pattern") == "cascading":
                return "Multiple steps failed — likely a navigation or state issue earlier in the test."
            return "Verify expected values match the actual application state."

        if category == "access":
            return "Check authentication state and ensure the test user has the required permissions."

        return "Review EXtreme command strategy and inputs."

    # ------------------------------------------------------------------
    # D2: AI-assisted triage
    # ------------------------------------------------------------------

    def _try_ai_triage(
        self,
        *,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
        error_message: str,
        trace_summary: dict[str, Any],
        history_summary: dict[str, Any],
    ) -> dict[str, Any]:
        """Attempt AI-assisted failure triage with full trace context."""
        # D1: Check cache first (triage results are also cacheable)
        cache_key_kwargs = {
            "type": "triage",
            "operation": command.operation,
            "error": error_message[:120],
            "failure_pattern": trace_summary.get("failure_pattern"),
            "has_unstable": history_summary.get("has_unstable"),
            "profile": self.profile,
        }
        cached = _GLOBAL_AI_CACHE.get(**cache_key_kwargs)
        if cached:
            return {**cached, "triage_cache_hit": True}

        system_prompt = (
            "You are the EXtreme executor failure triage engine. "
            "Analyze a test failure with full context and return compact valid JSON only."
        )
        user_prompt = f"""
Failed command: {command.operation}
Selector: {command.selector or "None"}
Error: {error_message[:300]}
Profile: {self.profile}

Trace summary:
- Total steps: {trace_summary.get("step_count", 0)}
- Failed steps: {trace_summary.get("failed_step_count", 0)}
- Failure pattern: {trace_summary.get("failure_pattern", "unknown")}
- Last steps: {json.dumps(trace_summary.get("last_steps", [])[:3], default=str)}

Selector history:
- Unstable selectors: {len(history_summary.get("unstable_selectors", []))}
- Has unstable: {history_summary.get("has_unstable", False)}

Return JSON:
{{
  "category": "selector_resolution|timing|network|assertion|access|unknown",
  "root_cause": "brief root cause",
  "recommended_fix": "actionable fix",
  "is_transient": true|false,
  "confidence": 0.0
}}
"""
        try:
            raw = create_chat_completion(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=350,
                temperature=0.1,
            )
            parsed = _extract_json_payload(raw)
            if not parsed:
                return {}

            result = {
                "category": str(parsed.get("category") or "unknown").strip(),
                "root_cause": str(parsed.get("root_cause") or "").strip(),
                "recommended_fix": str(parsed.get("recommended_fix") or "").strip(),
                "is_transient": bool(parsed.get("is_transient", False)),
                "triage_confidence": max(0.0, min(1.0, float(parsed.get("confidence", 0.5)))),
            }
            _GLOBAL_AI_CACHE.set(result, **cache_key_kwargs)
            return result

        except (AIServiceError, Exception):
            return {}

    # ------------------------------------------------------------------
    # Heuristic analysis (unchanged baseline)
    # ------------------------------------------------------------------

    def _heuristic_analysis(
        self,
        *,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
    ) -> dict[str, Any]:
        """Produce a deterministic baseline analysis."""

        profile = get_profile(self.profile)
        operation = str(command.operation or "").upper().strip()
        candidate_count = len(selector_resolution.candidates)
        has_selector = bool(selector_resolution.selected or not command.selector)
        stability_score = float(getattr(selector_resolution, "stability_score", 0.75))
        confidence_trend = str(getattr(selector_resolution, "confidence_trend", "initializing"))
        history = getattr(selector_resolution, "history", None) or {}
        binary_hints: list[str] = []

        if self.enable_binary_intelligence:
            if selector_resolution.strategy == "xpath":
                binary_hints.append("xpath_runtime_cost:medium")
            elif selector_resolution.strategy == "css":
                binary_hints.append("css_runtime_cost:low")
            if operation in {"UPLOAD", "DOWNLOAD", "SCREENSHOT"}:
                binary_hints.append("protocol_path_preferred")
            if operation.startswith("VERIFY"):
                binary_hints.append("dom_snapshot_friendly")

        risk = "low"
        if not has_selector and command.selector:
            risk = "high"
        elif candidate_count <= 1 and command.selector:
            risk = "medium"
        if stability_score < 0.45:
            risk = "high"
        elif stability_score < 0.7 and risk == "low":
            risk = "medium"
        if profile.risk_tolerance == "low" and risk == "medium":
            risk = "high"

        recommended_mode = command.target_mode.value
        if recommended_mode == ExecutionMode.AUTO.value:
            if profile.preferred_mode in {"protocol", "grid"}:
                recommended_mode = profile.preferred_mode
            # All operations — including verify/get — are routed to PROTOCOL
            # (native CDP / Playwright) so the native-cdp adapter handles them.
            # IN_BROWSER (Cypress) is unavailable when the native engine is active.
            recommended_mode = ExecutionMode.PROTOCOL.value

        selector_advice: list[str] = []
        if selector_resolution.strategy == "xpath":
            selector_advice.append("Prefer stable data-testid or CSS selectors when available")
        if not selector_resolution.selected and command.selector:
            selector_advice.append("Provide additional DOM context for AI healing")
        if candidate_count > 1:
            selector_advice.append("Rank selector candidates by stability history in future builds")
        if confidence_trend == "falling":
            selector_advice.append("Selector confidence is falling; consider refreshing the locator strategy")
        elif confidence_trend == "rising":
            selector_advice.append("Selector confidence is improving across repeated uses")
        if profile.prioritize_stealth:
            selector_advice.append("Prefer interaction flows with lower automation visibility")
        if profile.prioritize_distribution:
            selector_advice.append("Prefer commands that can be replayed safely on remote workers")

        base_confidence = (
            (0.55 if risk == "medium" else 0.35 if risk == "high" else 0.8)
            + profile.base_confidence_bias
        )
        confidence_value = max(
            0.0,
            min(1.0, (base_confidence * 0.6) + (stability_score * 0.4)),
        )

        return {
            "analysis_source": "heuristic",
            "recommended_mode": recommended_mode,
            "risk_level": risk,
            "confidence": confidence_value,
            "selector_stability_score": stability_score,
            "confidence_trend": confidence_trend,
            "selector_history": history,
            "selector_advice": selector_advice,
            "binary_intelligence": {
                "enabled": self.enable_binary_intelligence,
                "hints": binary_hints,
            },
            "profile": profile.name,
            "reasoning": (
                f"Operation '{operation or 'UNKNOWN'}' with selector strategy "
                f"'{selector_resolution.strategy or 'none'}' produced {candidate_count} candidate(s)."
            ),
        }

    def _try_ai_analysis(
        self,
        *,
        command: CommandEnvelope,
        selector_resolution: SelectorResolution,
    ) -> dict[str, Any]:
        """Attempt an AI-generated enrichment payload.

        D1: Results are cached by (operation, selector_strategy, selector_value, profile)
        with a 5-minute TTL to avoid redundant LLM calls for identical commands.
        """
        # D1: Check cache before calling LLM
        cache_key_kwargs = {
            "type": "analysis",
            "operation": command.operation,
            "selector_strategy": selector_resolution.strategy,
            "selector_value": str(selector_resolution.normalized or "")[:80],
            "candidate_count": len(selector_resolution.candidates),
            "profile": self.profile,
        }
        cached = _GLOBAL_AI_CACHE.get(**cache_key_kwargs)
        if cached:
            return {**cached, "cache_hit": True}

        system_prompt = (
            "You are the EXtreme executor intelligence layer. "
            "Analyze a browser automation command and return compact valid JSON only."
        )
        user_prompt = f"""
Command operation: {command.operation}
Requested mode: {command.target_mode.value}
Selector: {command.selector or "None"}
Selector strategy: {selector_resolution.strategy or "unknown"}
Candidate count: {len(selector_resolution.candidates)}
Strategy profile: {self.profile}

Return JSON:
{{
  "analysis_source": "ai",
  "recommended_mode": "protocol|in_browser|grid|auto",
  "risk_level": "low|medium|high",
  "confidence": 0.0,
  "selector_advice": ["short suggestion"],
  "reasoning": "brief explanation",
  "binary_intelligence": {{
    "enabled": true,
    "hints": ["short hint"]
  }}
}}
"""
        try:
            raw = create_chat_completion(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=400,
                temperature=0.1,
            )
            parsed = _extract_json_payload(raw)
        except AIServiceError:
            return {}
        except Exception:
            return {}

        recommended = str(parsed.get("recommended_mode") or "").strip().lower()
        if recommended not in {mode.value for mode in ExecutionMode}:
            recommended = command.target_mode.value

        risk_level = str(parsed.get("risk_level") or "medium").strip().lower()
        if risk_level not in {"low", "medium", "high"}:
            risk_level = "medium"

        confidence = parsed.get("confidence")
        try:
            confidence_value = max(0.0, min(1.0, float(confidence if confidence is not None else 0.5)))
        except Exception:
            confidence_value = 0.5

        selector_advice = parsed.get("selector_advice")
        if not isinstance(selector_advice, list):
            selector_advice = []
        selector_advice = [str(item).strip() for item in selector_advice[:5] if str(item).strip()]

        binary_payload = parsed.get("binary_intelligence")
        if not isinstance(binary_payload, dict):
            binary_payload = {}
        hints = binary_payload.get("hints")
        if not isinstance(hints, list):
            hints = []

        result = {
            "analysis_source": "ai",
            "recommended_mode": recommended,
            "risk_level": risk_level,
            "confidence": confidence_value,
            "selector_advice": selector_advice,
            "reasoning": str(parsed.get("reasoning") or "").strip(),
            "binary_intelligence": {
                "enabled": bool(binary_payload.get("enabled", self.enable_binary_intelligence)),
                "hints": [str(item).strip() for item in hints[:8] if str(item).strip()],
            },
        }

        # D1: Store in cache
        _GLOBAL_AI_CACHE.set(result, **cache_key_kwargs)
        return result

    def cache_stats(self) -> dict[str, Any]:
        """Return AI response cache statistics (useful for health checks)."""
        return _GLOBAL_AI_CACHE.stats()
