"""
Advanced AI Workflow Generation Engine
=======================================

A comprehensive, production-grade workflow orchestration system for chaining
AI models, APIs, and tools with intelligent routing, adaptive learning,
memory management, human-in-the-loop checkpoints, monitoring, plugin
architecture, and robust security guardrails.

Modules
-------
- **core**          – Workflow definition, DAG execution, conditional branching
- **routing**       – Context-aware dynamic model/strategy selection
- **learning**      – Adaptive self-optimization from execution history
- **memory**        – Short-term, long-term, vector, and knowledge-graph state
- **checkpoints**   – Human-in-the-loop approval gates and feedback loops
- **monitoring**    – Real-time logging, cost tracking, analytics dashboard
- **plugins**       – Modular plugin interface for tools and services
- **security**      – Input validation, guardrails, RBAC, prompt-injection detection
- **templates**     – Pre-built workflow templates for common QA use cases
"""

__version__ = "2.0.0"

from ai.workflow_engine.core.engine import WorkflowEngine
from ai.workflow_engine.core.models import (
    Workflow,
    WorkflowNode,
    WorkflowEdge,
    WorkflowExecution,
    NodeResult,
    WorkflowStatus,
    NodeType,
)

__all__ = [
    "WorkflowEngine",
    "Workflow",
    "WorkflowNode",
    "WorkflowEdge",
    "WorkflowExecution",
    "NodeResult",
    "WorkflowStatus",
    "NodeType",
]
