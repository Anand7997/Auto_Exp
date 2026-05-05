"""Input helpers for the EXtreme native CDP engine.

Provides mouse clicks, keyboard input, character-by-character typing,
drag-and-drop, and scroll — all via raw CDP Input domain commands.
"""

from __future__ import annotations

import time
from typing import Any

from .cdp_client import CDPSession
from .dom_service import ElementHandle


# ---------------------------------------------------------------------------
# Key code lookup table
# ---------------------------------------------------------------------------

_SPECIAL_KEY_MAP: dict[str, dict[str, Any]] = {
    "ENTER":      {"key": "Enter",      "code": "Enter",      "windowsVirtualKeyCode": 13},
    "TAB":        {"key": "Tab",        "code": "Tab",        "windowsVirtualKeyCode": 9},
    "ESCAPE":     {"key": "Escape",     "code": "Escape",     "windowsVirtualKeyCode": 27},
    "BACKSPACE":  {"key": "Backspace",  "code": "Backspace",  "windowsVirtualKeyCode": 8},
    "DELETE":     {"key": "Delete",     "code": "Delete",     "windowsVirtualKeyCode": 46},
    "SPACE":      {"key": " ",          "code": "Space",      "windowsVirtualKeyCode": 32},
    "ARROWDOWN":  {"key": "ArrowDown",  "code": "ArrowDown",  "windowsVirtualKeyCode": 40},
    "ARROWUP":    {"key": "ArrowUp",    "code": "ArrowUp",    "windowsVirtualKeyCode": 38},
    "ARROWLEFT":  {"key": "ArrowLeft",  "code": "ArrowLeft",  "windowsVirtualKeyCode": 37},
    "ARROWRIGHT": {"key": "ArrowRight", "code": "ArrowRight", "windowsVirtualKeyCode": 39},
    "HOME":       {"key": "Home",       "code": "Home",       "windowsVirtualKeyCode": 36},
    "END":        {"key": "End",        "code": "End",        "windowsVirtualKeyCode": 35},
    "PAGEUP":     {"key": "PageUp",     "code": "PageUp",     "windowsVirtualKeyCode": 33},
    "PAGEDOWN":   {"key": "PageDown",   "code": "PageDown",   "windowsVirtualKeyCode": 34},
    "CONTROL":    {"key": "Control",    "code": "ControlLeft", "windowsVirtualKeyCode": 17},
    "ALT":        {"key": "Alt",        "code": "AltLeft",     "windowsVirtualKeyCode": 18},
    "SHIFT":      {"key": "Shift",      "code": "ShiftLeft",   "windowsVirtualKeyCode": 16},
    "META":       {"key": "Meta",       "code": "MetaLeft",    "windowsVirtualKeyCode": 91},
    "F1":  {"key": "F1",  "code": "F1",  "windowsVirtualKeyCode": 112},
    "F2":  {"key": "F2",  "code": "F2",  "windowsVirtualKeyCode": 113},
    "F3":  {"key": "F3",  "code": "F3",  "windowsVirtualKeyCode": 114},
    "F4":  {"key": "F4",  "code": "F4",  "windowsVirtualKeyCode": 115},
    "F5":  {"key": "F5",  "code": "F5",  "windowsVirtualKeyCode": 116},
    "F6":  {"key": "F6",  "code": "F6",  "windowsVirtualKeyCode": 117},
    "F7":  {"key": "F7",  "code": "F7",  "windowsVirtualKeyCode": 118},
    "F8":  {"key": "F8",  "code": "F8",  "windowsVirtualKeyCode": 119},
    "F9":  {"key": "F9",  "code": "F9",  "windowsVirtualKeyCode": 120},
    "F10": {"key": "F10", "code": "F10", "windowsVirtualKeyCode": 121},
    "F11": {"key": "F11", "code": "F11", "windowsVirtualKeyCode": 122},
    "F12": {"key": "F12", "code": "F12", "windowsVirtualKeyCode": 123},
}


class InputService:
    """Mouse, keyboard, and drag-and-drop helpers over CDP Input domain."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Mouse
    # ------------------------------------------------------------------

    def click(
        self,
        element: ElementHandle,
        *,
        button: str = "left",
        click_count: int = 1,
    ) -> None:
        """Click an element at its visual center.

        Uses a single ``Runtime.callFunctionOn`` call to scroll the element
        into view and retrieve its center coordinates in one CDP round-trip,
        then dispatches the three mouse events.  This is 2 round-trips total
        instead of the previous 4 (scroll + getBoxModel + 3×dispatchMouseEvent
        minus one reuse = still 4).
        """
        resp = self.session.send("Runtime.callFunctionOn", {
            "objectId": element.object_id,
            "functionDeclaration": (
                "function() {"
                "  this.scrollIntoViewIfNeeded(true);"
                "  var r = this.getBoundingClientRect();"
                "  return {x: r.left + r.width / 2, y: r.top + r.height / 2};"
                "}"
            ),
            "returnByValue": True,
        })
        val = resp.result.get("result", {}).get("value") or {}
        x = float(val.get("x", 0))
        y = float(val.get("y", 0))
        if x == 0.0 and y == 0.0:
            raise RuntimeError("[EXTREME_NATIVE] Unable to resolve click coordinates")

        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseMoved", "x": x, "y": y,
            "button": button, "clickCount": 0,
        })
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mousePressed", "x": x, "y": y,
            "button": button, "clickCount": click_count,
        })
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseReleased", "x": x, "y": y,
            "button": button, "clickCount": click_count,
        })

    def hover(self, element: ElementHandle) -> None:
        """Move the mouse pointer over the element center."""
        resp = self.session.send("Runtime.callFunctionOn", {
            "objectId": element.object_id,
            "functionDeclaration": (
                "function() {"
                "  this.scrollIntoViewIfNeeded(true);"
                "  var r = this.getBoundingClientRect();"
                "  return {x: r.left + r.width / 2, y: r.top + r.height / 2};"
                "}"
            ),
            "returnByValue": True,
        })
        val = resp.result.get("result", {}).get("value") or {}
        x = float(val.get("x", 0))
        y = float(val.get("y", 0))
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseMoved", "x": x, "y": y,
            "button": "none", "clickCount": 0,
        })

    def drag_and_drop(
        self,
        source: ElementHandle,
        target: ElementHandle,
        *,
        steps: int = 10,
        step_delay: float = 0.02,
    ) -> None:
        """Drag from *source* element center to *target* element center."""

        def _get_center(el: ElementHandle) -> tuple[float, float]:
            resp = self.session.send("Runtime.callFunctionOn", {
                "objectId": el.object_id,
                "functionDeclaration": (
                    "function() {"
                    "  this.scrollIntoViewIfNeeded(true);"
                    "  var r = this.getBoundingClientRect();"
                    "  return {x: r.left + r.width / 2, y: r.top + r.height / 2};"
                    "}"
                ),
                "returnByValue": True,
            })
            val = resp.result.get("result", {}).get("value") or {}
            return float(val.get("x", 0)), float(val.get("y", 0))

        sx, sy = _get_center(source)
        tx, ty = _get_center(target)

        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseMoved", "x": sx, "y": sy, "button": "left",
        })
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mousePressed", "x": sx, "y": sy,
            "button": "left", "clickCount": 1,
        })
        for i in range(1, steps + 1):
            ix = sx + (tx - sx) * i / steps
            iy = sy + (ty - sy) * i / steps
            self.session.send("Input.dispatchMouseEvent", {
                "type": "mouseMoved", "x": ix, "y": iy, "button": "left",
            })
            time.sleep(step_delay)
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseReleased", "x": tx, "y": ty,
            "button": "left", "clickCount": 1,
        })

    def scroll(self, *, delta_x: int = 0, delta_y: int = 300) -> None:
        """Dispatch a mouse wheel event."""
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseWheel",
            "x": 400, "y": 400,
            "deltaX": delta_x, "deltaY": delta_y,
            "button": "none", "clickCount": 0,
        })

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------

    def press_key(self, key: str) -> None:
        """Press-and-release a single key (special or printable)."""
        normalized = str(key or "Enter").strip()
        payload = _SPECIAL_KEY_MAP.get(normalized.upper())
        if payload:
            self.session.send("Input.dispatchKeyEvent", {"type": "keyDown", **payload})
            self.session.send("Input.dispatchKeyEvent", {"type": "keyUp", **payload})
            return

        # Single printable character
        if len(normalized) == 1:
            self._dispatch_char(normalized)
            return

        # Fall back to insertText for multi-char strings
        self.session.send("Input.insertText", {"text": normalized})

    def type_text(
        self,
        text: str,
        *,
        delay_ms: int = 0,
    ) -> None:
        """Type a string character by character (realistic key events).

        Each character fires keyDown → char → keyUp so that JS frameworks
        (React, Vue, Angular) register the input correctly.  Use *delay_ms*
        to simulate human typing speed.
        """
        for char in text:
            self._dispatch_char(char)
            if delay_ms > 0:
                time.sleep(delay_ms / 1000)

    def select_all_and_delete(self) -> None:
        """Ctrl+A then Delete — clears a focused input field."""
        ctrl = _SPECIAL_KEY_MAP["CONTROL"]
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyDown", **ctrl,
        })
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyDown",
            "key": "a", "code": "KeyA",
            "windowsVirtualKeyCode": 65,
            "modifiers": 2,  # Ctrl modifier
        })
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyUp",
            "key": "a", "code": "KeyA",
            "windowsVirtualKeyCode": 65,
        })
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyUp", **ctrl,
        })
        # Delete selection
        bs = _SPECIAL_KEY_MAP["DELETE"]
        self.session.send("Input.dispatchKeyEvent", {"type": "keyDown", **bs})
        self.session.send("Input.dispatchKeyEvent", {"type": "keyUp", **bs})

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _dispatch_char(self, char: str) -> None:
        """Dispatch keyDown + char + keyUp for a single printable character."""
        code = f"Key{char.upper()}" if char.isalpha() else ""
        key_code = ord(char.upper()) if char.isalpha() else ord(char)
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyDown",
            "key": char,
            "code": code,
            "text": char,
            "unmodifiedText": char,
            "windowsVirtualKeyCode": key_code,
        })
        self.session.send("Input.dispatchKeyEvent", {
            "type": "char",
            "key": char,
            "code": code,
            "text": char,
            "unmodifiedText": char,
            "windowsVirtualKeyCode": key_code,
        })
        self.session.send("Input.dispatchKeyEvent", {
            "type": "keyUp",
            "key": char,
            "code": code,
            "windowsVirtualKeyCode": key_code,
        })