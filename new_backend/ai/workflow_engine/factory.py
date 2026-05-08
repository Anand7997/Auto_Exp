"""
Workflow Engine Factory
========================

Creates and configures a fully-wired WorkflowEngine instance with all
subsystems: routing, learning, memory, checkpoints, monitoring, plugins, security.

Usage:
    from ai.workflow_engine.factory import create_workflow_engine
    engine = create_workflow_engine()
    result = engine.execute(workflow, input_data={"prompt": "..."})
"""

from __future__ import annotations

import logging
from typing import Any

from ai.workflow_engine.checkpoints.checkpoint_manager import CheckpointManager
from ai.workflow_engine.core.engine import WorkflowEngine
from ai.workflow_engine.learning.adaptive_engine import AdaptiveLearningEngine
from ai.workflow_engine.memory.manager import MemoryManager
from ai.workflow_engine.monitoring.monitor import WorkflowMonitor
from ai.workflow_engine.plugins.registry import (
    HTTPClientPlugin,
    JSONTransformPlugin,
    PluginRegistry,
)
from ai.workflow_engine.routing.router import DynamicRouter
from ai.workflow_engine.security.guardrails import SecurityManager

logger = logging.getLogger(__name__)


def _make_event_callback():
    """Build a workflow event callback that emits socket events."""
    try:
        from extensions import socketio

        def _callback(event: dict[str, Any]) -> None:
            try:
                socketio.emit("workflow_node_update", event)
            except Exception:
                pass

        return _callback
    except Exception:
        return None


def _make_notification_callback():
    """Build a checkpoint notification callback that emits socket events."""
    try:
        from extensions import socketio

        def _notify(checkpoint: Any) -> None:
            try:
                payload = checkpoint.to_dict() if hasattr(checkpoint, "to_dict") else {"checkpoint_id": str(checkpoint)}
                socketio.emit("checkpoint_pending", payload)
            except Exception:
                pass

        return _notify
    except Exception:
        return None


# Singleton instance
_engine_instance: WorkflowEngine | None = None
_monitor_instance: WorkflowMonitor | None = None
_learning_instance: AdaptiveLearningEngine | None = None
_memory_instance: MemoryManager | None = None
_checkpoint_instance: CheckpointManager | None = None
_security_instance: SecurityManager | None = None
_plugin_instance: PluginRegistry | None = None
_router_instance: DynamicRouter | None = None


def create_workflow_engine(
    *,
    event_callback=None,
    notification_callback=None,
    audit_callback=None,
    optimization_target: str = "balanced",
    max_workers: int = 8,
    force_new: bool = False,
) -> WorkflowEngine:
    """
    Create a fully configured WorkflowEngine with all subsystems.

    Parameters
    ----------
    event_callback : callable, optional
        Called for real-time monitoring events (node started, completed, etc.)
    notification_callback : callable, optional
        Called when human review checkpoints are created
    audit_callback : callable, optional
        Called for security audit events
    optimization_target : str
        Router optimization: 'quality' | 'speed' | 'cost' | 'balanced'
    max_workers : int
        Maximum parallel execution threads
    force_new : bool
        Force creation of a new instance (ignore singleton)

    Returns
    -------
    WorkflowEngine
        Fully configured engine ready for workflow execution
    """
    global _engine_instance, _monitor_instance, _learning_instance
    global _memory_instance, _checkpoint_instance, _security_instance
    global _plugin_instance, _router_instance

    if _engine_instance is not None and not force_new:
        return _engine_instance

    # Inject socket-based callbacks if none provided
    if event_callback is None:
        event_callback = _make_event_callback()
    if notification_callback is None:
        notification_callback = _make_notification_callback()

    # 1. Create subsystems
    _learning_instance = AdaptiveLearningEngine()

    _router_instance = DynamicRouter(
        optimization_target=optimization_target,
        learning_engine=_learning_instance,
    )

    _memory_instance = MemoryManager(
        short_term_ttl=3600.0,
        long_term_max_entries=10000,
        cache_max_entries=5000,
        cache_ttl=86400.0,
    )

    _checkpoint_instance = CheckpointManager(
        default_timeout=86400.0,
        notification_callback=notification_callback,
    )

    _monitor_instance = WorkflowMonitor(
        max_traces=1000,
        event_callback=event_callback,
    )

    _security_instance = SecurityManager(
        enable_injection_detection=True,
        enable_content_safety=True,
        enable_pii_detection=False,
        enable_rate_limiting=True,
        audit_log_callback=audit_callback,
    )

    _plugin_instance = PluginRegistry()

    # Register built-in plugins
    _plugin_instance.register(JSONTransformPlugin())
    _plugin_instance.register(HTTPClientPlugin(), config={"timeout": 30})

    # 2. Create the engine with all subsystems wired
    _engine_instance = WorkflowEngine(
        router=_router_instance,
        memory_manager=_memory_instance,
        monitor=_monitor_instance,
        security_manager=_security_instance,
        plugin_registry=_plugin_instance,
        checkpoint_manager=_checkpoint_instance,
        learning_engine=_learning_instance,
        max_workers=max_workers,
    )

    logger.info("WorkflowEngine created with all subsystems")
    return _engine_instance


def get_engine() -> WorkflowEngine:
    """Get the singleton engine instance, creating it if needed."""
    if _engine_instance is None:
        return create_workflow_engine()
    return _engine_instance


def get_monitor() -> WorkflowMonitor:
    """Get the singleton monitor instance."""
    if _monitor_instance is None:
        create_workflow_engine()
    return _monitor_instance  # type: ignore


def get_learning_engine() -> AdaptiveLearningEngine:
    """Get the singleton learning engine instance."""
    if _learning_instance is None:
        create_workflow_engine()
    return _learning_instance  # type: ignore


def get_memory_manager() -> MemoryManager:
    """Get the singleton memory manager instance."""
    if _memory_instance is None:
        create_workflow_engine()
    return _memory_instance  # type: ignore


def get_checkpoint_manager() -> CheckpointManager:
    """Get the singleton checkpoint manager instance."""
    if _checkpoint_instance is None:
        create_workflow_engine()
    return _checkpoint_instance  # type: ignore


def get_security_manager() -> SecurityManager:
    """Get the singleton security manager instance."""
    if _security_instance is None:
        create_workflow_engine()
    return _security_instance  # type: ignore


def get_plugin_registry() -> PluginRegistry:
    """Get the singleton plugin registry instance."""
    if _plugin_instance is None:
        create_workflow_engine()
    return _plugin_instance  # type: ignore


def get_router() -> DynamicRouter:
    """Get the singleton router instance."""
    if _router_instance is None:
        create_workflow_engine()
    return _router_instance  # type: ignore
