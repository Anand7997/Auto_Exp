"""Cypress compatibility adapter for EXtreme.

Translates ``CommandEnvelope`` operations into Cypress spec file generation
and CLI execution via the existing ``CypressTestExecutor``.  Because Cypress
runs in-browser via its own Node.js runner, the adapter generates a temporary
spec file for each command and invokes the Cypress CLI to execute it.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import uuid
from typing import Any, Callable

from .base import BaseExecutorAdapter
from ..contracts import CommandEnvelope, ExecutionContext, ExecutionSession
from ..shared import to_cypress_key


# ---------------------------------------------------------------------------
# Cypress spec template helpers
# ---------------------------------------------------------------------------

def _cy_selector(selector: str | None) -> str:
    """Convert a raw selector to a Cypress cy.get() / cy.xpath() call."""
    if not selector:
        return "cy.get('body')"
    sel = selector.strip()
    if sel.startswith("/") or sel.startswith("(") or sel.startswith(".//"):
        # XPath — use cypress-xpath plugin
        escaped = sel.replace("'", "\\'")
        return f"cy.xpath('{escaped}')"
    escaped = sel.replace("'", "\\'")
    return f"cy.get('{escaped}')"


def _build_spec(operation: str, selector: str | None, values: str, extra: dict[str, Any]) -> str:
    """Return a minimal Cypress spec string for one command."""
    cy_sel = _cy_selector(selector)
    lines = [
        "describe('EXtreme single command', () => {",
        "  it('runs', () => {",
    ]

    if operation in {"NAVIGATE_TO_URL", "OPEN_URL", "OPEN_BROWSER"}:
        url = (values or selector or "").strip()
        lines.append(f"    cy.visit('{url}');")

    elif operation == "CLICK":
        lines.append(f"    {cy_sel}.click();")

    elif operation == "DOUBLE_CLICK":
        lines.append(f"    {cy_sel}.dblclick();")

    elif operation == "RIGHT_CLICK":
        lines.append(f"    {cy_sel}.rightclick();")

    elif operation == "MOUSE_OVER":
        lines.append(f"    {cy_sel}.trigger('mouseover');")

    elif operation in {"CLICK_AND_TYPE", "TYPE", "INPUT", "ENTER_TEXT"}:
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.click().type('{escaped_val}');")

    elif operation == "CLEAR_AND_TYPE":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.clear().type('{escaped_val}');")

    elif operation in {"CLICK_AND_SELECT", "SELECT_OPTION"}:
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.select('{escaped_val}');")

    elif operation == "RADIO_BUTTON":
        lines.append(f"    {cy_sel}.check();")

    elif operation == "HANDLE_CHECKBOX":
        lines.append(f"    {cy_sel}.check();")

    elif operation == "PRESS_KEY":
        cy_key = to_cypress_key(values or "Enter")
        lines.append(f"    cy.get('body').type('{cy_key}');")

    elif operation in {"WAIT", "SMART_WAIT"}:
        try:
            wait_ms = int(float(values or "1000"))
        except (ValueError, TypeError):
            wait_ms = 1000
        lines.append(f"    cy.wait({wait_ms});")

    elif operation == "VERIFY_TEXT":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.should('contain.text', '{escaped_val}');")

    elif operation == "VERIFY_INPUT_VALUE":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.should('have.value', '{escaped_val}');")

    elif operation in {"VERIFY_EXISTS", "VERIFY_ELEMENT"}:
        lines.append(f"    {cy_sel}.should('exist');")

    elif operation == "VERIFY_VISIBLE":
        lines.append(f"    {cy_sel}.should('be.visible');")

    elif operation == "VERIFY_ENABLED":
        lines.append(f"    {cy_sel}.should('not.be.disabled');")

    elif operation == "VERIFY_URL_CONTAINS":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    cy.url().should('include', '{escaped_val}');")

    elif operation == "VERIFY_PAGE_TITLE":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    cy.title().should('include', '{escaped_val}');")

    elif operation == "VERIFY_ATTRIBUTE":
        if "=" in values:
            attr_name, attr_val = [p.strip() for p in values.split("=", 1)]
            escaped_val = attr_val.replace("'", "\\'")
            lines.append(f"    {cy_sel}.should('have.attr', '{attr_name}', '{escaped_val}');")

    elif operation == "SCREENSHOT":
        artifact_id = extra.get("artifact_id", uuid.uuid4().hex[:12])
        lines.append(f"    cy.screenshot('extreme-shot-{artifact_id}');")

    elif operation == "UPLOAD":
        escaped_val = values.replace("'", "\\'")
        lines.append(f"    {cy_sel}.selectFile('{escaped_val}');")

    elif operation == "REFRESH_PAGE":
        lines.append("    cy.reload();")

    elif operation == "GO_BACK":
        lines.append("    cy.go('back');")

    elif operation == "GO_FORWARD":
        lines.append("    cy.go('forward');")

    elif operation in {"SWITCH_TO_IFRAME", "SWITCH_FRAME"}:
        lines.append(f"    // iframe switching: {cy_sel}.its('0.contentDocument').should('exist');")

    elif operation in {"SWITCH_TO_DEFAULT_CONTENT", "SWITCH_DEFAULT_CONTENT"}:
        lines.append("    // switched to default content (no-op in Cypress)")

    elif operation == "DRAG_AND_DROP":
        target_sel = _cy_selector(values.strip() if values else None)
        lines.append(f"    {cy_sel}.drag({target_sel});")

    elif operation in {"SCROLL_DOWN", "SCROLL_UP", "SCROLL"}:
        direction = -300 if "UP" in operation else 300
        lines.append(f"    cy.scrollTo(0, {direction});")

    elif operation == "GET_TEXT":
        lines.append(f"    {cy_sel}.invoke('text').then((text) => {{ cy.log(text); }});")

    elif operation == "INTERCEPT_ROUTE":
        route = (values or "**/*").replace("'", "\\'")
        lines.append(f"    cy.intercept('{route}').as('intercepted');")

    elif operation == "FULFILL_ROUTE":
        route = (values or "**/*").replace("'", "\\'")
        lines.append(f"    cy.intercept('{route}', {{ statusCode: 200, body: {{}} }}).as('fulfilled');")

    else:
        lines.append(f"    cy.log('EXtreme: unhandled operation {operation}');")

    lines += ["  });", "});"]
    return "\n".join(lines)


class CypressExecutorAdapter(BaseExecutorAdapter):
    """Wrap the current Cypress executor behind the EXtreme adapter contract."""

    def __init__(self, factory: Callable[..., Any], **default_kwargs: Any) -> None:
        super().__init__(
            name="cypress",
            mode="in_browser",
            display_name="Cypress In-Browser Adapter",
            factory=factory,
            default_kwargs=default_kwargs,
            feature_flags=(
                "in-browser",
                "dom-heavy",
                "time-travel-friendly",
            ),
        )
        # Cypress project root — fall back to the runtime project bundled in the repo
        self._cypress_project = default_kwargs.get(
            "cypress_project",
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "cypress_runtime_project"),
        )

    # ------------------------------------------------------------------
    # Core dispatch
    # ------------------------------------------------------------------

    def _dispatch_command(
        self,
        command: CommandEnvelope,
        *,
        context: ExecutionContext,
        session: ExecutionSession,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Generate a Cypress spec and run it via the CLI."""

        operation = str(command.operation or "").upper().strip()
        selector = self._selector_value(command)
        args = command.args or {}
        values = str(args.get("values") or "")

        artifact_id = uuid.uuid4().hex[:12]
        extra = {"artifact_id": artifact_id}

        spec_content = _build_spec(operation, selector, values, extra)

        data: dict[str, Any] = {"operation": operation, "selector": selector}
        artifacts: list[dict[str, Any]] = []

        # Write spec to a temp file inside the Cypress project
        specs_dir = os.path.join(self._cypress_project, "cypress", "e2e")
        os.makedirs(specs_dir, exist_ok=True)
        spec_path = os.path.join(specs_dir, f"extreme_cmd_{artifact_id}.cy.js")

        try:
            with open(spec_path, "w", encoding="utf-8") as fh:
                fh.write(spec_content)

            cmd = [
                "npx", "cypress", "run",
                "--spec", spec_path,
                "--headless",
                "--reporter", "json",
            ]
            result = subprocess.run(
                cmd,
                cwd=self._cypress_project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )

            data["exit_code"] = result.returncode
            data["stdout"] = result.stdout[-2000:] if result.stdout else ""
            data["stderr"] = result.stderr[-1000:] if result.stderr else ""

            if result.returncode != 0:
                raise RuntimeError(
                    f"Cypress spec failed (exit {result.returncode}): "
                    f"{result.stderr[-500:] or result.stdout[-500:]}"
                )

            # Collect screenshot artifact if SCREENSHOT operation
            if operation == "SCREENSHOT":
                screenshot_path = os.path.join(
                    self._cypress_project,
                    "cypress", "screenshots",
                    f"extreme-shot-{artifact_id}.png",
                )
                if os.path.exists(screenshot_path):
                    artifacts.append({
                        "artifact_id": artifact_id,
                        "kind": "screenshot",
                        "name": f"extreme-shot-{artifact_id}.png",
                        "path": screenshot_path,
                    })

        finally:
            # Clean up the temporary spec file
            try:
                os.remove(spec_path)
            except OSError:
                pass

        return data, artifacts
