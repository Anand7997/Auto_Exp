"""Base plugin interface for site-specific action handling.

Create a subclass and register it in __init__.py to add support for a
new site without touching core executor code.
"""

from __future__ import annotations

from typing import Any, Callable


SiteActionHandler = Callable[..., Any]


class SiteActionPlugin:
    """No-op base plugin that returns empty defaults for site hooks."""

    name: str = "base"

    def get_city_input_selectors(self) -> list:
        """XPath selectors used to find city/origin/destination autocomplete inputs."""
        return []

    def get_count_control_xpaths(self) -> dict:
        """Map of count-type to (increment_xpath, decrement_xpath) tuples."""
        return {}

    def get_bus_quick_date_skip_options(self) -> list:
        """Values that mean 'skip this date step entirely'."""
        return []

    def get_bus_quick_date_execute_options(self) -> list:
        """Values that mean 'execute the date click'."""
        return []

    def get_ui_labels(self) -> dict:
        """Arbitrary UI text constants used by popup/counter handlers."""
        return {}

    def get_legacy_select_actions(self) -> set[str]:
        """Legacy action names that should normalize to CLICK_AND_SELECT."""
        return set()

    def get_action_handlers(self) -> dict[str, SiteActionHandler]:
        """Optional site-specific action handlers keyed by symbolic hook name."""
        return {}
