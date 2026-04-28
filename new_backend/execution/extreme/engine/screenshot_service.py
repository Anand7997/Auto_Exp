"""Screenshot helpers for the EXtreme native CDP engine."""

from __future__ import annotations

import base64
from pathlib import Path

from .cdp_client import CDPSession


class ScreenshotService:
    """Capture screenshots through the Page domain."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    def capture(self, path: str | Path) -> str:
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        resp = self.session.send("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        raw = resp.result.get("data")
        if not raw:
            raise RuntimeError("[EXTREME_NATIVE] Screenshot capture returned no image data")
        target_path.write_bytes(base64.b64decode(raw))
        return str(target_path)