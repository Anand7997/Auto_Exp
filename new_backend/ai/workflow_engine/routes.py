"""
Workflow Engine REST API Routes
================================

Flask blueprint providing HTTP endpoints for the advanced AI workflow engine.
Integrates with the existing QA-talyst backend authentication and authorization.

Endpoints:
- POST   /api/workflows/execute          – Execute a workflow
- POST   /api/workflows/execute-template – Execute from a template
- POST   /api/workflows/resume           – Resume a paused workflow
- POST   /api/workflows/cancel           – Cancel a running workflow
- GET    /api/workflows/executions       – List executions
- GET    /api/workflows/execution/<id>   – Get execution details
- GET    /api/workflows/templates        – List available templates
- POST   /api/workflows/validate         – Validate a workflow definition
- GET    /api/workflows/dashboard        – Get monitoring dashboard data
- GET    /api/workflows/analytics        – Get analytics and trends
- GET    /api/workflows/checkpoints      – Get pending checkpoints
- POST   /api/workflows/checkpoints/<id>/decide – Approve/reject checkpoint
- GET    /api/workflows/plugins          – List registered plugins
- GET    /api/workflows/security/report  – Get security violation report
- GET    /api/workflows/memory/stats     – Get memory usage stats
- GET    /api/workflows/optimization     – Get optimization suggestions
"""

from __future__ import annotations

import logging
import traceback

from flask import Blueprint, jsonify, request

logger = logging.getLogger(__name__)


def create_workflow_engine_blueprint(**deps) -> Blueprint:
    """Create the Flask blueprint for workflow engine routes."""
    bp = Blueprint("workflow_engine", __name__)

    # Lazy imports to avoid circular dependencies
    def _get_engine():
        from ai.workflow_engine.factory import get_engine
        return get_engine()

    def _get_monitor():
        from ai.workflow_engine.factory import get_monitor
        return get_monitor()

    def _get_learning():
        from ai.workflow_engine.factory import get_learning_engine
        return get_learning_engine()

    def _get_memory():
        from ai.workflow_engine.factory import get_memory_manager
        return get_memory_manager()

    def _get_checkpoints():
        from ai.workflow_engine.factory import get_checkpoint_manager
        return get_checkpoint_manager()

    def _get_security():
        from ai.workflow_engine.factory import get_security_manager
        return get_security_manager()

    def _get_plugins():
        from ai.workflow_engine.factory import get_plugin_registry
        return get_plugin_registry()

    def _get_router():
        from ai.workflow_engine.factory import get_router
        return get_router()

    # ------------------------------------------------------------------
    # Workflow execution endpoints
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/execute", methods=["POST"])
    def execute_workflow():
        """Execute a workflow from a full definition."""
        try:
            from ai.workflow_engine.core.models import Workflow

            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            workflow_def = data.get("workflow")
            if not workflow_def:
                return jsonify({"error": "Missing 'workflow' in request body"}), 400

            workflow = Workflow.from_dict(workflow_def)
            input_data = data.get("input_data", {})
            triggered_by = data.get("triggered_by", "api")

            engine = _get_engine()
            execution = engine.execute(
                workflow=workflow,
                input_data=input_data,
                triggered_by=triggered_by,
            )

            return jsonify({
                "success": execution.status.value in ("completed", "waiting_approval"),
                "execution": execution.to_dict(),
            }), 200

        except Exception as exc:
            logger.exception("Workflow execution failed")
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/execute-template", methods=["POST"])
    def execute_template():
        """Execute a workflow from a pre-built template."""
        try:
            from ai.workflow_engine.templates.qa_workflows import create_from_template

            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            template_id = data.get("template_id")
            if not template_id:
                return jsonify({"error": "Missing 'template_id'"}), 400

            template_params = data.get("template_params", {})
            input_data = data.get("input_data", {})
            triggered_by = data.get("triggered_by", "api")

            workflow = create_from_template(template_id, **template_params)

            engine = _get_engine()
            execution = engine.execute(
                workflow=workflow,
                input_data=input_data,
                triggered_by=triggered_by,
            )

            return jsonify({
                "success": execution.status.value in ("completed", "waiting_approval"),
                "execution": execution.to_dict(),
            }), 200

        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            logger.exception("Template execution failed")
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/resume", methods=["POST"])
    def resume_workflow():
        """Resume a paused workflow with approval data."""
        try:
            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            execution_id = data.get("execution_id")
            if not execution_id:
                return jsonify({"error": "Missing 'execution_id'"}), 400

            approval_data = data.get("approval_data", {})

            engine = _get_engine()
            execution = engine.resume(execution_id, approval_data)

            return jsonify({
                "success": execution.status.value == "completed",
                "execution": execution.to_dict(),
            }), 200

        except Exception as exc:
            logger.exception("Workflow resume failed")
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/cancel", methods=["POST"])
    def cancel_workflow():
        """Cancel a running or paused workflow."""
        try:
            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            execution_id = data.get("execution_id")
            if not execution_id:
                return jsonify({"error": "Missing 'execution_id'"}), 400

            engine = _get_engine()
            cancelled = engine.cancel(execution_id)

            return jsonify({"success": cancelled}), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Query endpoints
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/executions", methods=["GET"])
    def list_executions():
        """List active and recent executions."""
        try:
            engine = _get_engine()
            active = engine.list_active_executions()

            monitor = _get_monitor()
            recent = monitor.get_recent_executions(limit=50)

            return jsonify({
                "active": active,
                "recent": recent,
            }), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/execution/<execution_id>", methods=["GET"])
    def get_execution(execution_id: str):
        """Get detailed execution trace."""
        try:
            monitor = _get_monitor()
            trace = monitor.get_execution_trace(execution_id)

            if not trace:
                engine = _get_engine()
                execution = engine.get_execution(execution_id)
                if execution:
                    trace = execution.to_dict()

            if not trace:
                return jsonify({"error": "Execution not found"}), 404

            return jsonify({"execution": trace}), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/templates", methods=["GET"])
    def list_templates():
        """List available workflow templates."""
        try:
            from ai.workflow_engine.templates.qa_workflows import list_templates as _list

            return jsonify({"templates": _list()}), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/validate", methods=["POST"])
    def validate_workflow():
        """Validate a workflow definition without executing it."""
        try:
            from ai.workflow_engine.core.models import Workflow

            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            workflow = Workflow.from_dict(data.get("workflow", data))
            errors = workflow.validate()

            return jsonify({
                "valid": len(errors) == 0,
                "errors": errors,
                "node_count": len(workflow.nodes),
                "edge_count": len(workflow.edges),
            }), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Monitoring and analytics
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/dashboard", methods=["GET"])
    def get_dashboard():
        """Get comprehensive monitoring dashboard data."""
        try:
            monitor = _get_monitor()
            return jsonify(monitor.get_dashboard_data()), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/analytics", methods=["GET"])
    def get_analytics():
        """Get analytics, trends, and optimization suggestions."""
        try:
            learning = _get_learning()
            monitor = _get_monitor()

            return jsonify({
                "trends": learning.get_trends(),
                "bottlenecks": learning.get_bottlenecks(),
                "optimization_suggestions": learning.get_optimization_suggestions(),
                "performance_metrics": monitor._get_performance_metrics(),
            }), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Checkpoints
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/checkpoints", methods=["GET"])
    def list_checkpoints():
        """List pending human review checkpoints."""
        try:
            execution_id = request.args.get("execution_id")
            checkpoints = _get_checkpoints()
            pending = checkpoints.get_pending_checkpoints(execution_id=execution_id)

            return jsonify({"checkpoints": pending}), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @bp.route("/api/workflows/checkpoints/<checkpoint_id>/decide", methods=["POST"])
    def decide_checkpoint(checkpoint_id: str):
        """Approve or reject a checkpoint."""
        try:
            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            checkpoints = _get_checkpoints()
            cp = checkpoints.get_checkpoint(checkpoint_id)
            if not cp:
                return jsonify({"error": "Checkpoint not found"}), 404

            # Record the decision
            result = checkpoints.record_decision(
                execution_id=cp["execution_id"],
                node_id=cp["node_id"],
                approved=bool(data.get("approved", False)),
                feedback=data.get("feedback", ""),
                reviewer=data.get("reviewer", "unknown"),
            )

            # Resume the workflow if approved
            if result and data.get("auto_resume", True):
                engine = _get_engine()
                try:
                    execution = engine.resume(
                        cp["execution_id"],
                        approval_data={
                            "approved": data.get("approved", False),
                            "feedback": data.get("feedback", ""),
                            "reviewer": data.get("reviewer", "unknown"),
                        },
                    )
                    return jsonify({
                        "success": True,
                        "checkpoint": result.to_dict() if result else None,
                        "execution": execution.to_dict(),
                    }), 200
                except Exception:
                    pass

            return jsonify({
                "success": True,
                "checkpoint": result.to_dict() if result else None,
            }), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Plugins
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/plugins", methods=["GET"])
    def list_plugins():
        """List registered plugins and tools."""
        try:
            plugins = _get_plugins()
            return jsonify({
                "plugins": plugins.list_plugins(),
                "tools": plugins.list_tools(),
                "health": plugins.health_check_all(),
            }), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Security
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/security/report", methods=["GET"])
    def security_report():
        """Get security violation report."""
        try:
            security = _get_security()
            return jsonify(security.get_violation_report()), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Memory
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/memory/stats", methods=["GET"])
    def memory_stats():
        """Get memory usage statistics."""
        try:
            memory = _get_memory()
            return jsonify(memory.get_stats()), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Optimization
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/optimization", methods=["GET"])
    def optimization_suggestions():
        """Get optimization suggestions from the learning engine."""
        try:
            learning = _get_learning()
            workflow_id = request.args.get("workflow_id")

            return jsonify({
                "suggestions": learning.get_optimization_suggestions(workflow_id),
                "trends": learning.get_trends(),
                "bottlenecks": learning.get_bottlenecks(),
            }), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------

    @bp.route("/api/workflows/route", methods=["POST"])
    def route_task():
        """Get routing recommendation for a task without executing it."""
        try:
            data = request.get_json()
            if not data:
                return jsonify({"error": "No data provided"}), 400

            task_description = data.get("task_description", "")
            constraints = data.get("constraints", {})

            router = _get_router()
            decision = router.route(
                task_description=task_description,
                constraints=constraints,
            )

            return jsonify({"routing": decision}), 200

        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    return bp
