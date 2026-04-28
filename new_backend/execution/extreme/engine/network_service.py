"""Network helpers for the EXtreme native CDP engine."""

from __future__ import annotations

from .cdp_client import CDPSession


class NetworkService:
    """Thin wrapper for enabling network instrumentation."""

    def __init__(self, session: CDPSession) -> None:
        self.session = session

    def enable(self) -> None:
        self.session.send("Network.enable", {})