"""
Core data models for the AI Workflow Engine.

Defines the complete type system for workflows, nodes, edges, executions,
and results using Python dataclasses for zero-dependency serialization.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Optional


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class WorkflowStatus(str, Enum):
    """Lifecycle states for a workflow execution."""
    DRAFT = "draft"
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"                # Human-in-the-loop checkpoint
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class NodeType(str, Enum):
    """Classification of workflow node capabilities."""
    AI_MODEL = "ai_model"            # LLM inference (OpenAI, Anthropic, etc.)
    API_CALL = "api_call"            # External REST/GraphQL API
    TOOL = "tool"                    # Internal tool execution
    TRANSFORM = "transform"          # Data transformation / mapping
    CONDITION = "condition"           # Conditional branching gate
    PARALLEL_FORK = "parallel_fork"  # Fan-out to parallel paths
    PARALLEL_JOIN = "parallel_join"  # Fan-in / barrier synchronization
    HUMAN_REVIEW = "human_review"    # Human-in-the-loop checkpoint
    LOOP = "loop"                    # Iterative loop construct
    SUBWORKFLOW = "subworkflow"      # Nested workflow invocation
    PLUGIN = "plugin"                # External plugin execution
    CACHE_LOOKUP = "cache_lookup"    # Semantic cache check
    MEMORY_READ = "memory_read"      # Read from memory store
    MEMORY_WRITE = "memory_write"    # Write to memory store
    AGGREGATOR = "aggregator"        # Combine multiple inputs
    VALIDATOR = "validator"          # Output validation / guardrail


class EdgeConditionType(str, Enum):
    """How an edge decides whether to activate."""
    ALWAYS = "always"
    ON_SUCCESS = "on_success"
    ON_FAILURE = "on_failure"
    ON_CONDITION = "on_condition"     # Evaluated via expression
    ON_APPROVAL = "on_approval"      # Human approved
    ON_REJECTION = "on_rejection"    # Human rejected


class RetryStrategy(str, Enum):
    """Retry behavior when a node fails."""
    NONE = "none"
    FIXED_DELAY = "fixed_delay"
    EXPONENTIAL_BACKOFF = "exponential_backoff"
    FALLBACK_MODEL = "fallback_model"
    FALLBACK_NODE = "fallback_node"


class Priority(str, Enum):
    """Execution priority levels."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ---------------------------------------------------------------------------
# Configuration sub-models
# ---------------------------------------------------------------------------

@dataclass
class RetryConfig:
    """Retry policy for a workflow node."""
    strategy: RetryStrategy = RetryStrategy.EXPONENTIAL_BACKOFF
    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 60.0
    fallback_model: str | None = None
    fallback_node_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy.value,
            "max_retries": self.max_retries,
            "base_delay_seconds": self.base_delay_seconds,
            "max_delay_seconds": self.max_delay_seconds,
            "fallback_model": self.fallback_model,
            "fallback_node_id": self.fallback_node_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RetryConfig:
        return cls(
            strategy=RetryStrategy(data.get("strategy", "exponential_backoff")),
            max_retries=int(data.get("max_retries", 3)),
            base_delay_seconds=float(data.get("base_delay_seconds", 1.0)),
            max_delay_seconds=float(data.get("max_delay_seconds", 60.0)),
            fallback_model=data.get("fallback_model"),
            fallback_node_id=data.get("fallback_node_id"),
        )


@dataclass
class AIModelConfig:
    """Configuration for an AI model invocation node."""
    provider: str = "openai"          # openai | anthropic | google | local
    model: str = "gpt-5.4"
    temperature: float = 0.3
    max_tokens: int = 4000
    top_p: float = 1.0
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    system_prompt: str = ""
    user_prompt_template: str = ""
    response_format: str = "json"     # json | text | structured
    timeout_seconds: float = 60.0
    stream: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "system_prompt": self.system_prompt,
            "user_prompt_template": self.user_prompt_template,
            "response_format": self.response_format,
            "timeout_seconds": self.timeout_seconds,
            "stream": self.stream,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AIModelConfig:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class RateLimitConfig:
    """Rate limiting configuration for a node."""
    requests_per_minute: int = 60
    tokens_per_minute: int = 100_000
    concurrent_limit: int = 5
    burst_allowance: int = 10

    def to_dict(self) -> dict[str, Any]:
        return {
            "requests_per_minute": self.requests_per_minute,
            "tokens_per_minute": self.tokens_per_minute,
            "concurrent_limit": self.concurrent_limit,
            "burst_allowance": self.burst_allowance,
        }


@dataclass
class SecurityConfig:
    """Security constraints for a node."""
    require_auth: bool = True
    allowed_roles: list[str] = field(default_factory=lambda: ["Admin", "User"])
    input_validation_enabled: bool = True
    output_filtering_enabled: bool = True
    prompt_injection_detection: bool = True
    max_input_length: int = 50_000
    max_output_length: int = 100_000
    content_safety_enabled: bool = True
    pii_detection_enabled: bool = False
    audit_logging: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "require_auth": self.require_auth,
            "allowed_roles": self.allowed_roles,
            "input_validation_enabled": self.input_validation_enabled,
            "output_filtering_enabled": self.output_filtering_enabled,
            "prompt_injection_detection": self.prompt_injection_detection,
            "max_input_length": self.max_input_length,
            "max_output_length": self.max_output_length,
            "content_safety_enabled": self.content_safety_enabled,
            "pii_detection_enabled": self.pii_detection_enabled,
            "audit_logging": self.audit_logging,
        }


# ---------------------------------------------------------------------------
# Core workflow graph models
# ---------------------------------------------------------------------------

@dataclass
class WorkflowNode:
    """
    A single node in the workflow DAG.

    Each node represents one discrete operation: an AI call, API request,
    data transformation, conditional branch, human review gate, etc.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    description: str = ""
    node_type: NodeType = NodeType.AI_MODEL
    config: dict[str, Any] = field(default_factory=dict)
    ai_config: AIModelConfig | None = None
    retry_config: RetryConfig = field(default_factory=RetryConfig)
    rate_limit: RateLimitConfig | None = None
    security: SecurityConfig = field(default_factory=SecurityConfig)
    timeout_seconds: float = 120.0
    priority: Priority = Priority.MEDIUM
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    # Input/output schema for validation
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None

    # Condition expression for CONDITION nodes (Python expression string)
    condition_expression: str | None = None

    # Loop configuration for LOOP nodes
    loop_max_iterations: int = 10
    loop_condition: str | None = None  # Continue-while expression

    # Plugin identifier for PLUGIN nodes
    plugin_id: str | None = None
    plugin_action: str | None = None

    # Subworkflow reference
    subworkflow_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "node_type": self.node_type.value,
            "config": self.config,
            "retry_config": self.retry_config.to_dict(),
            "security": self.security.to_dict(),
            "timeout_seconds": self.timeout_seconds,
            "priority": self.priority.value,
            "tags": self.tags,
            "metadata": self.metadata,
        }
        if self.ai_config:
            result["ai_config"] = self.ai_config.to_dict()
        if self.rate_limit:
            result["rate_limit"] = self.rate_limit.to_dict()
        if self.input_schema:
            result["input_schema"] = self.input_schema
        if self.output_schema:
            result["output_schema"] = self.output_schema
        if self.condition_expression:
            result["condition_expression"] = self.condition_expression
        if self.plugin_id:
            result["plugin_id"] = self.plugin_id
            result["plugin_action"] = self.plugin_action
        if self.subworkflow_id:
            result["subworkflow_id"] = self.subworkflow_id
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowNode:
        node = cls(
            id=data.get("id", str(uuid.uuid4())),
            name=data.get("name", ""),
            description=data.get("description", ""),
            node_type=NodeType(data.get("node_type", "ai_model")),
            config=data.get("config", {}),
            timeout_seconds=float(data.get("timeout_seconds", 120.0)),
            priority=Priority(data.get("priority", "medium")),
            tags=data.get("tags", []),
            metadata=data.get("metadata", {}),
            condition_expression=data.get("condition_expression"),
            loop_max_iterations=int(data.get("loop_max_iterations", 10)),
            loop_condition=data.get("loop_condition"),
            plugin_id=data.get("plugin_id"),
            plugin_action=data.get("plugin_action"),
            subworkflow_id=data.get("subworkflow_id"),
        )
        if "ai_config" in data:
            node.ai_config = AIModelConfig.from_dict(data["ai_config"])
        if "retry_config" in data:
            node.retry_config = RetryConfig.from_dict(data["retry_config"])
        if "security" in data:
            sec = data["security"]
            node.security = SecurityConfig(**{k: v for k, v in sec.items() if k in SecurityConfig.__dataclass_fields__})
        if "input_schema" in data:
            node.input_schema = data["input_schema"]
        if "output_schema" in data:
            node.output_schema = data["output_schema"]
        return node


@dataclass
class WorkflowEdge:
    """
    A directed edge connecting two nodes in the workflow DAG.

    Supports conditional activation, data mapping between nodes,
    and priority-based routing.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    source_node_id: str = ""
    target_node_id: str = ""
    condition_type: EdgeConditionType = EdgeConditionType.ON_SUCCESS
    condition_expression: str | None = None  # For ON_CONDITION type
    data_mapping: dict[str, str] = field(default_factory=dict)
    priority: int = 0  # Higher = evaluated first
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source_node_id": self.source_node_id,
            "target_node_id": self.target_node_id,
            "condition_type": self.condition_type.value,
            "condition_expression": self.condition_expression,
            "data_mapping": self.data_mapping,
            "priority": self.priority,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowEdge:
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            source_node_id=data.get("source_node_id", ""),
            target_node_id=data.get("target_node_id", ""),
            condition_type=EdgeConditionType(data.get("condition_type", "on_success")),
            condition_expression=data.get("condition_expression"),
            data_mapping=data.get("data_mapping", {}),
            priority=int(data.get("priority", 0)),
            label=data.get("label", ""),
        )


@dataclass
class Workflow:
    """
    Complete workflow definition as a directed acyclic graph (DAG).

    Contains nodes, edges, global configuration, and metadata.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    description: str = ""
    version: str = "1.0.0"
    nodes: list[WorkflowNode] = field(default_factory=list)
    edges: list[WorkflowEdge] = field(default_factory=list)
    entry_node_id: str | None = None
    global_config: dict[str, Any] = field(default_factory=dict)
    global_security: SecurityConfig = field(default_factory=SecurityConfig)
    tags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    created_by: str = ""
    status: WorkflowStatus = WorkflowStatus.DRAFT
    max_execution_time_seconds: float = 600.0
    max_total_cost_usd: float = 10.0

    def get_node(self, node_id: str) -> WorkflowNode | None:
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def get_outgoing_edges(self, node_id: str) -> list[WorkflowEdge]:
        return sorted(
            [e for e in self.edges if e.source_node_id == node_id],
            key=lambda e: e.priority,
            reverse=True,
        )

    def get_incoming_edges(self, node_id: str) -> list[WorkflowEdge]:
        return [e for e in self.edges if e.target_node_id == node_id]

    def get_entry_nodes(self) -> list[WorkflowNode]:
        if self.entry_node_id:
            node = self.get_node(self.entry_node_id)
            return [node] if node else []
        nodes_with_incoming = {e.target_node_id for e in self.edges}
        return [n for n in self.nodes if n.id not in nodes_with_incoming]

    def validate(self) -> list[str]:
        """Validate the workflow DAG structure. Returns list of error messages."""
        errors: list[str] = []
        if not self.nodes:
            errors.append("Workflow has no nodes")
            return errors

        node_ids = {n.id for n in self.nodes}
        for edge in self.edges:
            if edge.source_node_id not in node_ids:
                errors.append(f"Edge {edge.id} references unknown source node {edge.source_node_id}")
            if edge.target_node_id not in node_ids:
                errors.append(f"Edge {edge.id} references unknown target node {edge.target_node_id}")
            if edge.source_node_id == edge.target_node_id:
                errors.append(f"Edge {edge.id} creates a self-loop on node {edge.source_node_id}")

        entry_nodes = self.get_entry_nodes()
        if not entry_nodes:
            errors.append("Workflow has no entry nodes (all nodes have incoming edges)")

        # Check for cycles using DFS
        visited: set[str] = set()
        in_stack: set[str] = set()

        def _has_cycle(node_id: str) -> bool:
            if node_id in in_stack:
                return True
            if node_id in visited:
                return False
            visited.add(node_id)
            in_stack.add(node_id)
            for edge in self.get_outgoing_edges(node_id):
                if _has_cycle(edge.target_node_id):
                    return True
            in_stack.discard(node_id)
            return False

        for node in self.nodes:
            if _has_cycle(node.id):
                errors.append("Workflow contains a cycle (not a valid DAG)")
                break

        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "entry_node_id": self.entry_node_id,
            "global_config": self.global_config,
            "global_security": self.global_security.to_dict(),
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "created_by": self.created_by,
            "status": self.status.value,
            "max_execution_time_seconds": self.max_execution_time_seconds,
            "max_total_cost_usd": self.max_total_cost_usd,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Workflow:
        wf = cls(
            id=data.get("id", str(uuid.uuid4())),
            name=data.get("name", ""),
            description=data.get("description", ""),
            version=data.get("version", "1.0.0"),
            entry_node_id=data.get("entry_node_id"),
            global_config=data.get("global_config", {}),
            tags=data.get("tags", []),
            created_at=data.get("created_at", datetime.now(timezone.utc).isoformat()),
            updated_at=data.get("updated_at", datetime.now(timezone.utc).isoformat()),
            created_by=data.get("created_by", ""),
            status=WorkflowStatus(data.get("status", "draft")),
            max_execution_time_seconds=float(data.get("max_execution_time_seconds", 600.0)),
            max_total_cost_usd=float(data.get("max_total_cost_usd", 10.0)),
        )
        wf.nodes = [WorkflowNode.from_dict(n) for n in data.get("nodes", [])]
        wf.edges = [WorkflowEdge.from_dict(e) for e in data.get("edges", [])]
        if "global_security" in data:
            sec = data["global_security"]
            wf.global_security = SecurityConfig(**{k: v for k, v in sec.items() if k in SecurityConfig.__dataclass_fields__})
        return wf


# ---------------------------------------------------------------------------
# Execution result models
# ---------------------------------------------------------------------------

@dataclass
class NodeResult:
    """Result of executing a single workflow node."""
    node_id: str = ""
    node_name: str = ""
    node_type: NodeType = NodeType.AI_MODEL
    status: str = "pending"  # pending | running | success | failed | skipped | waiting
    output: Any = None
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: float = 0.0
    retry_count: int = 0
    model_used: str | None = None
    tokens_used: int = 0
    estimated_cost_usd: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_name": self.node_name,
            "node_type": self.node_type.value,
            "status": self.status,
            "output": self.output,
            "error": self.error,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_ms": self.duration_ms,
            "retry_count": self.retry_count,
            "model_used": self.model_used,
            "tokens_used": self.tokens_used,
            "estimated_cost_usd": self.estimated_cost_usd,
            "metadata": self.metadata,
        }


@dataclass
class WorkflowExecution:
    """Complete execution record for a workflow run."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    workflow_id: str = ""
    workflow_name: str = ""
    status: WorkflowStatus = WorkflowStatus.PENDING
    node_results: dict[str, NodeResult] = field(default_factory=dict)
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: Any = None
    started_at: str | None = None
    completed_at: str | None = None
    total_duration_ms: float = 0.0
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0
    error: str | None = None
    triggered_by: str = ""
    execution_context: dict[str, Any] = field(default_factory=dict)
    checkpoints: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_terminal(self) -> bool:
        return self.status in {
            WorkflowStatus.COMPLETED,
            WorkflowStatus.FAILED,
            WorkflowStatus.CANCELLED,
            WorkflowStatus.TIMED_OUT,
        }

    def add_node_result(self, result: NodeResult) -> None:
        self.node_results[result.node_id] = result
        self.total_tokens_used = sum(r.tokens_used for r in self.node_results.values())
        self.total_cost_usd = sum(r.estimated_cost_usd for r in self.node_results.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name,
            "status": self.status.value,
            "node_results": {k: v.to_dict() for k, v in self.node_results.items()},
            "input_data": self.input_data,
            "output_data": self.output_data,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "total_duration_ms": self.total_duration_ms,
            "total_tokens_used": self.total_tokens_used,
            "total_cost_usd": self.total_cost_usd,
            "error": self.error,
            "triggered_by": self.triggered_by,
            "execution_context": self.execution_context,
            "checkpoints": self.checkpoints,
        }
