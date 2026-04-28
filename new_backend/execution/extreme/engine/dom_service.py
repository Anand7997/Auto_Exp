"""DOM interaction service for EXtreme — direct CDP element operations.

Provides querySelector, querySelectorAll, XPath evaluation, attribute reads,
text content, bounding boxes, visibility checks, and element scrolling —
all via raw CDP commands without Selenium or Playwright.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .cdp_client import CDPSession


@dataclass
class ElementHandle:
    """Lightweight handle to a DOM element resolved via CDP."""

    node_id: int
    backend_node_id: int
    object_id: str
    session: CDPSession
    tag_name: str = ""
    attributes: dict[str, str] = field(default_factory=dict)

    def get_attribute(self, name: str) -> str | None:
        return self.attributes.get(name)

    def get_text(self) -> str:
        """Return the innerText of this element."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { return this.innerText || this.textContent || ''; }",
            "objectId": self.object_id,
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    def get_value(self) -> str:
        """Return the .value property (for form inputs)."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { return this.value || ''; }",
            "objectId": self.object_id,
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    def get_bounding_box(self) -> dict[str, float] | None:
        """Return {x, y, width, height} or None if invisible."""
        resp = self.session.send("DOM.getBoxModel", {"objectId": self.object_id})
        if resp.error:
            return None
        model = resp.result.get("model", {})
        content = model.get("content", [])
        if len(content) < 8:
            return None
        x = content[0]
        y = content[1]
        width = content[2] - content[0]
        height = content[5] - content[1]
        return {"x": x, "y": y, "width": width, "height": height}

    def is_visible(self) -> bool:
        """Check if the element is visible in the viewport."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": """function() {
                const rect = this.getBoundingClientRect();
                const style = window.getComputedStyle(this);
                return (
                    rect.width > 0 &&
                    rect.height > 0 &&
                    style.visibility !== 'hidden' &&
                    style.display !== 'none' &&
                    parseFloat(style.opacity) > 0
                );
            }""",
            "objectId": self.object_id,
            "returnByValue": True,
        })
        return bool(resp.result.get("result", {}).get("value", False))

    def is_enabled(self) -> bool:
        """Check if the element is enabled (not disabled)."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { return !this.disabled; }",
            "objectId": self.object_id,
            "returnByValue": True,
        })
        return bool(resp.result.get("result", {}).get("value", True))

    def is_checked(self) -> bool:
        """Check if a checkbox/radio is checked."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { return !!this.checked; }",
            "objectId": self.object_id,
            "returnByValue": True,
        })
        return bool(resp.result.get("result", {}).get("value", False))

    def scroll_into_view(self) -> None:
        """Scroll the element into the visible viewport."""
        self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { this.scrollIntoViewIfNeeded(true); }",
            "objectId": self.object_id,
        })

    def get_center_point(self) -> tuple[float, float] | None:
        """Return (x, y) center of the element for click targeting."""
        box = self.get_bounding_box()
        if not box:
            # Fall back to JS
            resp = self.session.send("Runtime.callFunctionOn", {
                "functionDeclaration": """function() {
                    const rect = this.getBoundingClientRect();
                    return JSON.stringify({x: rect.x + rect.width/2, y: rect.y + rect.height/2});
                }""",
                "objectId": self.object_id,
                "returnByValue": True,
            })
            raw = resp.result.get("result", {}).get("value")
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                return (float(data["x"]), float(data["y"]))
            return None
        return (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def set_value(self, value: str) -> None:
        """Set the .value property and fire input/change events."""
        self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": f"""function() {{
                this.focus();
                this.value = {json.dumps(value)};
                this.dispatchEvent(new Event('input', {{bubbles: true}}));
                this.dispatchEvent(new Event('change', {{bubbles: true}}));
            }}""",
            "objectId": self.object_id,
        })

    def clear(self) -> None:
        """Clear the element's value."""
        self.set_value("")

    def select_option(self, value: str | None = None, label: str | None = None) -> None:
        """Select an <option> by value or visible label."""
        js = "function() {\n"
        if label:
            js += f"  const opts = Array.from(this.options);\n"
            js += f"  const opt = opts.find(o => o.text.trim() === {json.dumps(label)});\n"
            js += f"  if (opt) {{ this.value = opt.value; }}\n"
        elif value:
            js += f"  this.value = {json.dumps(value)};\n"
        js += "  this.dispatchEvent(new Event('change', {bubbles: true}));\n}"
        self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": js,
            "objectId": self.object_id,
        })

    def check(self, checked: bool = True) -> None:
        """Check or uncheck a checkbox/radio."""
        self.session.send("Runtime.callFunctionOn", {
            "functionDeclaration": f"""function() {{
                if (this.checked !== {str(checked).lower()}) {{
                    this.click();
                }}
            }}""",
            "objectId": self.object_id,
        })

    def set_input_files(self, file_paths: list[str]) -> None:
        """Set file(s) on a file input element."""
        self.session.send("DOM.setFileInputFiles", {
            "objectId": self.object_id,
            "files": file_paths,
        })


class DOMService:
    """High-level DOM query and manipulation service using CDP."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Query methods
    # ------------------------------------------------------------------

    def query_selector(self, selector: str) -> ElementHandle | None:
        """Find a single element using a CSS selector or XPath."""
        if self._is_xpath(selector):
            return self._query_xpath_single(selector)

        # CSS selector via Runtime.evaluate
        resp = self.session.send("Runtime.evaluate", {
            "expression": f"document.querySelector({json.dumps(selector)})",
            "returnByValue": False,
        })
        result = resp.result.get("result", {})
        if result.get("subtype") == "null" or result.get("type") == "undefined":
            return None
        object_id = result.get("objectId")
        if not object_id:
            return None
        return self._build_handle(object_id)

    def query_selector_all(self, selector: str) -> list[ElementHandle]:
        """Find all elements matching a CSS selector or XPath."""
        if self._is_xpath(selector):
            return self._query_xpath_all(selector)

        resp = self.session.send("Runtime.evaluate", {
            "expression": f"Array.from(document.querySelectorAll({json.dumps(selector)}))",
            "returnByValue": False,
        })
        result = resp.result.get("result", {})
        object_id = result.get("objectId")
        if not object_id:
            return []
        return self._collect_array_handles(object_id)

    def wait_for_selector(
        self,
        selector: str,
        *,
        timeout: float = 15.0,
        visible: bool = False,
    ) -> ElementHandle | None:
        """Poll for an element to appear in the DOM."""
        import time

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            el = self.query_selector(selector)
            if el is not None:
                if visible and not el.is_visible():
                    time.sleep(0.2)
                    continue
                return el
            time.sleep(0.2)
        return None

    def get_document_title(self) -> str:
        """Return the current page title."""
        resp = self.session.send("Runtime.evaluate", {
            "expression": "document.title",
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    def get_document_url(self) -> str:
        """Return the current page URL."""
        resp = self.session.send("Runtime.evaluate", {
            "expression": "window.location.href",
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    def get_page_content(self) -> str:
        """Return the full page HTML source."""
        resp = self.session.send("Runtime.evaluate", {
            "expression": "document.documentElement.outerHTML",
            "returnByValue": True,
        })
        return str(resp.result.get("result", {}).get("value", ""))

    # ------------------------------------------------------------------
    # XPath helpers
    # ------------------------------------------------------------------

    def _is_xpath(self, selector: str) -> bool:
        return selector.startswith("/") or selector.startswith("(") or selector.startswith("./")

    def _query_xpath_single(self, xpath: str) -> ElementHandle | None:
        resp = self.session.send("Runtime.evaluate", {
            "expression": f"""
                (function() {{
                    const r = document.evaluate(
                        {json.dumps(xpath)}, document, null,
                        XPathResult.FIRST_ORDERED_NODE_TYPE, null
                    );
                    return r.singleNodeValue;
                }})()
            """,
            "returnByValue": False,
        })
        result = resp.result.get("result", {})
        if result.get("subtype") == "null" or result.get("type") == "undefined":
            return None
        object_id = result.get("objectId")
        if not object_id:
            return None
        return self._build_handle(object_id)

    def _query_xpath_all(self, xpath: str) -> list[ElementHandle]:
        resp = self.session.send("Runtime.evaluate", {
            "expression": f"""
                (function() {{
                    const r = document.evaluate(
                        {json.dumps(xpath)}, document, null,
                        XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null
                    );
                    const nodes = [];
                    for (let i = 0; i < r.snapshotLength; i++) {{
                        nodes.push(r.snapshotItem(i));
                    }}
                    return nodes;
                }})()
            """,
            "returnByValue": False,
        })
        result = resp.result.get("result", {})
        object_id = result.get("objectId")
        if not object_id:
            return []
        return self._collect_array_handles(object_id)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_handle(self, object_id: str) -> ElementHandle:
        """Build an ElementHandle from a Runtime object ID."""
        # Resolve node details
        desc_resp = self.session.send("DOM.describeNode", {"objectId": object_id})
        node = desc_resp.result.get("node", {})

        attrs_raw = node.get("attributes", [])
        attrs = {}
        for i in range(0, len(attrs_raw) - 1, 2):
            attrs[attrs_raw[i]] = attrs_raw[i + 1]

        return ElementHandle(
            node_id=node.get("nodeId", 0),
            backend_node_id=node.get("backendNodeId", 0),
            object_id=object_id,
            session=self.session,
            tag_name=node.get("nodeName", "").lower(),
            attributes=attrs,
        )

    def _collect_array_handles(self, array_object_id: str) -> list[ElementHandle]:
        """Iterate a JS array object and build ElementHandles."""
        props_resp = self.session.send("Runtime.getProperties", {
            "objectId": array_object_id,
            "ownProperties": True,
        })
        handles = []
        for prop in props_resp.result.get("result", []):
            name = prop.get("name", "")
            if not name.isdigit():
                continue
            value = prop.get("value", {})
            oid = value.get("objectId")
            if oid and value.get("type") == "object" and value.get("subtype") != "null":
                try:
                    handles.append(self._build_handle(oid))
                except Exception:
                    pass
        return handles
