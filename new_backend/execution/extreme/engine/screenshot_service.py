"""Screenshot helpers for the EXtreme native CDP engine.

Provides:
  - Full viewport capture
  - Full page (scrollable) capture
  - Element-level capture via clip coordinates
  - Base64 raw capture for embedding in reports
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from .cdp_client import CDPSession
from .dom_service import ElementHandle


class ScreenshotService:
    """Capture screenshots through the CDP Page domain."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    def capture(self, path: str | Path, *, full_page: bool = False) -> str:
        """Capture the current viewport (or full scrollable page) as PNG."""
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        params: dict[str, Any] = {"format": "png", "fromSurface": True}

        if full_page:
            # Use Layout.getLayoutMetrics to get full document dimensions
            try:
                metrics = self.session.send("Page.getLayoutMetrics")
                content_size = metrics.result.get("contentSize", {})
                width = content_size.get("width", 1920)
                height = content_size.get("height", 1080)
                params["clip"] = {
                    "x": 0, "y": 0,
                    "width": width, "height": height,
                    "scale": 1,
                }
                params["captureBeyondViewport"] = True
            except Exception:
                pass  # Fall back to viewport-only capture

        raw = self._do_capture(params)
        target_path.write_bytes(base64.b64decode(raw))
        return str(target_path)

    def capture_element(self, element: ElementHandle, path: str | Path) -> str:
        """Capture a screenshot of a single DOM element."""
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        box = element.get_bounding_box()
        if not box:
            # Fall back to full viewport
            return self.capture(path)

        params: dict[str, Any] = {
            "format": "png",
            "fromSurface": True,
            "clip": {
                "x": box["x"],
                "y": box["y"],
                "width": box["width"],
                "height": box["height"],
                "scale": 1,
            },
        }
        raw = self._do_capture(params)
        target_path.write_bytes(base64.b64decode(raw))
        return str(target_path)

    def capture_base64(self, *, full_page: bool = False) -> str:
        """Return the screenshot as a base64-encoded PNG string."""
        params: dict[str, Any] = {"format": "png", "fromSurface": True}
        if full_page:
            try:
                metrics = self.session.send("Page.getLayoutMetrics")
                content_size = metrics.result.get("contentSize", {})
                params["clip"] = {
                    "x": 0, "y": 0,
                    "width": content_size.get("width", 1920),
                    "height": content_size.get("height", 1080),
                    "scale": 1,
                }
                params["captureBeyondViewport"] = True
            except Exception:
                pass
        return self._do_capture(params)

    def _do_capture(self, params: dict[str, Any]) -> str:
        resp = self.session.send("Page.captureScreenshot", params)
        raw = resp.result.get("data")
        if not raw:
            raise RuntimeError("[EXTREME_NATIVE] Screenshot capture returned no image data")
        return raw