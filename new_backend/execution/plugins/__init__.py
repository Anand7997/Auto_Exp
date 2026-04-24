"""Site-action plugin registry with explicit runtime-only resolution."""

from __future__ import annotations

from .base_plugin import SiteActionPlugin
from .ixigo_plugin import IxigoPlugin


PLUGIN_REGISTRY: dict[str, type[SiteActionPlugin]] = {
    "ixigo": IxigoPlugin,
}


def _normalize_name(value: str | None) -> str:
    return str(value or "").strip().lower()


def resolve_site_plugin(
    project_name: str | None = None,
    explicit_site_plugin: str | None = None,
    project_id: int | None = None,
) -> str:
    """Use only an explicit override; otherwise keep execution generic."""
    explicit = _normalize_name(explicit_site_plugin)
    if explicit and explicit != "base":
        return explicit
    return "base"


def get_plugin(name: str | None) -> SiteActionPlugin:
    """Return an instantiated plugin for *name*, falling back to the base no-op plugin."""
    cls = PLUGIN_REGISTRY.get(_normalize_name(name), SiteActionPlugin)
    return cls()
