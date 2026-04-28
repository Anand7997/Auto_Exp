"""
Context-Aware Dynamic Router
=============================

Analyzes task complexity, domain, and nature in real time to select the
optimal model, prompt strategy, temperature, and processing pipeline.

Routing decisions are based on:
- Task complexity scoring (token count, domain keywords, structural depth)
- Historical performance data per model/task-type combination
- Cost/latency trade-offs with configurable optimization targets
- Domain-specific model affinity (code, QA, creative, analytical)
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Domain classification
# ---------------------------------------------------------------------------

DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "qa_testing": [
        "test case", "test step", "xpath", "locator", "selenium", "playwright",
        "assertion", "verify", "validate", "automation", "regression", "smoke",
        "brd", "requirement", "acceptance criteria", "bug", "defect",
    ],
    "code_generation": [
        "function", "class", "method", "api", "endpoint", "database", "query",
        "algorithm", "refactor", "implement", "code", "script", "module",
        "import", "return", "variable", "loop", "condition",
    ],
    "data_analysis": [
        "analyze", "statistics", "trend", "metric", "dashboard", "report",
        "aggregate", "correlation", "distribution", "outlier", "forecast",
        "visualization", "chart", "graph", "dataset",
    ],
    "content_creation": [
        "write", "draft", "compose", "article", "blog", "email", "summary",
        "creative", "narrative", "description", "documentation", "readme",
    ],
    "reasoning": [
        "explain", "reason", "logic", "deduce", "infer", "compare", "evaluate",
        "pros and cons", "trade-off", "decision", "strategy", "architecture",
    ],
}

COMPLEXITY_INDICATORS = {
    "high": [
        "multi-step", "complex", "advanced", "comprehensive", "detailed",
        "architecture", "system design", "integration", "orchestrat",
    ],
    "medium": [
        "generate", "create", "build", "implement", "configure", "setup",
    ],
    "low": [
        "simple", "basic", "quick", "single", "one", "list", "check",
    ],
}


@dataclass
class RoutingDecision:
    """Result of the routing analysis."""
    provider: str = "openai"
    model: str = "gpt-5.4"
    temperature: float = 0.3
    max_tokens: int = 4000
    prompt_strategy: str = "standard"  # standard | chain_of_thought | few_shot | structured
    domain: str = "general"
    complexity: str = "medium"  # low | medium | high
    confidence: float = 0.8
    reasoning: str = ""
    estimated_cost: float = 0.0
    estimated_latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "prompt_strategy": self.prompt_strategy,
            "domain": self.domain,
            "complexity": self.complexity,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "estimated_cost": self.estimated_cost,
            "estimated_latency_ms": self.estimated_latency_ms,
        }


@dataclass
class ModelProfile:
    """Performance profile for a model."""
    provider: str = "openai"
    model: str = "gpt-5.4"
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    cost_per_1k_tokens: float = 0.03
    avg_latency_ms: float = 2000.0
    max_context_tokens: int = 128000
    quality_score: float = 0.85  # 0-1 overall quality rating
    domain_scores: dict[str, float] = field(default_factory=dict)
    available: bool = True


class DynamicRouter:
    """
    Intelligent routing engine that selects the optimal model and configuration
    for each task based on real-time analysis and historical performance.
    """

    def __init__(
        self,
        *,
        model_profiles: list[ModelProfile] | None = None,
        optimization_target: str = "balanced",  # quality | speed | cost | balanced
        learning_engine=None,
    ):
        self._profiles = {p.model: p for p in (model_profiles or self._default_profiles())}
        self._optimization_target = optimization_target
        self._learning = learning_engine
        self._performance_cache: dict[str, dict[str, float]] = {}

    def route(
        self,
        task_description: str,
        node_config: Any = None,
        execution_history: dict | None = None,
        constraints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Analyze the task and return the optimal routing decision.

        Parameters
        ----------
        task_description : str
            The natural language description or prompt for the task.
        node_config : WorkflowNode, optional
            The node configuration (may already have a preferred model).
        execution_history : dict, optional
            Results from previously executed nodes in this workflow.
        constraints : dict, optional
            Budget, latency, or quality constraints.

        Returns
        -------
        dict with keys: model, provider, temperature, max_tokens, prompt_strategy
        """
        constraints = constraints or {}

        # 1. Classify domain
        domain = self._classify_domain(task_description)

        # 2. Assess complexity
        complexity = self._assess_complexity(task_description)

        # 3. Select optimal model
        model_profile = self._select_model(domain, complexity, constraints)

        # 4. Determine temperature
        temperature = self._optimal_temperature(domain, complexity)

        # 5. Determine prompt strategy
        prompt_strategy = self._select_prompt_strategy(domain, complexity)

        # 6. Estimate tokens needed
        max_tokens = self._estimate_max_tokens(task_description, complexity)

        # 7. Check historical performance
        if self._learning:
            historical = self._learning.get_model_performance(
                model=model_profile.model,
                domain=domain,
                complexity=complexity,
            )
            if historical and historical.get("success_rate", 1.0) < 0.5:
                # Switch to a more reliable model
                alternative = self._find_alternative_model(domain, complexity, exclude=model_profile.model)
                if alternative:
                    model_profile = alternative
                    logger.info(
                        "Routing switched from low-performing model to %s",
                        model_profile.model,
                    )

        decision = RoutingDecision(
            provider=model_profile.provider,
            model=model_profile.model,
            temperature=temperature,
            max_tokens=max_tokens,
            prompt_strategy=prompt_strategy,
            domain=domain,
            complexity=complexity,
            confidence=model_profile.quality_score,
            reasoning=f"Selected {model_profile.model} for {domain}/{complexity} task",
            estimated_cost=model_profile.cost_per_1k_tokens * (max_tokens / 1000),
            estimated_latency_ms=model_profile.avg_latency_ms,
        )

        logger.info(
            "Routing decision: model=%s, domain=%s, complexity=%s, strategy=%s",
            decision.model, decision.domain, decision.complexity, decision.prompt_strategy,
        )

        return decision.to_dict()

    def _classify_domain(self, text: str) -> str:
        """Classify the task domain based on keyword analysis."""
        text_lower = text.lower()
        scores: dict[str, int] = {}

        for domain, keywords in DOMAIN_KEYWORDS.items():
            score = sum(1 for kw in keywords if kw in text_lower)
            if score > 0:
                scores[domain] = score

        if not scores:
            return "general"

        return max(scores, key=scores.get)

    def _assess_complexity(self, text: str) -> str:
        """Assess task complexity from text signals."""
        text_lower = text.lower()
        word_count = len(text.split())

        # Check explicit complexity indicators
        for level, indicators in COMPLEXITY_INDICATORS.items():
            if any(ind in text_lower for ind in indicators):
                if level == "high":
                    return "high"
                elif level == "low" and word_count < 100:
                    return "low"

        # Heuristic: longer prompts tend to be more complex
        if word_count > 500:
            return "high"
        elif word_count > 150:
            return "medium"
        else:
            return "low"

    def _select_model(
        self,
        domain: str,
        complexity: str,
        constraints: dict[str, Any],
    ) -> ModelProfile:
        """Select the best model based on domain, complexity, and constraints."""
        available = [p for p in self._profiles.values() if p.available]
        if not available:
            return self._default_profiles()[0]

        max_cost = constraints.get("max_cost_per_1k_tokens")
        max_latency = constraints.get("max_latency_ms")

        # Filter by constraints
        candidates = available
        if max_cost is not None:
            candidates = [p for p in candidates if p.cost_per_1k_tokens <= max_cost]
        if max_latency is not None:
            candidates = [p for p in candidates if p.avg_latency_ms <= max_latency]

        if not candidates:
            candidates = available  # Fall back to all available

        # Score each candidate
        scored: list[tuple[float, ModelProfile]] = []
        for profile in candidates:
            score = self._score_model(profile, domain, complexity)
            scored.append((score, profile))

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]

    def _score_model(self, profile: ModelProfile, domain: str, complexity: str) -> float:
        """Score a model for a given domain and complexity."""
        base_score = profile.quality_score

        # Domain affinity bonus
        domain_score = profile.domain_scores.get(domain, 0.5)
        base_score += domain_score * 0.3

        # Complexity matching
        if complexity == "high" and profile.quality_score >= 0.85:
            base_score += 0.15
        elif complexity == "low" and profile.cost_per_1k_tokens < 0.01:
            base_score += 0.1  # Prefer cheaper models for simple tasks

        # Optimization target adjustments
        if self._optimization_target == "quality":
            base_score += profile.quality_score * 0.2
        elif self._optimization_target == "speed":
            base_score += max(0, (5000 - profile.avg_latency_ms) / 5000) * 0.3
        elif self._optimization_target == "cost":
            base_score += max(0, (0.1 - profile.cost_per_1k_tokens) / 0.1) * 0.3

        return base_score

    def _optimal_temperature(self, domain: str, complexity: str) -> float:
        """Determine optimal temperature for the task."""
        temperature_map = {
            ("qa_testing", "high"): 0.2,
            ("qa_testing", "medium"): 0.3,
            ("qa_testing", "low"): 0.3,
            ("code_generation", "high"): 0.2,
            ("code_generation", "medium"): 0.3,
            ("code_generation", "low"): 0.4,
            ("data_analysis", "high"): 0.1,
            ("data_analysis", "medium"): 0.2,
            ("data_analysis", "low"): 0.3,
            ("content_creation", "high"): 0.7,
            ("content_creation", "medium"): 0.6,
            ("content_creation", "low"): 0.5,
            ("reasoning", "high"): 0.3,
            ("reasoning", "medium"): 0.4,
            ("reasoning", "low"): 0.5,
        }
        return temperature_map.get((domain, complexity), 0.3)

    def _select_prompt_strategy(self, domain: str, complexity: str) -> str:
        """Select the best prompt strategy for the task."""
        if complexity == "high":
            if domain in ("reasoning", "data_analysis"):
                return "chain_of_thought"
            return "structured"
        elif complexity == "medium":
            if domain == "qa_testing":
                return "structured"
            return "standard"
        else:
            return "standard"

    def _estimate_max_tokens(self, text: str, complexity: str) -> int:
        """Estimate the max tokens needed for the response."""
        input_tokens = len(text.split()) * 1.3  # Rough token estimate
        if complexity == "high":
            return min(8000, max(4000, int(input_tokens * 2)))
        elif complexity == "medium":
            return min(4000, max(2000, int(input_tokens * 1.5)))
        else:
            return min(2000, max(1000, int(input_tokens)))

    def _find_alternative_model(
        self, domain: str, complexity: str, exclude: str,
    ) -> ModelProfile | None:
        """Find an alternative model when the primary choice has poor history."""
        candidates = [
            p for p in self._profiles.values()
            if p.available and p.model != exclude
        ]
        if not candidates:
            return None

        scored = [(self._score_model(p, domain, complexity), p) for p in candidates]
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1] if scored else None

    def update_model_performance(
        self,
        model: str,
        domain: str,
        success: bool,
        latency_ms: float,
        tokens_used: int,
    ) -> None:
        """Update performance tracking for a model after execution."""
        cache_key = f"{model}:{domain}"
        if cache_key not in self._performance_cache:
            self._performance_cache[cache_key] = {
                "total": 0, "successes": 0, "total_latency": 0, "total_tokens": 0,
            }

        stats = self._performance_cache[cache_key]
        stats["total"] += 1
        if success:
            stats["successes"] += 1
        stats["total_latency"] += latency_ms
        stats["total_tokens"] += tokens_used

        # Update model profile with running averages
        if model in self._profiles:
            profile = self._profiles[model]
            if stats["total"] > 0:
                profile.avg_latency_ms = stats["total_latency"] / stats["total"]
                profile.domain_scores[domain] = stats["successes"] / stats["total"]

    @staticmethod
    def _default_profiles() -> list[ModelProfile]:
        """Default model profiles for common providers."""
        return [
            ModelProfile(
                provider="openai",
                model="gpt-5.4",
                strengths=["general", "code", "reasoning", "qa_testing"],
                cost_per_1k_tokens=0.03,
                avg_latency_ms=2000,
                max_context_tokens=128000,
                quality_score=0.92,
                domain_scores={
                    "qa_testing": 0.90,
                    "code_generation": 0.92,
                    "data_analysis": 0.88,
                    "content_creation": 0.85,
                    "reasoning": 0.93,
                },
            ),
            ModelProfile(
                provider="openai",
                model="gpt-4o",
                strengths=["speed", "general", "cost-effective"],
                cost_per_1k_tokens=0.015,
                avg_latency_ms=1200,
                max_context_tokens=128000,
                quality_score=0.85,
                domain_scores={
                    "qa_testing": 0.82,
                    "code_generation": 0.84,
                    "data_analysis": 0.80,
                    "content_creation": 0.83,
                    "reasoning": 0.82,
                },
            ),
            ModelProfile(
                provider="anthropic",
                model="claude-sonnet-4-20250514",
                strengths=["reasoning", "safety", "long-context", "qa_testing"],
                cost_per_1k_tokens=0.015,
                avg_latency_ms=1800,
                max_context_tokens=200000,
                quality_score=0.90,
                domain_scores={
                    "qa_testing": 0.91,
                    "code_generation": 0.89,
                    "data_analysis": 0.87,
                    "content_creation": 0.88,
                    "reasoning": 0.92,
                },
            ),
            ModelProfile(
                provider="anthropic",
                model="claude-opus-4-20250514",
                strengths=["complex-reasoning", "analysis", "long-form"],
                cost_per_1k_tokens=0.075,
                avg_latency_ms=4000,
                max_context_tokens=200000,
                quality_score=0.96,
                domain_scores={
                    "qa_testing": 0.94,
                    "code_generation": 0.95,
                    "data_analysis": 0.95,
                    "content_creation": 0.93,
                    "reasoning": 0.97,
                },
            ),
        ]
