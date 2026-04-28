"""
Core Workflow Engine – DAG-based execution with parallel paths,
conditional branching, retry strategies, and fallback mechanisms.

Integrates with all subsystems: routing, memory, monitoring, security, plugins.
"""

from __future__ import annotations

import json
import logging
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable

from ai.workflow_engine.core.models import (
    AIModelConfig,
    EdgeConditionType,
    NodeResult,
    NodeType,
    RetryStrategy,
    Workflow,
    WorkflowEdge,
    WorkflowExecution,
    WorkflowNode,
    WorkflowStatus,
)

logger = logging.getLogger(__name__)


class WorkflowEngineError(Exception):
    """Raised when the workflow engine encounters an unrecoverable error."""


class ExecutionContext:
    """Mutable execution context shared across all nodes in a single run."""

    def __init__(
        self,
        execution: WorkflowExecution,
        workflow: Workflow,
        shared_data: dict[str, Any],
        engine: WorkflowEngine,
    ):
        self.execution = execution
        self.workflow = workflow
        self.shared_data = shared_data
        self.engine = engine


class WorkflowEngine:
    """
    Advanced DAG-based workflow execution engine.

    Supports:
    - Sequential and parallel node execution
    - Conditional branching with expression evaluation
    - Retry with exponential backoff and model fallback
    - Human-in-the-loop pause/resume
    - Cost and token budget enforcement
    - Plugin-based node execution
    - Real-time monitoring callbacks
    """

    def __init__(
        self,
        *,
        router=None,
        memory_manager=None,
        monitor=None,
        security_manager=None,
        plugin_registry=None,
        checkpoint_manager=None,
        learning_engine=None,
        max_workers: int = 8,
    ):
        self._router = router
        self._memory = memory_manager
        self._monitor = monitor
        self._security = security_manager
        self._plugins = plugin_registry
        self._checkpoints = checkpoint_manager
        self._learning = learning_engine
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._active_executions: dict[str, WorkflowExecution] = {}
        self._paused_executions: dict[str, dict[str, Any]] = {}
        self._node_handlers: dict[NodeType, Callable] = self._register_default_handlers()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(
        self,
        workflow: Workflow,
        input_data: dict[str, Any] | None = None,
        triggered_by: str = "system",
        execution_context: dict[str, Any] | None = None,
    ) -> WorkflowExecution:
        """Execute a complete workflow synchronously."""
        errors = workflow.validate()
        if errors:
            raise WorkflowEngineError(f"Invalid workflow: {'; '.join(errors)}")

        execution = WorkflowExecution(
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            status=WorkflowStatus.RUNNING,
            input_data=input_data or {},
            started_at=datetime.now(timezone.utc).isoformat(),
            triggered_by=triggered_by,
            execution_context=execution_context or {},
        )
        self._active_executions[execution.id] = execution

        if self._monitor:
            self._monitor.on_workflow_started(execution)

        try:
            ctx = ExecutionContext(
                execution=execution,
                workflow=workflow,
                shared_data=dict(input_data or {}),
                engine=self,
            )

            entry_nodes = workflow.get_entry_nodes()
            if not entry_nodes:
                raise WorkflowEngineError("No entry nodes found in workflow")

            if len(entry_nodes) == 1:
                self._execute_node(ctx, entry_nodes[0])
            else:
                self._execute_parallel(ctx, entry_nodes)

            if execution.status == WorkflowStatus.PAUSED:
                pass
            elif execution.status == WorkflowStatus.WAITING_APPROVAL:
                pass
            elif any(r.status == "failed" for r in execution.node_results.values()):
                execution.status = WorkflowStatus.FAILED
                failed = [r for r in execution.node_results.values() if r.status == "failed"]
                execution.error = f"Failed nodes: {', '.join(r.node_name for r in failed)}"
            else:
                execution.status = WorkflowStatus.COMPLETED
                execution.output_data = self._collect_terminal_outputs(ctx)

        except WorkflowEngineError:
            execution.status = WorkflowStatus.FAILED
            execution.error = traceback.format_exc()
            raise
        except Exception as exc:
            execution.status = WorkflowStatus.FAILED
            execution.error = str(exc)
            logger.exception("Workflow execution failed: %s", exc)
        finally:
            if execution.status not in (WorkflowStatus.PAUSED, WorkflowStatus.WAITING_APPROVAL):
                execution.completed_at = datetime.now(timezone.utc).isoformat()
                if execution.started_at:
                    start = datetime.fromisoformat(execution.started_at)
                    end = datetime.fromisoformat(execution.completed_at)
                    execution.total_duration_ms = (end - start).total_seconds() * 1000

            if self._monitor:
                self._monitor.on_workflow_completed(execution)

            if self._learning and execution.is_terminal:
                self._learning.record_execution(execution)

            if execution.is_terminal:
                self._active_executions.pop(execution.id, None)

        return execution

    def resume(
        self,
        execution_id: str,
        approval_data: dict[str, Any] | None = None,
    ) -> WorkflowExecution:
        """Resume a paused workflow after human approval."""
        paused = self._paused_executions.get(execution_id)
        if not paused:
            raise WorkflowEngineError(f"No paused execution found: {execution_id}")

        execution = paused["execution"]
        ctx = paused["context"]
        pending_node = paused["pending_node"]

        approved = bool(approval_data and approval_data.get("approved", False))

        if self._checkpoints:
            self._checkpoints.record_decision(
                execution_id=execution_id,
                node_id=pending_node.id,
                approved=approved,
                feedback=approval_data.get("feedback", "") if approval_data else "",
                reviewer=approval_data.get("reviewer", "unknown") if approval_data else "unknown",
            )

        execution.checkpoints.append({
            "node_id": pending_node.id,
            "approved": approved,
            "feedback": approval_data.get("feedback", "") if approval_data else "",
            "reviewer": approval_data.get("reviewer", "unknown") if approval_data else "unknown",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        self._paused_executions.pop(execution_id, None)

        if approved:
            execution.status = WorkflowStatus.RUNNING
            node_result = execution.node_results.get(pending_node.id)
            if node_result:
                node_result.status = "success"
                node_result.metadata["approval"] = approval_data

            self._execute_successors(ctx, pending_node)

            if not any(r.status == "failed" for r in execution.node_results.values()):
                execution.status = WorkflowStatus.COMPLETED
                execution.output_data = self._collect_terminal_outputs(ctx)
            else:
                execution.status = WorkflowStatus.FAILED
        else:
            execution.status = WorkflowStatus.CANCELLED
            execution.error = f"Rejected at checkpoint: {pending_node.name}"

        execution.completed_at = datetime.now(timezone.utc).isoformat()
        return execution

    def cancel(self, execution_id: str) -> bool:
        """Cancel a running or paused execution."""
        execution = self._active_executions.get(execution_id)
        if not execution:
            paused = self._paused_executions.get(execution_id)
            if paused:
                execution = paused["execution"]
                self._paused_executions.pop(execution_id, None)
            else:
                return False

        execution.status = WorkflowStatus.CANCELLED
        execution.completed_at = datetime.now(timezone.utc).isoformat()
        self._active_executions.pop(execution_id, None)
        return True

    def get_execution(self, execution_id: str) -> WorkflowExecution | None:
        if execution_id in self._active_executions:
            return self._active_executions[execution_id]
        paused = self._paused_executions.get(execution_id)
        return paused["execution"] if paused else None

    def list_active_executions(self) -> list[dict[str, Any]]:
        results = []
        for ex in self._active_executions.values():
            results.append(ex.to_dict())
        for paused in self._paused_executions.values():
            results.append(paused["execution"].to_dict())
        return results

    def register_node_handler(self, node_type: NodeType, handler: Callable) -> None:
        self._node_handlers[node_type] = handler

    # ------------------------------------------------------------------
    # Internal execution logic
    # ------------------------------------------------------------------

    def _execute_node(self, ctx: ExecutionContext, node: WorkflowNode) -> NodeResult:
        """Execute a single node with retry, security, and monitoring."""
        # Budget check
        if ctx.execution.total_cost_usd >= ctx.workflow.max_total_cost_usd:
            result = NodeResult(
                node_id=node.id, node_name=node.name, node_type=node.node_type,
                status="failed",
                error=f"Cost budget exceeded: ${ctx.execution.total_cost_usd:.4f} >= ${ctx.workflow.max_total_cost_usd:.2f}",
            )
            ctx.execution.add_node_result(result)
            return result

        # Time limit check
        if ctx.execution.started_at:
            elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(ctx.execution.started_at)).total_seconds()
            if elapsed >= ctx.workflow.max_execution_time_seconds:
                ctx.execution.status = WorkflowStatus.TIMED_OUT
                result = NodeResult(
                    node_id=node.id, node_name=node.name, node_type=node.node_type,
                    status="failed", error="Workflow execution time limit exceeded",
                )
                ctx.execution.add_node_result(result)
                return result

        # Security pre-check
        if self._security and node.security.input_validation_enabled:
            input_data = self._gather_node_input(ctx, node)
            sec_result = self._security.validate_input(
                input_data=input_data, node_config=node,
                execution_context=ctx.execution.execution_context,
            )
            if not sec_result.get("allowed", True):
                result = NodeResult(
                    node_id=node.id, node_name=node.name, node_type=node.node_type,
                    status="failed",
                    error=f"Security validation failed: {sec_result.get('reason', 'Unknown')}",
                )
                ctx.execution.add_node_result(result)
                return result

        result = NodeResult(
            node_id=node.id, node_name=node.name, node_type=node.node_type,
            status="running", started_at=datetime.now(timezone.utc).isoformat(),
        )

        if self._monitor:
            self._monitor.on_node_started(ctx.execution.id, result)

        # Retry loop
        last_error = None
        for attempt in range(node.retry_config.max_retries + 1):
            try:
                result.retry_count = attempt
                output = self._dispatch_node(ctx, node, attempt)

                # Security post-check
                if self._security and node.security.output_filtering_enabled:
                    output = self._security.filter_output(output=output, node_config=node)

                result.status = "success"
                result.output = output
                result.completed_at = datetime.now(timezone.utc).isoformat()
                if result.started_at:
                    start = datetime.fromisoformat(result.started_at)
                    end = datetime.fromisoformat(result.completed_at)
                    result.duration_ms = (end - start).total_seconds() * 1000

                ctx.shared_data[f"node_{node.id}_output"] = output
                ctx.shared_data[f"node_{node.name}_output"] = output
                ctx.execution.add_node_result(result)

                if self._monitor:
                    self._monitor.on_node_completed(ctx.execution.id, result)

                # Human review pause
                if node.node_type == NodeType.HUMAN_REVIEW:
                    return self._handle_human_review(ctx, node, result)

                # Continue to successors
                self._execute_successors(ctx, node)
                return result

            except Exception as exc:
                last_error = exc
                logger.warning("Node %s attempt %d failed: %s", node.name, attempt + 1, exc)

                if attempt < node.retry_config.max_retries:
                    delay = self._calculate_retry_delay(node.retry_config, attempt)
                    time.sleep(delay)

                    if (
                        node.retry_config.strategy == RetryStrategy.FALLBACK_MODEL
                        and node.retry_config.fallback_model
                        and node.ai_config
                    ):
                        logger.info("Switching to fallback model: %s", node.retry_config.fallback_model)
                        node.ai_config.model = node.retry_config.fallback_model

        # All retries exhausted
        result.status = "failed"
        result.error = str(last_error)
        result.completed_at = datetime.now(timezone.utc).isoformat()
        if result.started_at:
            start = datetime.fromisoformat(result.started_at)
            end = datetime.fromisoformat(result.completed_at)
            result.duration_ms = (end - start).total_seconds() * 1000

        ctx.execution.add_node_result(result)

        if self._monitor:
            self._monitor.on_node_failed(ctx.execution.id, result)

        # Fallback node
        if node.retry_config.strategy == RetryStrategy.FALLBACK_NODE and node.retry_config.fallback_node_id:
            fallback = ctx.workflow.get_node(node.retry_config.fallback_node_id)
            if fallback:
                logger.info("Executing fallback node: %s", fallback.name)
                fb_result = self._execute_node(ctx, fallback)
                if fb_result.status == "success":
                    ctx.shared_data[f"node_{node.id}_output"] = fb_result.output
                    self._execute_successors(ctx, node)

        return result

    def _execute_parallel(self, ctx: ExecutionContext, nodes: list[WorkflowNode]) -> list[NodeResult]:
        """Execute multiple nodes in parallel using thread pool."""
        futures = {}
        for node in nodes:
            future = self._executor.submit(self._execute_node, ctx, node)
            futures[future] = node

        results = []
        for future in as_completed(futures):
            node = futures[future]
            try:
                result = future.result(timeout=node.timeout_seconds)
                results.append(result)
            except Exception as exc:
                logger.error("Parallel node %s failed: %s", node.name, exc)
                result = NodeResult(
                    node_id=node.id, node_name=node.name, node_type=node.node_type,
                    status="failed", error=str(exc),
                )
                ctx.execution.add_node_result(result)
                results.append(result)

        return results

    def _execute_successors(self, ctx: ExecutionContext, node: WorkflowNode) -> None:
        """Evaluate outgoing edges and execute successor nodes."""
        outgoing = ctx.workflow.get_outgoing_edges(node.id)
        if not outgoing:
            return

        current_result = ctx.execution.node_results.get(node.id)
        activated: list[WorkflowEdge] = []

        for edge in outgoing:
            if self._evaluate_edge_condition(ctx, edge, current_result):
                activated.append(edge)

        if not activated:
            return

        target_nodes: list[WorkflowNode] = []
        for edge in activated:
            target = ctx.workflow.get_node(edge.target_node_id)
            if target and target.id not in ctx.execution.node_results:
                if edge.data_mapping:
                    self._apply_data_mapping(ctx, edge)

                if target.node_type == NodeType.PARALLEL_JOIN:
                    incoming = ctx.workflow.get_incoming_edges(target.id)
                    satisfied = all(
                        e.source_node_id in ctx.execution.node_results for e in incoming
                    )
                    if not satisfied:
                        continue

                target_nodes.append(target)

        if len(target_nodes) == 0:
            return
        elif len(target_nodes) == 1:
            self._execute_node(ctx, target_nodes[0])
        else:
            if node.node_type == NodeType.PARALLEL_FORK:
                self._execute_parallel(ctx, target_nodes)
            else:
                for target in target_nodes:
                    self._execute_node(ctx, target)

    def _dispatch_node(self, ctx: ExecutionContext, node: WorkflowNode, attempt: int) -> Any:
        """Dispatch node execution to the appropriate handler."""
        handler = self._node_handlers.get(node.node_type)
        if not handler:
            raise WorkflowEngineError(f"No handler for node type: {node.node_type}")

        input_data = self._gather_node_input(ctx, node)

        # Dynamic routing for AI nodes
        if node.node_type == NodeType.AI_MODEL and self._router and node.ai_config:
            routing = self._router.route(
                task_description=str(input_data.get("prompt", "")),
                node_config=node,
                execution_history=ctx.execution.node_results,
            )
            if routing:
                if routing.get("model"):
                    node.ai_config.model = routing["model"]
                if routing.get("provider"):
                    node.ai_config.provider = routing["provider"]
                if routing.get("temperature") is not None:
                    node.ai_config.temperature = routing["temperature"]

        # Semantic cache lookup for AI nodes
        if node.node_type == NodeType.AI_MODEL and self._memory:
            cache_key = self._memory.compute_cache_key(input_data, node)
            cached = self._memory.get_cached_response(cache_key)
            if cached is not None:
                logger.info("Cache hit for node %s", node.name)
                return cached

        result = handler(ctx, node, input_data)

        # Cache the result
        if node.node_type == NodeType.AI_MODEL and self._memory:
            cache_key = self._memory.compute_cache_key(input_data, node)
            self._memory.cache_response(cache_key, result)

        return result

    def _gather_node_input(self, ctx: ExecutionContext, node: WorkflowNode) -> dict[str, Any]:
        """Gather input data for a node from shared context and incoming edges."""
        input_data = dict(ctx.shared_data)
        input_data["_node_config"] = node.config
        input_data["_node_id"] = node.id
        input_data["_node_name"] = node.name

        incoming = ctx.workflow.get_incoming_edges(node.id)
        for edge in incoming:
            source_output = ctx.shared_data.get(f"node_{edge.source_node_id}_output")
            if source_output is not None:
                input_data[f"from_{edge.source_node_id}"] = source_output

        if self._memory:
            memory_ctx = self._memory.get_relevant_context(
                query=str(input_data.get("prompt", node.description)),
                limit=5,
            )
            if memory_ctx:
                input_data["_memory_context"] = memory_ctx

        return input_data

    def _evaluate_edge_condition(
        self, ctx: ExecutionContext, edge: WorkflowEdge, source_result: NodeResult | None,
    ) -> bool:
        """Evaluate whether an edge should be activated."""
        if edge.condition_type == EdgeConditionType.ALWAYS:
            return True
        if edge.condition_type == EdgeConditionType.ON_SUCCESS:
            return source_result is not None and source_result.status == "success"
        if edge.condition_type == EdgeConditionType.ON_FAILURE:
            return source_result is not None and source_result.status == "failed"
        if edge.condition_type == EdgeConditionType.ON_CONDITION:
            if not edge.condition_expression:
                return True
            try:
                scope = {
                    "result": source_result.output if source_result else None,
                    "status": source_result.status if source_result else "unknown",
                    "context": ctx.shared_data,
                    "tokens": source_result.tokens_used if source_result else 0,
                    "cost": source_result.estimated_cost_usd if source_result else 0,
                    "duration": source_result.duration_ms if source_result else 0,
                }
                return bool(eval(edge.condition_expression, {"__builtins__": {}}, scope))
            except Exception as exc:
                logger.warning("Edge condition evaluation failed: %s", exc)
                return False
        if edge.condition_type == EdgeConditionType.ON_APPROVAL:
            return source_result is not None and source_result.metadata.get("approved", False)
        if edge.condition_type == EdgeConditionType.ON_REJECTION:
            return source_result is not None and not source_result.metadata.get("approved", True)
        return False

    def _apply_data_mapping(self, ctx: ExecutionContext, edge: WorkflowEdge) -> None:
        """Apply data mapping from edge configuration to shared context."""
        source_output = ctx.shared_data.get(f"node_{edge.source_node_id}_output")
        if source_output is None or not isinstance(source_output, dict):
            return
        for target_key, source_path in edge.data_mapping.items():
            try:
                value = source_output
                for part in source_path.split("."):
                    if isinstance(value, dict):
                        value = value.get(part)
                    elif isinstance(value, list) and part.isdigit():
                        value = value[int(part)]
                    else:
                        value = None
                        break
                if value is not None:
                    ctx.shared_data[target_key] = value
            except (KeyError, IndexError, TypeError):
                pass

    def _handle_human_review(
        self, ctx: ExecutionContext, node: WorkflowNode, result: NodeResult,
    ) -> NodeResult:
        """Pause execution for human review."""
        result.status = "waiting"
        ctx.execution.status = WorkflowStatus.WAITING_APPROVAL

        self._paused_executions[ctx.execution.id] = {
            "execution": ctx.execution,
            "context": ctx,
            "pending_node": node,
            "workflow": ctx.workflow,
            "paused_at": datetime.now(timezone.utc).isoformat(),
        }

        if self._checkpoints:
            self._checkpoints.create_checkpoint(
                execution_id=ctx.execution.id,
                node_id=node.id,
                node_name=node.name,
                review_data=result.output,
                config=node.config,
            )

        if self._monitor:
            self._monitor.on_checkpoint_created(ctx.execution.id, node.id)

        return result

    def _collect_terminal_outputs(self, ctx: ExecutionContext) -> dict[str, Any]:
        """Collect outputs from terminal nodes."""
        outputs = {}
        for node in ctx.workflow.nodes:
            outgoing = ctx.workflow.get_outgoing_edges(node.id)
            if not outgoing:
                result = ctx.execution.node_results.get(node.id)
                if result and result.status == "success":
                    outputs[node.name] = result.output
        return outputs

    def _calculate_retry_delay(self, retry_config, attempt: int) -> float:
        if retry_config.strategy == RetryStrategy.FIXED_DELAY:
            return retry_config.base_delay_seconds
        if retry_config.strategy in (
            RetryStrategy.EXPONENTIAL_BACKOFF,
            RetryStrategy.FALLBACK_MODEL,
            RetryStrategy.FALLBACK_NODE,
        ):
            delay = retry_config.base_delay_seconds * (2 ** attempt)
            return min(delay, retry_config.max_delay_seconds)
        return 0.0

    @staticmethod
    def _estimate_cost(provider: str, model: str, tokens: int) -> float:
        """Rough cost estimation per provider/model."""
        rates = {
            "openai": {"gpt-5.4": 0.00003, "gpt-5.2": 0.000025, "gpt-4o": 0.000015},
            "anthropic": {"claude-sonnet-4-20250514": 0.000015, "claude-opus-4-20250514": 0.000075},
        }
        provider_rates = rates.get(provider, {})
        rate = provider_rates.get(model, 0.00002)
        return round(tokens * rate, 6)

    # ------------------------------------------------------------------
    # Default node handlers
    # ------------------------------------------------------------------

    def _register_default_handlers(self) -> dict[NodeType, Callable]:
        return {
            NodeType.AI_MODEL: self._handle_ai_model,
            NodeType.API_CALL: self._handle_api_call,
            NodeType.TOOL: self._handle_tool,
            NodeType.TRANSFORM: self._handle_transform,
            NodeType.CONDITION: self._handle_condition,
            NodeType.PARALLEL_FORK: self._handle_parallel_fork,
            NodeType.PARALLEL_JOIN: self._handle_parallel_join,
            NodeType.HUMAN_REVIEW: self._handle_human_review_node,
            NodeType.LOOP: self._handle_loop,
            NodeType.SUBWORKFLOW: self._handle_subworkflow,
            NodeType.PLUGIN: self._handle_plugin,
            NodeType.CACHE_LOOKUP: self._handle_cache_lookup,
            NodeType.MEMORY_READ: self._handle_memory_read,
            NodeType.MEMORY_WRITE: self._handle_memory_write,
            NodeType.AGGREGATOR: self._handle_aggregator,
            NodeType.VALIDATOR: self._handle_validator,
        }

    def _handle_ai_model(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute an AI model inference node."""
        from ai.service import create_chat_completion

        ai_config = node.ai_config or AIModelConfig()
        system_prompt = ai_config.system_prompt
        user_prompt = ai_config.user_prompt_template

        for key, value in input_data.items():
            if key.startswith("_"):
                continue
            replacement = ""
            if isinstance(value, str):
                replacement = value
            elif isinstance(value, (dict, list)):
                replacement = json.dumps(value, default=str)[:8000]
            else:
                replacement = str(value)
            system_prompt = system_prompt.replace(f"{{{{{key}}}}}", replacement)
            user_prompt = user_prompt.replace(f"{{{{{key}}}}}", replacement)

        response_text = create_chat_completion(
            system_prompt=system_prompt or "You are a helpful AI assistant.",
            user_prompt=user_prompt or str(input_data.get("prompt", "")),
            max_tokens=ai_config.max_tokens,
            temperature=ai_config.temperature,
            selected_model=ai_config.model,
            provider=ai_config.provider,
            timeout_seconds=ai_config.timeout_seconds,
        )

        node_result = ctx.execution.node_results.get(node.id)
        if node_result:
            estimated_tokens = (len(system_prompt) + len(user_prompt) + len(response_text)) // 4
            node_result.tokens_used = estimated_tokens
            node_result.model_used = ai_config.model
            node_result.estimated_cost_usd = self._estimate_cost(
                ai_config.provider, ai_config.model, estimated_tokens
            )

        if ai_config.response_format == "json":
            try:
                return json.loads(response_text)
            except json.JSONDecodeError:
                start = response_text.find("{")
                end = response_text.rfind("}") + 1
                if start >= 0 and end > start:
                    try:
                        return json.loads(response_text[start:end])
                    except json.JSONDecodeError:
                        pass
                return {"raw_response": response_text}

        return response_text

    def _handle_api_call(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute an external API call node."""
        import httpx

        config = node.config
        method = str(config.get("method", "GET")).upper()
        url = str(config.get("url", ""))
        headers = config.get("headers", {})
        body = config.get("body")
        params = config.get("params", {})

        for key, value in input_data.items():
            if isinstance(value, str):
                url = url.replace(f"{{{{{key}}}}}", value)
                if isinstance(body, str):
                    body = body.replace(f"{{{{{key}}}}}", value)

        response = httpx.request(
            method=method, url=url, headers=headers,
            json=body if isinstance(body, dict) else None,
            content=body if isinstance(body, str) else None,
            params=params, timeout=node.timeout_seconds,
        )
        response.raise_for_status()

        try:
            return response.json()
        except Exception:
            return {"status_code": response.status_code, "body": response.text[:5000]}

    def _handle_tool(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute an internal tool."""
        tool_name = node.config.get("tool_name", "")
        tool_args = dict(node.config.get("tool_args", {}))

        # Substitute template variables in tool args
        for arg_key, arg_val in list(tool_args.items()):
            if isinstance(arg_val, str):
                for data_key, data_val in input_data.items():
                    if data_key.startswith("_"):
                        continue
                    placeholder = "{{" + data_key + "}}"
                    if placeholder in arg_val and isinstance(data_val, str):
                        tool_args[arg_key] = arg_val.replace(placeholder, data_val)

        if self._plugins:
            return self._plugins.execute_tool(tool_name, tool_args)

        return {"tool": tool_name, "args": tool_args, "status": "no_plugin_registry"}

    def _handle_transform(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute a data transformation node."""
        transform_type = node.config.get("transform_type", "passthrough")
        source_key = node.config.get("source_key", "")
        source_data = input_data.get(source_key, input_data)

        if transform_type == "passthrough":
            return source_data
        elif transform_type == "extract_field":
            field_path = node.config.get("field_path", "")
            value = source_data
            for part in field_path.split("."):
                if isinstance(value, dict):
                    value = value.get(part)
                elif isinstance(value, list) and part.isdigit():
                    value = value[int(part)]
                else:
                    return None
            return value
        elif transform_type == "merge":
            merge_keys = node.config.get("merge_keys", [])
            merged = {}
            for mk in merge_keys:
                val = input_data.get(mk)
                if isinstance(val, dict):
                    merged.update(val)
            return merged
        elif transform_type == "filter":
            filter_expr = node.config.get("filter_expression", "True")
            if isinstance(source_data, list):
                filtered = []
                for item in source_data:
                    try:
                        if eval(filter_expr, {"__builtins__": {}}, {"item": item}):
                            filtered.append(item)
                    except Exception:
                        pass
                return filtered
            return source_data
        elif transform_type == "template":
            template = node.config.get("template", "")
            for key, value in input_data.items():
                if isinstance(value, str):
                    template = template.replace("{{" + key + "}}", value)
            return template
        else:
            return source_data

    def _handle_condition(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Evaluate a condition and return the boolean result."""
        expression = node.condition_expression or node.config.get("expression", "True")
        try:
            result = eval(expression, {"__builtins__": {}}, {
                "input": input_data,
                "context": ctx.shared_data,
            })
            return {"condition_result": bool(result), "expression": expression}
        except Exception as exc:
            logger.warning("Condition evaluation failed: %s", exc)
            return {"condition_result": False, "expression": expression, "error": str(exc)}

    def _handle_parallel_fork(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Fork node – simply passes data through; actual parallelism is in _execute_successors."""
        return {"fork": True, "node_id": node.id}

    def _handle_parallel_join(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Join node – aggregates outputs from all incoming parallel branches."""
        incoming = ctx.workflow.get_incoming_edges(node.id)
        aggregated = {}
        for edge in incoming:
            key = f"node_{edge.source_node_id}_output"
            if key in ctx.shared_data:
                aggregated[edge.source_node_id] = ctx.shared_data[key]
        return aggregated

    def _handle_human_review_node(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Prepare data for human review. Actual pause happens in _execute_node."""
        review_prompt = node.config.get("review_prompt", "Please review the following data.")
        review_fields = node.config.get("review_fields", [])

        review_data = {"prompt": review_prompt}
        if review_fields:
            for field_key in review_fields:
                if field_key in input_data:
                    review_data[field_key] = input_data[field_key]
        else:
            # Include all non-internal data
            for key, value in input_data.items():
                if not key.startswith("_"):
                    review_data[key] = value

        return review_data

    def _handle_loop(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute a loop construct with configurable iterations."""
        loop_body_node_id = node.config.get("loop_body_node_id")
        items_key = node.config.get("items_key", "")
        items = input_data.get(items_key, [])

        if not isinstance(items, list):
            items = [items] if items else []

        max_iter = min(len(items), node.loop_max_iterations)
        results = []

        for i in range(max_iter):
            ctx.shared_data["_loop_index"] = i
            ctx.shared_data["_loop_item"] = items[i] if i < len(items) else None

            if loop_body_node_id:
                body_node = ctx.workflow.get_node(loop_body_node_id)
                if body_node:
                    body_result = self._execute_node(ctx, body_node)
                    results.append(body_result.output)

            # Check loop condition
            if node.loop_condition:
                try:
                    should_continue = eval(
                        node.loop_condition,
                        {"__builtins__": {}},
                        {"index": i, "item": items[i] if i < len(items) else None, "results": results},
                    )
                    if not should_continue:
                        break
                except Exception:
                    break

        return {"iterations": len(results), "results": results}

    def _handle_subworkflow(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute a nested subworkflow."""
        subworkflow_def = node.config.get("subworkflow")
        if not subworkflow_def:
            raise WorkflowEngineError(f"Subworkflow node {node.name} has no subworkflow definition")

        subworkflow = Workflow.from_dict(subworkflow_def)
        sub_execution = self.execute(
            workflow=subworkflow,
            input_data=input_data,
            triggered_by=f"subworkflow:{ctx.execution.id}",
        )

        if sub_execution.status == WorkflowStatus.FAILED:
            raise WorkflowEngineError(f"Subworkflow failed: {sub_execution.error}")

        return sub_execution.output_data

    def _handle_plugin(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Execute a plugin action."""
        if not self._plugins:
            raise WorkflowEngineError("Plugin registry not configured")

        plugin_id = node.plugin_id or node.config.get("plugin_id", "")
        action = node.plugin_action or node.config.get("plugin_action", "")

        return self._plugins.execute_action(
            plugin_id=plugin_id,
            action=action,
            params=input_data,
            config=node.config,
        )

    def _handle_cache_lookup(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Look up a value in the semantic cache."""
        if not self._memory:
            return {"cache_hit": False, "reason": "No memory manager configured"}

        query = str(input_data.get("query", input_data.get("prompt", "")))
        cached = self._memory.semantic_search(query, limit=1)
        if cached:
            return {"cache_hit": True, "cached_result": cached[0]}
        return {"cache_hit": False}

    def _handle_memory_read(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Read from the memory store."""
        if not self._memory:
            return {"error": "No memory manager configured"}

        memory_key = node.config.get("memory_key", "")
        memory_type = node.config.get("memory_type", "short_term")

        if memory_type == "short_term":
            return self._memory.get_short_term(memory_key)
        elif memory_type == "long_term":
            return self._memory.get_long_term(memory_key)
        elif memory_type == "semantic":
            query = str(input_data.get("query", memory_key))
            return self._memory.semantic_search(query, limit=node.config.get("limit", 5))
        return None

    def _handle_memory_write(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Write to the memory store."""
        if not self._memory:
            return {"error": "No memory manager configured"}

        memory_key = node.config.get("memory_key", "")
        memory_type = node.config.get("memory_type", "short_term")
        data_key = node.config.get("data_key", "")
        data = input_data.get(data_key, input_data)

        if memory_type == "short_term":
            self._memory.set_short_term(memory_key, data)
        elif memory_type == "long_term":
            self._memory.set_long_term(memory_key, data)
        elif memory_type == "knowledge_graph":
            self._memory.add_to_knowledge_graph(memory_key, data)

        return {"written": True, "memory_type": memory_type, "key": memory_key}

    def _handle_aggregator(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Aggregate multiple inputs into a single output."""
        strategy = node.config.get("strategy", "merge")
        source_keys = node.config.get("source_keys", [])

        sources = {}
        for key in source_keys:
            if key in input_data:
                sources[key] = input_data[key]

        if strategy == "merge":
            merged = {}
            for val in sources.values():
                if isinstance(val, dict):
                    merged.update(val)
            return merged
        elif strategy == "list":
            return list(sources.values())
        elif strategy == "first_success":
            for val in sources.values():
                if val is not None:
                    return val
            return None
        elif strategy == "best_score":
            score_field = node.config.get("score_field", "confidence")
            best = None
            best_score = -1
            for val in sources.values():
                if isinstance(val, dict):
                    score = float(val.get(score_field, 0))
                    if score > best_score:
                        best_score = score
                        best = val
            return best
        return sources

    def _handle_validator(self, ctx: ExecutionContext, node: WorkflowNode, input_data: dict) -> Any:
        """Validate output against rules or schema."""
        validation_rules = node.config.get("rules", [])
        data_key = node.config.get("data_key", "")
        data = input_data.get(data_key, input_data)

        violations = []
        for rule in validation_rules:
            rule_type = rule.get("type", "")
            if rule_type == "required_field":
                field = rule.get("field", "")
                if isinstance(data, dict) and field not in data:
                    violations.append(f"Missing required field: {field}")
            elif rule_type == "min_length":
                field = rule.get("field", "")
                min_len = int(rule.get("value", 0))
                if isinstance(data, dict):
                    val = data.get(field, "")
                    if isinstance(val, (str, list)) and len(val) < min_len:
                        violations.append(f"Field {field} too short: {len(val)} < {min_len}")
            elif rule_type == "max_length":
                field = rule.get("field", "")
                max_len = int(rule.get("value", 0))
                if isinstance(data, dict):
                    val = data.get(field, "")
                    if isinstance(val, (str, list)) and len(val) > max_len:
                        violations.append(f"Field {field} too long: {len(val)} > {max_len}")
            elif rule_type == "expression":
                expr = rule.get("expression", "True")
                try:
                    if not eval(expr, {"__builtins__": {}}, {"data": data}):
                        violations.append(f"Validation expression failed: {expr}")
                except Exception as exc:
                    violations.append(f"Validation error: {exc}")

        return {
            "valid": len(violations) == 0,
            "violations": violations,
            "violation_count": len(violations),
        }