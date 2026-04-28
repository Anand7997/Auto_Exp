"""
Adaptive Learning & Self-Optimization Engine
=============================================

Learns from previous workflow executions to continuously improve:
- Model selection accuracy
- Token usage optimization
- Latency reduction
- Prompt template effectiveness
- Error pattern recognition and prevention
- Bottleneck identification and resolution
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ExecutionMetrics:
    """Aggregated metrics for a specific model/domain/complexity combination."""
    total_executions: int = 0
    successful_executions: int = 0
    failed_executions: int = 0
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)
    error_patterns: dict[str, int] = field(default_factory=dict)
    last_updated: str = ""

    @property
    def success_rate(self) -> float:
        if self.total_executions == 0:
            return 0.0
        return self.successful_executions / self.total_executions

    @property
    def avg_latency_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        return statistics.mean(self.latencies_ms)

    @property
    def p95_latency_ms(self) -> float:
        if len(self.latencies_ms) < 2:
            return self.avg_latency_ms
        sorted_latencies = sorted(self.latencies_ms)
        idx = int(len(sorted_latencies) * 0.95)
        return sorted_latencies[min(idx, len(sorted_latencies) - 1)]

    @property
    def avg_tokens_per_execution(self) -> float:
        if self.total_executions == 0:
            return 0.0
        return self.total_tokens_used / self.total_executions

    @property
    def avg_cost_per_execution(self) -> float:
        if self.total_executions == 0:
            return 0.0
        return self.total_cost_usd / self.total_executions

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_executions": self.total_executions,
            "successful_executions": self.successful_executions,
            "failed_executions": self.failed_executions,
            "success_rate": round(self.success_rate, 4),
            "total_tokens_used": self.total_tokens_used,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "p95_latency_ms": round(self.p95_latency_ms, 2),
            "avg_tokens_per_execution": round(self.avg_tokens_per_execution, 1),
            "avg_cost_per_execution": round(self.avg_cost_per_execution, 6),
            "error_patterns": dict(self.error_patterns),
            "last_updated": self.last_updated,
        }


@dataclass
class OptimizationSuggestion:
    """A concrete suggestion for improving workflow performance."""
    category: str = ""       # model_switch | temperature_tune | prompt_optimize | token_reduce | retry_adjust
    severity: str = "medium"  # low | medium | high | critical
    description: str = ""
    current_value: Any = None
    suggested_value: Any = None
    expected_improvement: str = ""
    confidence: float = 0.0
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "severity": self.severity,
            "description": self.description,
            "current_value": self.current_value,
            "suggested_value": self.suggested_value,
            "expected_improvement": self.expected_improvement,
            "confidence": round(self.confidence, 3),
            "evidence": self.evidence,
        }


class AdaptiveLearningEngine:
    """
    Learns from workflow execution history and provides optimization suggestions.

    Tracks performance metrics per model, domain, complexity, and workflow,
    then generates actionable recommendations for improvement.
    """

    def __init__(self, *, max_history_per_key: int = 500):
        self._max_history = max_history_per_key
        # Metrics indexed by "model:domain:complexity"
        self._model_metrics: dict[str, ExecutionMetrics] = defaultdict(ExecutionMetrics)
        # Metrics indexed by workflow_id
        self._workflow_metrics: dict[str, ExecutionMetrics] = defaultdict(ExecutionMetrics)
        # Node-level bottleneck tracking: node_name -> list of durations
        self._node_durations: dict[str, list[float]] = defaultdict(list)
        # Prompt effectiveness: prompt_hash -> success_rate
        self._prompt_effectiveness: dict[str, dict[str, Any]] = {}
        # Execution history for trend analysis
        self._execution_history: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def record_execution(self, execution) -> None:
        """Record a completed workflow execution for learning."""
        from ai.workflow_engine.core.models import WorkflowExecution

        if not isinstance(execution, WorkflowExecution):
            return

        timestamp = datetime.now(timezone.utc).isoformat()

        # Record workflow-level metrics
        wf_metrics = self._workflow_metrics[execution.workflow_id]
        wf_metrics.total_executions += 1
        if execution.status.value == "completed":
            wf_metrics.successful_executions += 1
        else:
            wf_metrics.failed_executions += 1
            if execution.error:
                error_key = self._classify_error(execution.error)
                wf_metrics.error_patterns[error_key] = wf_metrics.error_patterns.get(error_key, 0) + 1

        wf_metrics.total_tokens_used += execution.total_tokens_used
        wf_metrics.total_cost_usd += execution.total_cost_usd
        wf_metrics.latencies_ms.append(execution.total_duration_ms)
        if len(wf_metrics.latencies_ms) > self._max_history:
            wf_metrics.latencies_ms = wf_metrics.latencies_ms[-self._max_history:]
        wf_metrics.last_updated = timestamp

        # Record node-level metrics
        for node_id, node_result in execution.node_results.items():
            # Model-level metrics
            if node_result.model_used:
                domain = execution.execution_context.get("domain", "general")
                complexity = execution.execution_context.get("complexity", "medium")
                key = f"{node_result.model_used}:{domain}:{complexity}"

                m = self._model_metrics[key]
                m.total_executions += 1
                if node_result.status == "success":
                    m.successful_executions += 1
                else:
                    m.failed_executions += 1
                    if node_result.error:
                        err_key = self._classify_error(node_result.error)
                        m.error_patterns[err_key] = m.error_patterns.get(err_key, 0) + 1

                m.total_tokens_used += node_result.tokens_used
                m.total_cost_usd += node_result.estimated_cost_usd
                m.latencies_ms.append(node_result.duration_ms)
                if len(m.latencies_ms) > self._max_history:
                    m.latencies_ms = m.latencies_ms[-self._max_history:]
                m.last_updated = timestamp

            # Node bottleneck tracking
            self._node_durations[node_result.node_name].append(node_result.duration_ms)
            if len(self._node_durations[node_result.node_name]) > self._max_history:
                self._node_durations[node_result.node_name] = (
                    self._node_durations[node_result.node_name][-self._max_history:]
                )

        # Store execution summary for trend analysis
        self._execution_history.append({
            "execution_id": execution.id,
            "workflow_id": execution.workflow_id,
            "status": execution.status.value,
            "duration_ms": execution.total_duration_ms,
            "tokens_used": execution.total_tokens_used,
            "cost_usd": execution.total_cost_usd,
            "node_count": len(execution.node_results),
            "timestamp": timestamp,
        })
        if len(self._execution_history) > self._max_history * 2:
            self._execution_history = self._execution_history[-self._max_history:]

    # ------------------------------------------------------------------
    # Querying
    # ------------------------------------------------------------------

    def get_model_performance(
        self,
        model: str,
        domain: str = "general",
        complexity: str = "medium",
    ) -> dict[str, Any] | None:
        """Get performance metrics for a specific model/domain/complexity."""
        key = f"{model}:{domain}:{complexity}"
        metrics = self._model_metrics.get(key)
        if not metrics or metrics.total_executions == 0:
            return None
        return metrics.to_dict()

    def get_workflow_performance(self, workflow_id: str) -> dict[str, Any] | None:
        """Get performance metrics for a specific workflow."""
        metrics = self._workflow_metrics.get(workflow_id)
        if not metrics or metrics.total_executions == 0:
            return None
        return metrics.to_dict()

    def get_bottlenecks(self, top_n: int = 5) -> list[dict[str, Any]]:
        """Identify the slowest nodes across all workflows."""
        bottlenecks = []
        for node_name, durations in self._node_durations.items():
            if len(durations) < 3:
                continue
            avg = statistics.mean(durations)
            bottlenecks.append({
                "node_name": node_name,
                "avg_duration_ms": round(avg, 2),
                "max_duration_ms": round(max(durations), 2),
                "execution_count": len(durations),
                "p95_duration_ms": round(
                    sorted(durations)[int(len(durations) * 0.95)] if len(durations) > 1 else avg, 2
                ),
            })

        bottlenecks.sort(key=lambda x: x["avg_duration_ms"], reverse=True)
        return bottlenecks[:top_n]

    def get_optimization_suggestions(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        """Generate optimization suggestions based on collected metrics."""
        suggestions: list[OptimizationSuggestion] = []

        # 1. Model performance suggestions
        for key, metrics in self._model_metrics.items():
            if metrics.total_executions < 5:
                continue

            model, domain, complexity = key.split(":")

            # Low success rate
            if metrics.success_rate < 0.7:
                suggestions.append(OptimizationSuggestion(
                    category="model_switch",
                    severity="high",
                    description=f"Model {model} has low success rate ({metrics.success_rate:.0%}) for {domain}/{complexity} tasks",
                    current_value=model,
                    suggested_value=self._suggest_better_model(domain, complexity, exclude=model),
                    expected_improvement=f"Improve success rate from {metrics.success_rate:.0%} to estimated 85%+",
                    confidence=min(0.9, metrics.total_executions / 20),
                    evidence={"success_rate": metrics.success_rate, "executions": metrics.total_executions},
                ))

            # High token usage
            if metrics.avg_tokens_per_execution > 3000:
                suggestions.append(OptimizationSuggestion(
                    category="token_reduce",
                    severity="medium",
                    description=f"High average token usage ({metrics.avg_tokens_per_execution:.0f}) for {model} on {domain} tasks",
                    current_value=int(metrics.avg_tokens_per_execution),
                    suggested_value="Optimize prompts to reduce token usage by 20-30%",
                    expected_improvement=f"Reduce cost from ${metrics.avg_cost_per_execution:.4f} to ~${metrics.avg_cost_per_execution * 0.7:.4f} per execution",
                    confidence=0.7,
                    evidence={"avg_tokens": metrics.avg_tokens_per_execution, "avg_cost": metrics.avg_cost_per_execution},
                ))

            # High latency
            if metrics.p95_latency_ms > 10000:
                suggestions.append(OptimizationSuggestion(
                    category="model_switch",
                    severity="medium",
                    description=f"High P95 latency ({metrics.p95_latency_ms:.0f}ms) for {model} on {domain} tasks",
                    current_value=f"{metrics.p95_latency_ms:.0f}ms",
                    suggested_value="Consider a faster model or enable response caching",
                    expected_improvement="Reduce P95 latency by 40-60%",
                    confidence=0.6,
                    evidence={"p95_latency": metrics.p95_latency_ms, "avg_latency": metrics.avg_latency_ms},
                ))

        # 2. Bottleneck suggestions
        bottlenecks = self.get_bottlenecks(top_n=3)
        for bn in bottlenecks:
            if bn["avg_duration_ms"] > 5000:
                suggestions.append(OptimizationSuggestion(
                    category="bottleneck",
                    severity="high" if bn["avg_duration_ms"] > 15000 else "medium",
                    description=f"Node '{bn['node_name']}' is a bottleneck (avg {bn['avg_duration_ms']:.0f}ms)",
                    current_value=f"{bn['avg_duration_ms']:.0f}ms avg",
                    suggested_value="Add caching, parallelize, or optimize the node logic",
                    expected_improvement="Reduce workflow total duration by 20-40%",
                    confidence=min(0.85, bn["execution_count"] / 10),
                    evidence=bn,
                ))

        # 3. Error pattern suggestions
        for key, metrics in self._model_metrics.items():
            for error_type, count in metrics.error_patterns.items():
                if count >= 3:
                    suggestions.append(OptimizationSuggestion(
                        category="retry_adjust",
                        severity="medium",
                        description=f"Recurring error pattern '{error_type}' ({count} occurrences)",
                        current_value=f"{count} failures",
                        suggested_value=f"Add specific handling for '{error_type}' errors",
                        expected_improvement="Reduce failure rate by handling known error patterns",
                        confidence=min(0.8, count / 10),
                        evidence={"error_type": error_type, "count": count, "model_key": key},
                    ))

        # Sort by severity and confidence
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        suggestions.sort(key=lambda s: (severity_order.get(s.severity, 4), -s.confidence))

        return [s.to_dict() for s in suggestions]

    def get_trends(self, window_size: int = 10) -> dict[str, Any]:
        """Analyze recent execution trends."""
        if len(self._execution_history) < 2:
            return {"trend": "insufficient_data", "executions_analyzed": len(self._execution_history)}

        recent = self._execution_history[-window_size:]
        older = self._execution_history[-(window_size * 2):-window_size] if len(self._execution_history) > window_size else []

        recent_success = sum(1 for e in recent if e["status"] == "completed") / len(recent)
        recent_avg_duration = statistics.mean(e["duration_ms"] for e in recent) if recent else 0
        recent_avg_cost = statistics.mean(e["cost_usd"] for e in recent) if recent else 0

        trends = {
            "recent_success_rate": round(recent_success, 4),
            "recent_avg_duration_ms": round(recent_avg_duration, 2),
            "recent_avg_cost_usd": round(recent_avg_cost, 6),
            "executions_analyzed": len(recent),
        }

        if older:
            older_success = sum(1 for e in older if e["status"] == "completed") / len(older)
            older_avg_duration = statistics.mean(e["duration_ms"] for e in older)
            older_avg_cost = statistics.mean(e["cost_usd"] for e in older)

            trends["success_rate_change"] = round(recent_success - older_success, 4)
            trends["duration_change_ms"] = round(recent_avg_duration - older_avg_duration, 2)
            trends["cost_change_usd"] = round(recent_avg_cost - older_avg_cost, 6)

            if recent_success > older_success:
                trends["trend"] = "improving"
            elif recent_success < older_success:
                trends["trend"] = "degrading"
            else:
                trends["trend"] = "stable"
        else:
            trends["trend"] = "baseline"

        return trends

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _classify_error(error_text: str) -> str:
        """Classify an error message into a category."""
        error_lower = error_text.lower()
        if "timeout" in error_lower or "timed out" in error_lower:
            return "timeout"
        if "rate limit" in error_lower or "429" in error_lower:
            return "rate_limit"
        if "token" in error_lower and ("limit" in error_lower or "exceed" in error_lower):
            return "token_limit"
        if "json" in error_lower and ("parse" in error_lower or "decode" in error_lower):
            return "json_parse"
        if "auth" in error_lower or "401" in error_lower or "403" in error_lower:
            return "authentication"
        if "connection" in error_lower or "network" in error_lower:
            return "network"
        if "budget" in error_lower or "cost" in error_lower:
            return "budget_exceeded"
        return "unknown"

    def _suggest_better_model(self, domain: str, complexity: str, exclude: str) -> str:
        """Suggest a better model based on historical performance."""
        best_model = None
        best_rate = 0.0

        for key, metrics in self._model_metrics.items():
            model, d, c = key.split(":")
            if model == exclude or d != domain:
                continue
            if metrics.total_executions >= 3 and metrics.success_rate > best_rate:
                best_rate = metrics.success_rate
                best_model = model

        if best_model:
            return best_model

        # Default suggestions
        if complexity == "high":
            return "claude-opus-4-20250514"
        return "gpt-5.4"
