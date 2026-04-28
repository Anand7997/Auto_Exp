"""
Real-Time Monitoring, Logging & Analytics
==========================================

Provides full observability for AI workflow executions:
- Detailed execution traces with timing breakdowns
- Cost tracking per node, workflow, and time period
- Performance metrics and success rate analysis
- Visual workflow mapping data for dashboard rendering
- Event-driven callbacks for real-time updates
"""

from __future__ import annotations

import logging
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class ExecutionTrace:
    """Complete trace of a workflow execution for observability."""
    execution_id: str = ""
    workflow_id: str = ""
    workflow_name: str = ""
    status: str = ""
    started_at: str = ""
    completed_at: str = ""
    duration_ms: float = 0.0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    node_traces: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    triggered_by: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name,
            "status": self.status,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_ms": self.duration_ms,
            "total_tokens": self.total_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "node_traces": self.node_traces,
            "events": self.events,
            "triggered_by": self.triggered_by,
        }


class WorkflowMonitor:
    """
    Centralized monitoring and analytics for the AI workflow engine.

    Collects execution traces, computes metrics, and provides
    dashboard-ready analytics data.
    """

    def __init__(
        self,
        *,
        max_traces: int = 1000,
        event_callback: Callable[[dict[str, Any]], None] | None = None,
    ):
        self._traces: list[ExecutionTrace] = []
        self._max_traces = max_traces
        self._event_callback = event_callback

        # Aggregated metrics
        self._workflow_stats: dict[str, dict[str, Any]] = defaultdict(lambda: {
            "total_runs": 0, "successes": 0, "failures": 0,
            "total_tokens": 0, "total_cost": 0.0, "durations": [],
        })
        self._model_usage: dict[str, dict[str, Any]] = defaultdict(lambda: {
            "calls": 0, "tokens": 0, "cost": 0.0, "errors": 0,
        })
        self._hourly_stats: dict[str, dict[str, Any]] = defaultdict(lambda: {
            "executions": 0, "tokens": 0, "cost": 0.0,
        })

    # ------------------------------------------------------------------
    # Event handlers (called by WorkflowEngine)
    # ------------------------------------------------------------------

    def on_workflow_started(self, execution) -> None:
        """Called when a workflow execution begins."""
        trace = ExecutionTrace(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            workflow_name=execution.workflow_name,
            status="running",
            started_at=execution.started_at or datetime.now(timezone.utc).isoformat(),
            triggered_by=execution.triggered_by,
        )
        self._traces.append(trace)
        if len(self._traces) > self._max_traces:
            self._traces = self._traces[-self._max_traces:]

        self._emit_event("workflow_started", {
            "execution_id": execution.id,
            "workflow_name": execution.workflow_name,
        })

    def on_workflow_completed(self, execution) -> None:
        """Called when a workflow execution completes (success or failure)."""
        trace = self._find_trace(execution.id)
        if trace:
            trace.status = execution.status.value
            trace.completed_at = execution.completed_at or datetime.now(timezone.utc).isoformat()
            trace.duration_ms = execution.total_duration_ms
            trace.total_tokens = execution.total_tokens_used
            trace.total_cost_usd = execution.total_cost_usd

            for node_id, result in execution.node_results.items():
                trace.node_traces.append(result.to_dict())

        # Update aggregated stats
        stats = self._workflow_stats[execution.workflow_id]
        stats["total_runs"] += 1
        if execution.status.value == "completed":
            stats["successes"] += 1
        else:
            stats["failures"] += 1
        stats["total_tokens"] += execution.total_tokens_used
        stats["total_cost"] += execution.total_cost_usd
        stats["durations"].append(execution.total_duration_ms)
        if len(stats["durations"]) > 500:
            stats["durations"] = stats["durations"][-500:]

        # Update model usage
        for result in execution.node_results.values():
            if result.model_used:
                mu = self._model_usage[result.model_used]
                mu["calls"] += 1
                mu["tokens"] += result.tokens_used
                mu["cost"] += result.estimated_cost_usd
                if result.status == "failed":
                    mu["errors"] += 1

        # Hourly stats
        hour_key = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H")
        hs = self._hourly_stats[hour_key]
        hs["executions"] += 1
        hs["tokens"] += execution.total_tokens_used
        hs["cost"] += execution.total_cost_usd

        self._emit_event("workflow_completed", {
            "execution_id": execution.id,
            "status": execution.status.value,
            "duration_ms": execution.total_duration_ms,
            "cost_usd": execution.total_cost_usd,
        })

    def on_node_started(self, execution_id: str, node_result) -> None:
        """Called when a node begins execution."""
        self._emit_event("node_started", {
            "execution_id": execution_id,
            "node_id": node_result.node_id,
            "node_name": node_result.node_name,
            "node_type": node_result.node_type.value,
        })

    def on_node_completed(self, execution_id: str, node_result) -> None:
        """Called when a node completes successfully."""
        self._emit_event("node_completed", {
            "execution_id": execution_id,
            "node_id": node_result.node_id,
            "node_name": node_result.node_name,
            "duration_ms": node_result.duration_ms,
            "tokens_used": node_result.tokens_used,
        })

    def on_node_failed(self, execution_id: str, node_result) -> None:
        """Called when a node fails."""
        self._emit_event("node_failed", {
            "execution_id": execution_id,
            "node_id": node_result.node_id,
            "node_name": node_result.node_name,
            "error": node_result.error,
            "retry_count": node_result.retry_count,
        })

    def on_checkpoint_created(self, execution_id: str, node_id: str) -> None:
        """Called when a human review checkpoint is created."""
        self._emit_event("checkpoint_created", {
            "execution_id": execution_id,
            "node_id": node_id,
        })

    # ------------------------------------------------------------------
    # Analytics API
    # ------------------------------------------------------------------

    def get_dashboard_data(self) -> dict[str, Any]:
        """Get comprehensive dashboard data for the monitoring UI."""
        return {
            "summary": self._get_summary(),
            "workflow_stats": self._get_workflow_stats(),
            "model_usage": self._get_model_usage(),
            "recent_executions": self._get_recent_executions(limit=20),
            "cost_breakdown": self._get_cost_breakdown(),
            "performance_metrics": self._get_performance_metrics(),
        }

    def get_execution_trace(self, execution_id: str) -> dict[str, Any] | None:
        """Get detailed trace for a specific execution."""
        trace = self._find_trace(execution_id)
        return trace.to_dict() if trace else None

    def get_recent_executions(self, limit: int = 20) -> list[dict[str, Any]]:
        """Get recent execution summaries."""
        return self._get_recent_executions(limit)

    def get_cost_report(self, period: str = "today") -> dict[str, Any]:
        """Get cost report for a time period."""
        return self._get_cost_breakdown()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _find_trace(self, execution_id: str) -> ExecutionTrace | None:
        for trace in reversed(self._traces):
            if trace.execution_id == execution_id:
                return trace
        return None

    def _emit_event(self, event_type: str, data: dict[str, Any]) -> None:
        event = {
            "type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **data,
        }

        trace = self._find_trace(data.get("execution_id", ""))
        if trace:
            trace.events.append(event)

        if self._event_callback:
            try:
                self._event_callback(event)
            except Exception as exc:
                logger.warning("Event callback failed: %s", exc)

    def _get_summary(self) -> dict[str, Any]:
        total_runs = sum(s["total_runs"] for s in self._workflow_stats.values())
        total_successes = sum(s["successes"] for s in self._workflow_stats.values())
        total_tokens = sum(s["total_tokens"] for s in self._workflow_stats.values())
        total_cost = sum(s["total_cost"] for s in self._workflow_stats.values())

        return {
            "total_executions": total_runs,
            "success_rate": round(total_successes / max(total_runs, 1), 4),
            "total_tokens_used": total_tokens,
            "total_cost_usd": round(total_cost, 4),
            "active_workflows": len(self._workflow_stats),
            "models_used": len(self._model_usage),
        }

    def _get_workflow_stats(self) -> list[dict[str, Any]]:
        results = []
        for wf_id, stats in self._workflow_stats.items():
            avg_duration = statistics.mean(stats["durations"]) if stats["durations"] else 0
            results.append({
                "workflow_id": wf_id,
                "total_runs": stats["total_runs"],
                "success_rate": round(stats["successes"] / max(stats["total_runs"], 1), 4),
                "avg_duration_ms": round(avg_duration, 2),
                "total_tokens": stats["total_tokens"],
                "total_cost_usd": round(stats["total_cost"], 4),
            })
        return sorted(results, key=lambda x: x["total_runs"], reverse=True)

    def _get_model_usage(self) -> list[dict[str, Any]]:
        results = []
        for model, usage in self._model_usage.items():
            results.append({
                "model": model,
                "total_calls": usage["calls"],
                "total_tokens": usage["tokens"],
                "total_cost_usd": round(usage["cost"], 4),
                "error_rate": round(usage["errors"] / max(usage["calls"], 1), 4),
            })
        return sorted(results, key=lambda x: x["total_calls"], reverse=True)

    def _get_recent_executions(self, limit: int = 20) -> list[dict[str, Any]]:
        recent = self._traces[-limit:]
        return [
            {
                "execution_id": t.execution_id,
                "workflow_name": t.workflow_name,
                "status": t.status,
                "duration_ms": t.duration_ms,
                "tokens": t.total_tokens,
                "cost_usd": round(t.total_cost_usd, 6),
                "started_at": t.started_at,
                "node_count": len(t.node_traces),
            }
            for t in reversed(recent)
        ]

    def _get_cost_breakdown(self) -> dict[str, Any]:
        by_model = {}
        for model, usage in self._model_usage.items():
            by_model[model] = round(usage["cost"], 4)

        by_workflow = {}
        for wf_id, stats in self._workflow_stats.items():
            by_workflow[wf_id] = round(stats["total_cost"], 4)

        return {
            "by_model": by_model,
            "by_workflow": by_workflow,
            "total_usd": round(sum(by_model.values()), 4),
        }

    def _get_performance_metrics(self) -> dict[str, Any]:
        all_durations = []
        for stats in self._workflow_stats.values():
            all_durations.extend(stats["durations"])

        if not all_durations:
            return {"avg_duration_ms": 0, "p50_ms": 0, "p95_ms": 0, "p99_ms": 0}

        sorted_d = sorted(all_durations)
        return {
            "avg_duration_ms": round(statistics.mean(sorted_d), 2),
            "p50_ms": round(sorted_d[len(sorted_d) // 2], 2),
            "p95_ms": round(sorted_d[int(len(sorted_d) * 0.95)], 2) if len(sorted_d) > 1 else round(sorted_d[0], 2),
            "p99_ms": round(sorted_d[int(len(sorted_d) * 0.99)], 2) if len(sorted_d) > 1 else round(sorted_d[0], 2),
            "total_executions": len(all_durations),
        }
