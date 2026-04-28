"""Extraction-friendly factory helpers for the EXtreme package."""

from __future__ import annotations

from typing import Any

from .executor import ExtremeTestExecutor


def create_extreme_executor(**kwargs: Any) -> ExtremeTestExecutor:
    """Create a standalone EXtreme executor instance.

    This small helper is intentionally simple so the package can be copied into a
    different project and given a stable construction entrypoint immediately.
    """

    return ExtremeTestExecutor(**kwargs)
