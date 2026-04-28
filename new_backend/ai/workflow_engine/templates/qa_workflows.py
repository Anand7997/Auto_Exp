"""
Pre-built Workflow Templates for Common QA Use Cases
=====================================================

Ready-to-use workflow definitions that can be instantiated and customized.
Each template returns a Workflow object that can be executed immediately.

Templates:
1. BRD-to-Test-Cases: Analyze BRD → Generate test cases → Human review → Persist
2. AI Test Step Generation: Prompt → AI generation → Enrichment → Validation → Save
3. Locator Healing: Detect broken → AI heal → Validate → Apply with approval
4. Failure Triage: Collect errors → AI classify → Suggest fix → Route to team
5. Regression Impact Analysis: Detect changes → Analyze impact → Prioritize tests
6. Multi-Model Consensus: Run same task on multiple models → Compare → Select best
"""

from __future__ import annotations

from typing import Any

from ai.workflow_engine.core.models import (
    AIModelConfig,
    EdgeConditionType,
    NodeType,
    Priority,
    RetryConfig,
    RetryStrategy,
    SecurityConfig,
    Workflow,
    WorkflowEdge,
    WorkflowNode,
)


def create_brd_to_testcases_workflow(
    *,
    project_name: str = "",
    module_name: str = "",
    selected_model: str = "gpt-5.4",
    require_human_review: bool = True,
) -> Workflow:
    """
    Template 1: BRD Analysis → Test Case Generation Pipeline

    Flow: Parse BRD → Analyze Requirements → Generate Test Cases →
          [Human Review] → Enrich Steps → Validate → Persist
    """
    nodes = []
    edges = []

    # Node 1: Parse and analyze BRD content
    parse_node = WorkflowNode(
        id="parse_brd",
        name="Parse BRD Content",
        description="Extract and structure content from BRD documents",
        node_type=NodeType.AI_MODEL,
        ai_config=AIModelConfig(
            model=selected_model,
            temperature=0.2,
            max_tokens=3000,
            system_prompt=(
                "You are a senior requirements analyst. Extract structured requirements "
                "from the BRD content. Identify functional requirements, acceptance criteria, "
                "user stories, and business rules. Return valid JSON."
            ),
            user_prompt_template=(
                "Analyze this BRD content and extract structured requirements.\n\n"
                "Project: {{project_name}}\n"
                "BRD Content:\n{{brd_content}}\n\n"
                "Return JSON with: requirements (array of {id, title, description, priority, "
                "acceptance_criteria, dependencies})"
            ),
        ),
        retry_config=RetryConfig(strategy=RetryStrategy.FALLBACK_MODEL, max_retries=2, fallback_model="claude-sonnet-4-20250514"),
        priority=Priority.HIGH,
        tags=["brd", "parsing"],
    )
    nodes.append(parse_node)

    # Node 2: Generate test cases from requirements
    generate_node = WorkflowNode(
        id="generate_testcases",
        name="Generate Test Cases",
        description="Generate comprehensive test cases from parsed requirements",
        node_type=NodeType.AI_MODEL,
        ai_config=AIModelConfig(
            model=selected_model,
            temperature=0.3,
            max_tokens=4000,
            system_prompt=(
                "You are an expert QA engineer. Generate comprehensive, automation-ready "
                "test cases from structured requirements. Cover positive, negative, boundary, "
                "and edge case scenarios. Return valid JSON."
            ),
            user_prompt_template=(
                "Generate test cases from these requirements:\n\n"
                "Project: {{project_name}}\nModule: {{module_name}}\n\n"
                "Requirements:\n{{from_parse_brd}}\n\n"
                "Return JSON: {testcases: [{name, description, priority, suite_type, "
                "test_steps: [{step_no, description, page, element_name, action_type, "
                "values, expected_result}]}]}"
            ),
        ),
        retry_config=RetryConfig(strategy=RetryStrategy.EXPONENTIAL_BACKOFF, max_retries=2),
        tags=["generation", "testcases"],
    )
    nodes.append(generate_node)
    edges.append(WorkflowEdge(
        source_node_id="parse_brd",
        target_node_id="generate_testcases",
        condition_type=EdgeConditionType.ON_SUCCESS,
    ))

    # Node 3: Human review (optional)
    if require_human_review:
        review_node = WorkflowNode(
            id="human_review",
            name="Human Review",
            description="Review generated test cases before persistence",
            node_type=NodeType.HUMAN_REVIEW,
            config={
                "review_prompt": "Please review the generated test cases for accuracy and completeness.",
                "review_fields": ["from_generate_testcases"],
                "timeout_seconds": 86400,
                "required_approvers": 1,
            },
            tags=["review", "approval"],
        )
        nodes.append(review_node)
        edges.append(WorkflowEdge(
            source_node_id="generate_testcases",
            target_node_id="human_review",
            condition_type=EdgeConditionType.ON_SUCCESS,
        ))
        next_source = "human_review"
    else:
        next_source = "generate_testcases"

    # Node 4: Validate generated test cases
    validate_node = WorkflowNode(
        id="validate_output",
        name="Validate Test Cases",
        description="Validate the structure and quality of generated test cases",
        node_type=NodeType.VALIDATOR,
        config={
            "data_key": f"from_{next_source}",
            "rules": [
                {"type": "required_field", "field": "testcases"},
                {"type": "min_length", "field": "testcases", "value": 1},
            ],
        },
        tags=["validation"],
    )
    nodes.append(validate_node)
    edges.append(WorkflowEdge(
        source_node_id=next_source,
        target_node_id="validate_output",
        condition_type=EdgeConditionType.ON_SUCCESS if not require_human_review else EdgeConditionType.ON_APPROVAL,
    ))

    return Workflow(
        name=f"BRD to Test Cases – {project_name or 'Default'}",
        description="Automated pipeline: BRD analysis → test case generation → validation",
        nodes=nodes,
        edges=edges,
        entry_node_id="parse_brd",
        tags=["brd", "testcase-generation", "qa"],
        global_config={"project_name": project_name, "module_name": module_name},
        max_execution_time_seconds=300,
        max_total_cost_usd=5.0,
    )


def create_ai_test_step_workflow(
    *,
    selected_model: str = "gpt-5.4",
) -> Workflow:
    """
    Template 2: AI Test Step Generation from Natural Language

    Flow: Analyze prompt → Generate steps → Enrich with page objects → Validate
    """
    nodes = [
        WorkflowNode(
            id="analyze_prompt",
            name="Analyze Prompt",
            description="Classify the test requirement and determine generation strategy",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                model=selected_model,
                temperature=0.2,
                max_tokens=1500,
                system_prompt="Analyze the test requirement and classify its domain, complexity, and type.",
                user_prompt_template="Classify this test requirement:\n{{prompt}}\n\nReturn JSON: {domain, complexity, test_type, key_elements}",
            ),
            tags=["analysis"],
        ),
        WorkflowNode(
            id="generate_steps",
            name="Generate Test Steps",
            description="Generate automation-ready test steps",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                model=selected_model,
                temperature=0.3,
                max_tokens=3000,
                system_prompt=(
                    "You are a senior QA automation architect. Generate precise, "
                    "automation-ready test steps. Return valid JSON."
                ),
                user_prompt_template=(
                    "Generate test steps for:\n{{prompt}}\n\n"
                    "Analysis: {{from_analyze_prompt}}\n\n"
                    "Page objects: {{page_objects}}\n\n"
                    "Return JSON: {steps: [{step_no, test_step_description, page, "
                    "element_name, action_type, values, expected_result, xpath, confidence}]}"
                ),
            ),
            retry_config=RetryConfig(strategy=RetryStrategy.FALLBACK_MODEL, max_retries=2, fallback_model="claude-sonnet-4-20250514"),
            tags=["generation"],
        ),
        WorkflowNode(
            id="validate_steps",
            name="Validate Steps",
            description="Validate generated steps structure",
            node_type=NodeType.VALIDATOR,
            config={
                "data_key": "from_generate_steps",
                "rules": [
                    {"type": "required_field", "field": "steps"},
                    {"type": "min_length", "field": "steps", "value": 1},
                ],
            },
            tags=["validation"],
        ),
    ]

    edges = [
        WorkflowEdge(source_node_id="analyze_prompt", target_node_id="generate_steps", condition_type=EdgeConditionType.ON_SUCCESS),
        WorkflowEdge(source_node_id="generate_steps", target_node_id="validate_steps", condition_type=EdgeConditionType.ON_SUCCESS),
    ]

    return Workflow(
        name="AI Test Step Generation",
        description="Generate automation-ready test steps from natural language",
        nodes=nodes,
        edges=edges,
        entry_node_id="analyze_prompt",
        tags=["test-steps", "ai-generation"],
        max_execution_time_seconds=120,
        max_total_cost_usd=2.0,
    )


def create_multi_model_consensus_workflow(
    *,
    models: list[str] | None = None,
) -> Workflow:
    """
    Template 3: Multi-Model Consensus

    Flow: Fork → Run on Model A, B, C in parallel → Join → Compare → Select best
    """
    models = models or ["gpt-5.4", "claude-sonnet-4-20250514"]

    nodes = [
        WorkflowNode(
            id="fork",
            name="Parallel Fork",
            description="Fan out to multiple models",
            node_type=NodeType.PARALLEL_FORK,
        ),
    ]

    edges = []

    for i, model in enumerate(models):
        model_node_id = f"model_{i}"
        provider = "anthropic" if "claude" in model else "openai"
        nodes.append(WorkflowNode(
            id=model_node_id,
            name=f"Model: {model}",
            description=f"Execute task on {model}",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                provider=provider,
                model=model,
                temperature=0.3,
                max_tokens=4000,
                system_prompt="{{system_prompt}}",
                user_prompt_template="{{user_prompt}}",
            ),
            tags=["consensus", model],
        ))
        edges.append(WorkflowEdge(
            source_node_id="fork",
            target_node_id=model_node_id,
            condition_type=EdgeConditionType.ALWAYS,
        ))
        edges.append(WorkflowEdge(
            source_node_id=model_node_id,
            target_node_id="join",
            condition_type=EdgeConditionType.ALWAYS,
        ))

    nodes.extend([
        WorkflowNode(
            id="join",
            name="Parallel Join",
            description="Collect results from all models",
            node_type=NodeType.PARALLEL_JOIN,
        ),
        WorkflowNode(
            id="select_best",
            name="Select Best Result",
            description="Compare model outputs and select the best one",
            node_type=NodeType.AGGREGATOR,
            config={
                "strategy": "best_score",
                "score_field": "confidence",
                "source_keys": [f"from_model_{i}" for i in range(len(models))],
            },
            tags=["consensus", "selection"],
        ),
    ])

    edges.append(WorkflowEdge(
        source_node_id="join",
        target_node_id="select_best",
        condition_type=EdgeConditionType.ON_SUCCESS,
    ))

    return Workflow(
        name="Multi-Model Consensus",
        description=f"Run task on {len(models)} models and select the best result",
        nodes=nodes,
        edges=edges,
        entry_node_id="fork",
        tags=["consensus", "multi-model"],
        max_execution_time_seconds=180,
        max_total_cost_usd=5.0,
    )


def create_failure_triage_workflow(
    *,
    selected_model: str = "gpt-5.4",
) -> Workflow:
    """
    Template 4: Automated Failure Triage

    Flow: Collect error → AI classify → Determine severity → Route action
    """
    nodes = [
        WorkflowNode(
            id="classify_failure",
            name="Classify Failure",
            description="AI-powered root cause classification",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                model=selected_model,
                temperature=0.2,
                max_tokens=1500,
                system_prompt="You are a test failure analysis expert. Classify the root cause.",
                user_prompt_template=(
                    "Classify this test failure:\n"
                    "Test: {{testcase_name}}\nError: {{error_message}}\n"
                    "Steps: {{step_details}}\n\n"
                    "Return JSON: {category, confidence, summary, root_cause, suggested_fix, severity}"
                ),
            ),
            tags=["triage", "classification"],
        ),
        WorkflowNode(
            id="check_severity",
            name="Check Severity",
            description="Route based on failure severity",
            node_type=NodeType.CONDITION,
            condition_expression="result.get('severity') in ('critical', 'high')",
            tags=["routing"],
        ),
        WorkflowNode(
            id="auto_heal",
            name="Attempt Auto-Heal",
            description="Try automatic healing for locator/timing issues",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                model=selected_model,
                temperature=0.1,
                max_tokens=1000,
                system_prompt="Suggest a concrete fix for this test failure.",
                user_prompt_template="Failure: {{from_classify_failure}}\nSuggest fix as JSON: {fix_type, fix_details, confidence}",
            ),
            tags=["healing"],
        ),
        WorkflowNode(
            id="escalate",
            name="Escalate to Team",
            description="Flag high-severity failures for human attention",
            node_type=NodeType.HUMAN_REVIEW,
            config={
                "review_prompt": "High-severity test failure requires attention.",
                "timeout_seconds": 43200,
            },
            tags=["escalation"],
        ),
    ]

    edges = [
        WorkflowEdge(source_node_id="classify_failure", target_node_id="check_severity", condition_type=EdgeConditionType.ON_SUCCESS),
        WorkflowEdge(source_node_id="check_severity", target_node_id="escalate", condition_type=EdgeConditionType.ON_CONDITION, condition_expression="result.get('condition_result', False)"),
        WorkflowEdge(source_node_id="check_severity", target_node_id="auto_heal", condition_type=EdgeConditionType.ON_CONDITION, condition_expression="not result.get('condition_result', True)"),
    ]

    return Workflow(
        name="Failure Triage Pipeline",
        description="Automated failure classification, healing, and escalation",
        nodes=nodes,
        edges=edges,
        entry_node_id="classify_failure",
        tags=["triage", "failure-analysis"],
        max_execution_time_seconds=120,
        max_total_cost_usd=1.0,
    )


def create_regression_impact_workflow(
    *,
    selected_model: str = "gpt-5.4",
) -> Workflow:
    """
    Template 5: Regression Impact Analysis

    Flow: Detect changes → Analyze impact → Prioritize tests → Report
    """
    nodes = [
        WorkflowNode(
            id="analyze_changes",
            name="Analyze UI Changes",
            description="Analyze what changed in the UI/page objects",
            node_type=NodeType.AI_MODEL,
            ai_config=AIModelConfig(
                model=selected_model,
                temperature=0.2,
                max_tokens=2000,
                system_prompt="You are a QA impact analyst. Analyze UI changes and their test impact.",
                user_prompt_template=(
                    "Analyze these UI changes:\n{{changes}}\n\n"
                    "Affected page: {{page_name}}\n"
                    "Known test cases: {{test_cases}}\n\n"
                    "Return JSON: {impact_summary, risk_level, affected_tests: [{name, impact, priority}]}"
                ),
            ),
            tags=["impact", "analysis"],
        ),
        WorkflowNode(
            id="prioritize",
            name="Prioritize Test Execution",
            description="Rank affected tests by risk and priority",
            node_type=NodeType.TRANSFORM,
            config={
                "transform_type": "passthrough",
                "source_key": "from_analyze_changes",
            },
            tags=["prioritization"],
        ),
    ]

    edges = [
        WorkflowEdge(source_node_id="analyze_changes", target_node_id="prioritize", condition_type=EdgeConditionType.ON_SUCCESS),
    ]

    return Workflow(
        name="Regression Impact Analysis",
        description="Analyze UI changes and prioritize regression test execution",
        nodes=nodes,
        edges=edges,
        entry_node_id="analyze_changes",
        tags=["regression", "impact-analysis"],
        max_execution_time_seconds=90,
        max_total_cost_usd=1.0,
    )


# ---------------------------------------------------------------------------
# Template registry
# ---------------------------------------------------------------------------

WORKFLOW_TEMPLATES: dict[str, dict[str, Any]] = {
    "brd_to_testcases": {
        "name": "BRD to Test Cases",
        "description": "Analyze BRD documents and generate comprehensive test cases with optional human review",
        "category": "test_generation",
        "factory": create_brd_to_testcases_workflow,
        "parameters": ["project_name", "module_name", "selected_model", "require_human_review"],
    },
    "ai_test_steps": {
        "name": "AI Test Step Generation",
        "description": "Generate automation-ready test steps from natural language descriptions",
        "category": "test_generation",
        "factory": create_ai_test_step_workflow,
        "parameters": ["selected_model"],
    },
    "multi_model_consensus": {
        "name": "Multi-Model Consensus",
        "description": "Run the same task on multiple AI models and select the best result",
        "category": "ai_optimization",
        "factory": create_multi_model_consensus_workflow,
        "parameters": ["models"],
    },
    "failure_triage": {
        "name": "Failure Triage Pipeline",
        "description": "Automated failure classification, healing attempts, and escalation",
        "category": "maintenance",
        "factory": create_failure_triage_workflow,
        "parameters": ["selected_model"],
    },
    "regression_impact": {
        "name": "Regression Impact Analysis",
        "description": "Analyze UI changes and prioritize regression test execution",
        "category": "maintenance",
        "factory": create_regression_impact_workflow,
        "parameters": ["selected_model"],
    },
}


def list_templates() -> list[dict[str, Any]]:
    """List all available workflow templates."""
    return [
        {
            "id": tid,
            "name": info["name"],
            "description": info["description"],
            "category": info["category"],
            "parameters": info["parameters"],
        }
        for tid, info in WORKFLOW_TEMPLATES.items()
    ]


def create_from_template(template_id: str, **kwargs) -> Workflow:
    """Create a workflow from a template with the given parameters."""
    template = WORKFLOW_TEMPLATES.get(template_id)
    if not template:
        raise ValueError(f"Unknown template: {template_id}. Available: {list(WORKFLOW_TEMPLATES.keys())}")

    factory = template["factory"]
    # Filter kwargs to only include valid parameters
    valid_params = template["parameters"]
    filtered_kwargs = {k: v for k, v in kwargs.items() if k in valid_params}

    return factory(**filtered_kwargs)
