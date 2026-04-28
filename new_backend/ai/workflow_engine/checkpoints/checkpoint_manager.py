"""
Human-in-the-Loop Checkpoint Manager
======================================

Manages approval gates, review stages, and feedback loops at critical
decision points within workflows while maintaining automation efficiency.

Features:
- Configurable approval gates with timeout and auto-escalation
- Multi-reviewer support with quorum-based decisions
- Feedback collection and incorporation into workflow context
- Checkpoint history and audit trail
- Notification hooks for external alerting systems
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class Checkpoint:
    """A human review checkpoint in a workflow execution."""
    id: str = ""
    execution_id: str = ""
    node_id: str = ""
    node_name: str = ""
    status: str = "pending"  # pending | approved | rejected | expired | escalated
    review_data: Any = None
    config: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    resolved_at: str | None = None
    reviewer: str | None = None
    feedback: str = ""
    decision_metadata: dict[str, Any] = field(default_factory=dict)
    timeout_seconds: float = 86400.0  # 24 hours default
    required_approvers: int = 1
    approvals: list[dict[str, Any]] = field(default_factory=list)
    rejections: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_resolved(self) -> bool:
        return self.status in ("approved", "rejected", "expired", "escalated")

    @property
    def approval_count(self) -> int:
        return len(self.approvals)

    @property
    def has_quorum(self) -> bool:
        return self.approval_count >= self.required_approvers

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "execution_id": self.execution_id,
            "node_id": self.node_id,
            "node_name": self.node_name,
            "status": self.status,
            "review_data": self.review_data,
            "config": self.config,
            "created_at": self.created_at,
            "resolved_at": self.resolved_at,
            "reviewer": self.reviewer,
            "feedback": self.feedback,
            "timeout_seconds": self.timeout_seconds,
            "required_approvers": self.required_approvers,
            "approval_count": self.approval_count,
            "approvals": self.approvals,
            "rejections": self.rejections,
        }


class CheckpointManager:
    """
    Manages human-in-the-loop checkpoints across workflow executions.

    Provides:
    - Checkpoint creation and lifecycle management
    - Multi-reviewer approval with quorum
    - Timeout and auto-escalation
    - Notification hooks
    - Audit trail
    """

    def __init__(
        self,
        *,
        default_timeout: float = 86400.0,
        notification_callback: Callable[[Checkpoint], None] | None = None,
        escalation_callback: Callable[[Checkpoint], None] | None = None,
    ):
        self._checkpoints: dict[str, Checkpoint] = {}
        self._default_timeout = default_timeout
        self._notify = notification_callback
        self._escalate = escalation_callback
        self._decision_history: list[dict[str, Any]] = []

    def create_checkpoint(
        self,
        *,
        execution_id: str,
        node_id: str,
        node_name: str,
        review_data: Any = None,
        config: dict[str, Any] | None = None,
    ) -> Checkpoint:
        """Create a new checkpoint for human review."""
        import uuid

        config = config or {}
        checkpoint = Checkpoint(
            id=str(uuid.uuid4()),
            execution_id=execution_id,
            node_id=node_id,
            node_name=node_name,
            review_data=review_data,
            config=config,
            created_at=datetime.now(timezone.utc).isoformat(),
            timeout_seconds=float(config.get("timeout_seconds", self._default_timeout)),
            required_approvers=int(config.get("required_approvers", 1)),
        )

        self._checkpoints[checkpoint.id] = checkpoint

        logger.info(
            "Checkpoint created: %s for execution %s at node %s",
            checkpoint.id, execution_id, node_name,
        )

        if self._notify:
            try:
                self._notify(checkpoint)
            except Exception as exc:
                logger.warning("Checkpoint notification failed: %s", exc)

        return checkpoint

    def record_decision(
        self,
        *,
        execution_id: str,
        node_id: str,
        approved: bool,
        feedback: str = "",
        reviewer: str = "unknown",
    ) -> Checkpoint | None:
        """Record a human decision for a checkpoint."""
        checkpoint = self._find_checkpoint(execution_id, node_id)
        if not checkpoint:
            logger.warning("No checkpoint found for execution=%s, node=%s", execution_id, node_id)
            return None

        decision = {
            "reviewer": reviewer,
            "approved": approved,
            "feedback": feedback,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if approved:
            checkpoint.approvals.append(decision)
            if checkpoint.has_quorum:
                checkpoint.status = "approved"
                checkpoint.resolved_at = datetime.now(timezone.utc).isoformat()
                checkpoint.reviewer = reviewer
                checkpoint.feedback = feedback
        else:
            checkpoint.rejections.append(decision)
            checkpoint.status = "rejected"
            checkpoint.resolved_at = datetime.now(timezone.utc).isoformat()
            checkpoint.reviewer = reviewer
            checkpoint.feedback = feedback

        # Record in audit trail
        self._decision_history.append({
            "checkpoint_id": checkpoint.id,
            "execution_id": execution_id,
            "node_id": node_id,
            "node_name": checkpoint.node_name,
            "decision": "approved" if approved else "rejected",
            "reviewer": reviewer,
            "feedback": feedback,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        logger.info(
            "Checkpoint %s %s by %s",
            checkpoint.id, "approved" if approved else "rejected", reviewer,
        )

        return checkpoint

    def get_pending_checkpoints(
        self,
        execution_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get all pending checkpoints, optionally filtered by execution."""
        results = []
        for cp in self._checkpoints.values():
            if cp.is_resolved:
                continue
            if execution_id and cp.execution_id != execution_id:
                continue

            # Check timeout
            if cp.created_at:
                created = datetime.fromisoformat(cp.created_at)
                elapsed = (datetime.now(timezone.utc) - created).total_seconds()
                if elapsed > cp.timeout_seconds:
                    cp.status = "expired"
                    if self._escalate:
                        try:
                            self._escalate(cp)
                        except Exception:
                            pass
                    continue

            results.append(cp.to_dict())

        return results

    def get_checkpoint(self, checkpoint_id: str) -> dict[str, Any] | None:
        """Get a specific checkpoint by ID."""
        cp = self._checkpoints.get(checkpoint_id)
        return cp.to_dict() if cp else None

    def get_decision_history(
        self,
        execution_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Get the decision audit trail."""
        history = self._decision_history
        if execution_id:
            history = [h for h in history if h["execution_id"] == execution_id]
        return history[-limit:]

    def _find_checkpoint(self, execution_id: str, node_id: str) -> Checkpoint | None:
        """Find a checkpoint by execution and node ID."""
        for cp in self._checkpoints.values():
            if cp.execution_id == execution_id and cp.node_id == node_id and not cp.is_resolved:
                return cp
        return None
