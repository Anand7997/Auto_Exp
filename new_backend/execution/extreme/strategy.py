"""EXtreme strategy engine scaffolding."""

from __future__ import annotations

from dataclasses import dataclass

from .contracts import CommandEnvelope, ExecutionMode, ExecutionStrategy
from .profiles import get_profile


@dataclass
class ExecutionStrategyEngine:
    """Heuristic-first mode selection engine for EXtreme.

    The initial version is intentionally conservative: it preserves the
    requested mode when explicit, and otherwise defaults to AUTO with a simple
    fallback order that can be refined in later steps.
    """

    profile_name: str = "balanced"

    def select_mode(self, command: CommandEnvelope) -> ExecutionStrategy:
        profile = get_profile(self.profile_name)
        requested = command.target_mode
        if requested != ExecutionMode.AUTO:
            return ExecutionStrategy(
                requested_mode=requested,
                selected_mode=requested,
                fallback_modes=tuple(
                    mode for mode in ExecutionMode if mode not in {requested, ExecutionMode.AUTO}
                ),
                reason=f"explicit_mode:{profile.name}",
                confidence=max(0.0, min(1.0, 1.0 + profile.base_confidence_bias)),
            )

        preferred = self._preferred_mode_for_command(command, preferred_mode=profile.preferred_mode)
        return ExecutionStrategy(
            requested_mode=ExecutionMode.AUTO,
            selected_mode=preferred,
            fallback_modes=self._fallback_order(preferred, profile.name),
            reason=f"profile:{profile.name}",
            confidence=max(0.0, min(1.0, 0.6 + profile.base_confidence_bias)),
        )

    def _preferred_mode_for_command(
        self,
        command: CommandEnvelope,
        *,
        preferred_mode: str,
    ) -> ExecutionMode:
        """Select the best concrete execution mode for a command.

        E1 FIX: When the profile preferred_mode is "auto" (e.g. the balanced
        profile), we must NOT blindly fall back to PROTOCOL.  Instead we apply
        operation-aware heuristics so that:
          • DOM-heavy verification → IN_BROWSER (Cypress)
          • Navigation / file I/O  → PROTOCOL   (Playwright)
          • Grid / remote / mobile → GRID        (Selenium)
          • Everything else        → PROTOCOL    (fastest default)
        """
        operation = str(command.operation or "").upper().strip()

        # Resolve the profile's concrete preferred mode (may be "auto")
        valid_concrete = {mode.value for mode in ExecutionMode if mode != ExecutionMode.AUTO}
        if preferred_mode in valid_concrete:
            preferred_enum = ExecutionMode(preferred_mode)
        else:
            # preferred_mode == "auto" — use operation-aware routing below
            preferred_enum = None  # type: ignore[assignment]

        # --- Operation-aware routing (applies for all profiles) ---

        # Grid-only operations
        if operation in {"GRID_RUN", "REMOTE_RUN", "MOBILE"}:
            return ExecutionMode.GRID

        # Force grid when profile explicitly requires it
        if preferred_enum == ExecutionMode.GRID:
            return ExecutionMode.GRID

        # All other operations — navigation, clicks, typing, verifications,
        # screenshots — are handled by the PROTOCOL adapter (native CDP or
        # Playwright).  We no longer route verify/get operations to IN_BROWSER
        # because the Cypress in_browser adapter is unavailable when the native
        # Chromium engine is active, which would cause silent simulation fallback.
        return ExecutionMode.PROTOCOL

    def _fallback_order(self, selected_mode: ExecutionMode, profile_name: str) -> tuple[ExecutionMode, ...]:
        orders = {
            "fast": (ExecutionMode.PROTOCOL, ExecutionMode.IN_BROWSER, ExecutionMode.GRID),
            "balanced": (ExecutionMode.PROTOCOL, ExecutionMode.IN_BROWSER, ExecutionMode.GRID),
            "reliable": (ExecutionMode.GRID, ExecutionMode.PROTOCOL, ExecutionMode.IN_BROWSER),
            "stealth": (ExecutionMode.IN_BROWSER, ExecutionMode.PROTOCOL, ExecutionMode.GRID),
            "distributed": (ExecutionMode.GRID, ExecutionMode.PROTOCOL, ExecutionMode.IN_BROWSER),
        }
        ordered = orders.get(profile_name, orders["balanced"])
        return tuple(mode for mode in ordered if mode != selected_mode)
