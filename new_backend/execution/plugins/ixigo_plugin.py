"""ixigo-specific action plugin."""

from __future__ import annotations

from .base_plugin import SiteActionPlugin
from .ixigo_actions import LEGACY_SELECT_ACTIONS, SITE_ACTION_PLUGINS


class IxigoPlugin(SiteActionPlugin):
    name = "ixigo"

    def get_city_input_selectors(self) -> list:
        return [
            "//input[contains(@placeholder,'From') or contains(@placeholder,'from')]",
            "//input[contains(@placeholder,'To') or contains(@placeholder,'to')]",
            "//input[contains(@placeholder,'City') or contains(@placeholder,'city')]",
            "//input[@type='text' and contains(@name,'from')]",
            "//input[@type='text' and contains(@name,'to')]",
            "//input[@type='text' and contains(@id,'from')]",
            "//input[@type='text' and contains(@id,'to')]",
        ]

    def get_count_control_xpaths(self) -> dict:
        return {
            "room": (
                "//p[contains(@data-testid,'room-increment')]",
                "//p[@data-testid='room-decrement']",
            ),
            "adult": (
                "//p[@data-testid='adult-increment']",
                "//p[contains(@data-testid,'adult-decrement')]",
            ),
            "children": (
                "//p[@data-testid='counter-increment-children']",
                "//p[@data-testid='counter-decrement-children']",
            ),
            "infant": (
                "//p[contains(@data-testid,'infant-increment')]",
                "//p[contains(@data-testid,'infant-decrement')]",
            ),
        }

    def get_bus_quick_date_skip_options(self) -> list:
        return ["false", "skip", "", "n/a", "0"]

    def get_bus_quick_date_execute_options(self) -> list:
        return ["true", "1"]

    def get_ui_labels(self) -> dict:
        return {
            "adults": "Adults",
            "children": "Children",
            "infants": "Infants",
            "rooms_and_guests": "Rooms & Guests",
            "bus_token": "bus",
        }

    def get_legacy_select_actions(self) -> set[str]:
        return set(LEGACY_SELECT_ACTIONS)

    def get_action_handlers(self) -> dict:
        return dict(SITE_ACTION_PLUGINS)
