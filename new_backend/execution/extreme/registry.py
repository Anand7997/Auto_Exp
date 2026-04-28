"""Handler registry for EXtreme command operations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable
from typing import Any


ExtremeHandler = Callable[..., Any]
ExtremeHook = Callable[..., None]


@dataclass(frozen=True)
class ExtremeHandlerSpec:
    """Describes a registered EXtreme operation handler."""

    action_name: str
    handler: ExtremeHandler
    category: str = "general"
    description: str = ""
    requires_selector: bool = False
    tags: tuple[str, ...] = ()
    before_run: tuple[ExtremeHook, ...] = ()
    after_run: tuple[ExtremeHook, ...] = ()


@dataclass
class ExtremeHandlerRegistry:
    """Registry for EXtreme operation handlers."""

    _handlers: dict[str, ExtremeHandlerSpec] = field(default_factory=dict)

    def register(
        self,
        action_name: str,
        handler: ExtremeHandler,
        *,
        category: str = "general",
        description: str = "",
        requires_selector: bool = False,
        tags: tuple[str, ...] = (),
        before_run: tuple[ExtremeHook, ...] = (),
        after_run: tuple[ExtremeHook, ...] = (),
    ) -> None:
        """Register a handler spec for a normalized EXtreme action."""
        normalized = str(action_name or "").strip().upper()
        self._handlers[normalized] = ExtremeHandlerSpec(
            action_name=normalized,
            handler=handler,
            category=category,
            description=description,
            requires_selector=requires_selector,
            tags=tags,
            before_run=before_run,
            after_run=after_run,
        )

    def get(self, action_name: str) -> ExtremeHandlerSpec | None:
        """Return a registered handler spec if available."""
        return self._handlers.get(str(action_name or "").strip().upper())

    def has(self, action_name: str) -> bool:
        """Return whether a handler exists for the given action."""
        return str(action_name or "").strip().upper() in self._handlers

    def list_actions(self) -> list[str]:
        """Return registered action names in sorted order."""
        return sorted(self._handlers.keys())

    def list_specs(self) -> list[ExtremeHandlerSpec]:
        """Return all registered specs in action-name order."""
        return [self._handlers[action_name] for action_name in self.list_actions()]
