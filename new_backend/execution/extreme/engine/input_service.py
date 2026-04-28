"""Input helpers for the EXtreme native CDP engine."""

from __future__ import annotations

from typing import Any

from .cdp_client import CDPSession
from .dom_service import ElementHandle


class InputService:
    """Mouse and keyboard helpers over CDP."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    def click(self, element: ElementHandle, *, button: str = "left", click_count: int = 1) -> None:
        element.scroll_into_view()
        point = element.get_center_point()
        if point is None:
            raise RuntimeError("[EXTREME_NATIVE] Unable to resolve click coordinates for element")

        x, y = point
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseMoved",
            "x": x,
            "y": y,
            "button": button,
            "clickCount": click_count,
        })
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mousePressed",
            "x": x,
            "y": y,
            "button": button,
            "clickCount": click_count,
        })
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseReleased",
            "x": x,
            "y": y,
            "button": button,
            "clickCount": click_count,
        })

    def hover(self, element: ElementHandle) -> None:
        element.scroll_into_view()
        point = element.get_center_point()
        if point is None:
            raise RuntimeError("[EXTREME_NATIVE] Unable to resolve hover coordinates for element")
        x, y = point
        self.session.send("Input.dispatchMouseEvent", {
            "type": "mouseMoved",
            "x": x,
            "y": y,
            "button": "none",
            "clickCount": 0,
        })

    def press_key(self, key: str) -> None:
        normalized = str(key or "Enter")
        key_map: dict[str, dict[str, Any]] = {
            "ENTER": {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13},
            "TAB": {"key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
            "ESCAPE": {"key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
            "BACKSPACE": {"key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8},
            "ARROWDOWN": {"key": "ArrowDown", "code": "ArrowDown", "windowsVirtualKeyCode": 40},
            "ARROWUP": {"key": "ArrowUp", "code": "ArrowUp", "windowsVirtualKeyCode": 38},
            "ARROWLEFT": {"key": "ArrowLeft", "code": "ArrowLeft", "windowsVirtualKeyCode": 37},
            "ARROWRIGHT": {"key": "ArrowRight", "code": "ArrowRight", "windowsVirtualKeyCode": 39},
        }
        payload = key_map.get(normalized.upper())
        if payload:
            self.session.send("Input.dispatchKeyEvent", {"type": "keyDown", **payload})
            self.session.send("Input.dispatchKeyEvent", {"type": "keyUp", **payload})
            return

        self.session.send("Input.insertText", {"text": normalized})