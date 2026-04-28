"""Selector resolution and history tracking for EXtreme."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .shared import parse_locator

from .contracts import SelectorCandidate, SelectorResolution


@dataclass
class SelectorHistorySnapshot:
    """Small, serializable view of selector stability over time."""

    selector_key: str
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    stability_score: float = 0.5
    average_confidence: float = 0.5
    last_confidence: float = 0.5
    confidence_trend: str = "initializing"


@dataclass
class _SelectorStats:
    """Internal mutable stats for one normalized selector."""

    selector_key: str
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    confidence_history: list[float] = field(default_factory=list)

    def snapshot(self) -> SelectorHistorySnapshot:
        average_confidence = (
            sum(self.confidence_history) / len(self.confidence_history)
            if self.confidence_history
            else 0.5
        )
        last_confidence = self.confidence_history[-1] if self.confidence_history else average_confidence
        stability_score = self._compute_stability_score(average_confidence)
        return SelectorHistorySnapshot(
            selector_key=self.selector_key,
            attempts=self.attempts,
            successes=self.successes,
            failures=self.failures,
            stability_score=stability_score,
            average_confidence=average_confidence,
            last_confidence=last_confidence,
            confidence_trend=self._confidence_trend(),
        )

    def record(self, *, success: bool, confidence: float) -> SelectorHistorySnapshot:
        self.attempts += 1
        if success:
            self.successes += 1
        else:
            self.failures += 1
        self.confidence_history.append(max(0.0, min(1.0, confidence)))
        if len(self.confidence_history) > 8:
            self.confidence_history = self.confidence_history[-8:]
        return self.snapshot()

    def _compute_stability_score(self, average_confidence: float) -> float:
        if self.attempts == 0:
            return average_confidence
        success_rate = self.successes / self.attempts
        weighted = (success_rate * 0.7) + (average_confidence * 0.3)
        return max(0.0, min(1.0, weighted))

    def _confidence_trend(self) -> str:
        if len(self.confidence_history) < 2:
            return "initializing"
        recent = self.confidence_history[-2:]
        delta = recent[-1] - recent[0]
        if delta > 0.08:
            return "rising"
        if delta < -0.08:
            return "falling"
        return "stable"


# ---------------------------------------------------------------------------
# B2: Multi-candidate selector generation
# ---------------------------------------------------------------------------

def _generate_candidates(selector: str, strategy: str, value: str) -> list[SelectorCandidate]:
    """Generate multiple selector candidates from a single raw selector.

    Strategy:
    1. The primary parsed candidate (highest priority).
    2. If the selector is an XPath, derive a CSS fallback where possible.
    3. If the selector contains an id/data-testid attribute, extract it as a
       standalone CSS candidate.
    4. If the selector is a CSS selector, derive an XPath fallback.

    Each candidate gets an initial score based on strategy quality.
    """
    candidates: list[SelectorCandidate] = []

    # --- Primary candidate ---
    primary_score = _strategy_base_score(strategy)
    candidates.append(
        SelectorCandidate(
            strategy=strategy,
            value=value,
            score=primary_score,
            source="parse_locator:primary",
        )
    )

    lowered = selector.lower()

    # --- XPath → CSS fallback ---
    if strategy == "xpath":
        css_fallback = _xpath_to_css_heuristic(value)
        if css_fallback and css_fallback != value:
            candidates.append(
                SelectorCandidate(
                    strategy="css",
                    value=css_fallback,
                    score=_strategy_base_score("css") - 0.05,  # slightly lower: derived
                    source="parse_locator:xpath_to_css",
                )
            )

        # Extract data-testid / id from XPath attribute predicates
        for attr_name, attr_val in _extract_xpath_attributes(value):
            if attr_name in {"data-testid", "data-test", "data-cy", "id", "name"}:
                css_attr = f"[{attr_name}='{attr_val}']" if attr_name != "id" else f"#{attr_val}"
                candidates.append(
                    SelectorCandidate(
                        strategy="css",
                        value=css_attr,
                        score=_strategy_base_score("css") + (0.1 if "testid" in attr_name else 0.0),
                        source=f"parse_locator:xpath_attr:{attr_name}",
                    )
                )

    # --- CSS → XPath fallback ---
    elif strategy == "css":
        xpath_fallback = _css_to_xpath_heuristic(value)
        if xpath_fallback:
            candidates.append(
                SelectorCandidate(
                    strategy="xpath",
                    value=xpath_fallback,
                    score=_strategy_base_score("xpath") - 0.05,
                    source="parse_locator:css_to_xpath",
                )
            )

    # --- Text-based selector → CSS text fallback ---
    elif strategy == "text":
        candidates.append(
            SelectorCandidate(
                strategy="xpath",
                value=f"//*[normalize-space(text())='{value}']",
                score=_strategy_base_score("xpath"),
                source="parse_locator:text_to_xpath",
            )
        )

    # Deduplicate by (strategy, value) keeping highest score
    seen: dict[tuple[str, str], SelectorCandidate] = {}
    for c in candidates:
        key = (c.strategy, c.value)
        if key not in seen or c.score > seen[key].score:
            seen[key] = c

    # Sort descending by score
    return sorted(seen.values(), key=lambda c: c.score, reverse=True)


def _strategy_base_score(strategy: str) -> float:
    return {
        "id": 0.95,
        "css": 0.80,
        "xpath": 0.65,
        "text": 0.55,
        "name": 0.70,
        "tag": 0.40,
    }.get(str(strategy or "").lower(), 0.50)


def _xpath_to_css_heuristic(xpath: str) -> str | None:
    """Best-effort XPath → CSS conversion for simple attribute predicates."""
    # Handle //tag[@attr='val'] patterns
    m = re.match(r"^//(\w+)\[@([a-zA-Z_-]+)=['\"]([^'\"]+)['\"]\]$", xpath.strip())
    if m:
        tag, attr, val = m.group(1), m.group(2), m.group(3)
        if attr == "id":
            return f"{tag}#{val}"
        if attr == "class":
            return f"{tag}.{val.replace(' ', '.')}"
        return f"{tag}[{attr}='{val}']"
    # Handle //*[@attr='val'] patterns
    m2 = re.match(r"^//\*\[@([a-zA-Z_-]+)=['\"]([^'\"]+)['\"]\]$", xpath.strip())
    if m2:
        attr, val = m2.group(1), m2.group(2)
        if attr == "id":
            return f"#{val}"
        return f"[{attr}='{val}']"
    return None


def _css_to_xpath_heuristic(css: str) -> str | None:
    """Best-effort CSS → XPath conversion for simple selectors."""
    css = css.strip()
    # #id
    m = re.match(r"^#([\w-]+)$", css)
    if m:
        return f"//*[@id='{m.group(1)}']"
    # .class
    m = re.match(r"^\.([\w-]+)$", css)
    if m:
        return f"//*[contains(@class,'{m.group(1)}')]"
    # tag
    m = re.match(r"^(\w+)$", css)
    if m:
        return f"//{m.group(1)}"
    # [attr=val]
    m = re.match(r"^\[([a-zA-Z_-]+)=['\"]([^'\"]+)['\"]\]$", css)
    if m:
        return f"//*[@{m.group(1)}='{m.group(2)}']"
    return None


def _extract_xpath_attributes(xpath: str) -> list[tuple[str, str]]:
    """Extract (attr_name, attr_value) pairs from XPath attribute predicates."""
    return re.findall(r"@([a-zA-Z_-]+)=['\"]([^'\"]+)['\"]", xpath)


# ---------------------------------------------------------------------------
# B3: AI healing stub — invoked when selector confidence is low
# ---------------------------------------------------------------------------

def _try_ai_heal_selector(
    selector: str,
    operation: str,
    history_snapshot: SelectorHistorySnapshot,
) -> list[SelectorCandidate]:
    """Attempt AI-assisted selector healing when stability is low.

    Returns a list of healed candidates (may be empty if AI is unavailable or
    the selector is already stable).
    """
    # Only invoke healing when stability is genuinely poor
    if history_snapshot.stability_score >= 0.55:
        return []

    try:
        from ai.service import AIServiceError, create_chat_completion
        import json

        system_prompt = (
            "You are an expert browser automation selector healer. "
            "Given a failing selector and its history, suggest up to 3 alternative "
            "selectors that are more stable. Return compact valid JSON only."
        )
        user_prompt = f"""
Failing selector: {selector}
Operation: {operation}
Stability score: {history_snapshot.stability_score:.2f}
Attempts: {history_snapshot.attempts}, Failures: {history_snapshot.failures}
Confidence trend: {history_snapshot.confidence_trend}

Return JSON:
{{
  "healed_selectors": [
    {{"strategy": "css|xpath|id", "value": "selector_string", "reasoning": "why"}}
  ]
}}
"""
        raw = create_chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=300,
            temperature=0.1,
        )
        text = str(raw or "").strip()
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            parsed = json.loads(text[start:end + 1])
        else:
            return []

        healed = parsed.get("healed_selectors") or []
        candidates: list[SelectorCandidate] = []
        for item in healed[:3]:
            if not isinstance(item, dict):
                continue
            strat = str(item.get("strategy") or "css").strip().lower()
            val = str(item.get("value") or "").strip()
            if not val:
                continue
            candidates.append(
                SelectorCandidate(
                    strategy=strat,
                    value=val,
                    score=_strategy_base_score(strat) + 0.05,  # slight boost: AI-healed
                    source="ai_healing",
                )
            )
        return candidates

    except Exception:
        return []


@dataclass
class SelectorResolutionService:
    """Shared selector parsing, ranking, and history-aware scoring for EXtreme."""

    _history: dict[str, _SelectorStats] = field(default_factory=dict)

    def resolve(self, selector: str | None, *, operation: str | None = None) -> SelectorResolution:
        if not selector:
            resolution = SelectorResolution()
            setattr(resolution, "stability_score", 1.0)
            setattr(resolution, "history", None)
            setattr(resolution, "confidence_trend", "not_applicable")
            setattr(resolution, "operation", operation or "UNKNOWN")
            return resolution

        parsed = parse_locator(selector)
        selector_key = f"{parsed.strategy}:{parsed.value}"
        stats = self._history.get(selector_key, _SelectorStats(selector_key=selector_key))
        history_snapshot = stats.snapshot()
        initial_score = self._initial_score(parsed.strategy, parsed.value, history_snapshot.stability_score)

        # B2: Generate multiple candidates from the raw selector
        candidates = _generate_candidates(selector, parsed.strategy, parsed.value)

        # Apply history-weighted scores to each candidate
        for c in candidates:
            ck = f"{c.strategy}:{c.value}"
            if ck in self._history:
                hist_score = self._history[ck].snapshot().stability_score
                # Blend initial score with history
                c.score = max(0.0, min(1.0, (c.score * 0.6) + (hist_score * 0.4)))

        # B3: Attempt AI healing if primary selector is unstable
        healed_candidates = _try_ai_heal_selector(selector, operation or "UNKNOWN", history_snapshot)
        if healed_candidates:
            candidates.extend(healed_candidates)
            # Re-sort after adding healed candidates
            candidates.sort(key=lambda c: c.score, reverse=True)

        # Best candidate is the highest-scored one
        best_candidate = candidates[0] if candidates else SelectorCandidate(
            strategy=parsed.strategy,
            value=parsed.value,
            score=initial_score,
            source="parse_locator:fallback",
        )

        healing_applied = any(c.source == "ai_healing" for c in candidates)

        resolution = SelectorResolution(
            original=selector,
            normalized=parsed.value,
            strategy=parsed.strategy,
            selected=best_candidate,
            candidates=candidates,
            healing_applied=healing_applied,
        )
        setattr(resolution, "stability_score", best_candidate.score)
        setattr(resolution, "history", history_snapshot.__dict__)
        setattr(resolution, "confidence_trend", history_snapshot.confidence_trend)
        setattr(resolution, "selector_key", selector_key)
        setattr(resolution, "operation", operation or "UNKNOWN")
        setattr(resolution, "candidate_count", len(candidates))
        return resolution

    def record_outcome(
        self,
        selector_resolution: SelectorResolution,
        *,
        success: bool,
        confidence: float,
        operation: str | None = None,
    ) -> dict[str, Any]:
        if not getattr(selector_resolution, "selected", None):
            return {
                "selector_key": "",
                "attempts": 0,
                "successes": 0,
                "failures": 0,
                "stability_score": 1.0,
                "average_confidence": confidence,
                "last_confidence": confidence,
                "confidence_trend": "not_applicable",
                "operation": operation or getattr(selector_resolution, "operation", "UNKNOWN"),
            }

        selector_key = str(
            getattr(selector_resolution, "selector_key", "")
            or f"{selector_resolution.strategy}:{selector_resolution.normalized}"
        )
        stats = self._history.setdefault(selector_key, _SelectorStats(selector_key=selector_key))
        snapshot = stats.record(success=success, confidence=confidence)
        snapshot_data = snapshot.__dict__.copy()
        snapshot_data["operation"] = operation or getattr(selector_resolution, "operation", "UNKNOWN")
        setattr(selector_resolution, "stability_score", snapshot.stability_score)
        setattr(selector_resolution, "history", snapshot_data)
        setattr(selector_resolution, "confidence_trend", snapshot.confidence_trend)
        if getattr(selector_resolution, "selected", None):
            selector_resolution.selected.score = snapshot.stability_score
        return snapshot_data

    def get_history_snapshot(self) -> dict[str, Any]:
        """Return a serializable snapshot of all tracked selector histories.

        Used by Phase B1 (DB persistence) to flush in-memory state.
        """
        return {
            key: stats.snapshot().__dict__
            for key, stats in self._history.items()
        }

    def load_history_snapshot(self, snapshot: dict[str, Any]) -> None:
        """Restore selector history from a previously persisted snapshot.

        Used by Phase B1 (DB persistence) to warm up in-memory state on startup.
        """
        for selector_key, data in snapshot.items():
            if not isinstance(data, dict):
                continue
            stats = _SelectorStats(selector_key=selector_key)
            stats.attempts = int(data.get("attempts", 0))
            stats.successes = int(data.get("successes", 0))
            stats.failures = int(data.get("failures", 0))
            # Reconstruct confidence_history from average (best we can do without raw history)
            avg = float(data.get("average_confidence", 0.5))
            if stats.attempts > 0:
                stats.confidence_history = [avg] * min(stats.attempts, 8)
            self._history[selector_key] = stats

    def _initial_score(self, strategy: str, normalized_value: str, history_score: float) -> float:
        strategy_bonus = {
            "css": 0.08,
            "id": 0.1,
            "xpath": -0.08,
            "text": -0.03,
        }.get(str(strategy or "").lower(), 0.0)
        semantic_bonus = 0.08 if "data-testid" in str(normalized_value or "").lower() else 0.0
        weighted = (history_score * 0.75) + 0.2 + strategy_bonus + semantic_bonus
        return max(0.0, min(1.0, weighted))
