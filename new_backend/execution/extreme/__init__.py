"""
EXtreme Executor - Unified Browser Automation Engine

A hybrid executor that combines the best of Selenium, Playwright, and Cypress
with AI-powered optimization and self-healing capabilities.

Changelog:
  1.1.0 — Real adapter dispatch (Playwright/Selenium/Cypress), browser lifecycle,
           multi-candidate selector generation, AI healing, selector history DB
           persistence, command trace DB persistence, AI response caching,
           advanced failure triage, balanced-profile AUTO mode fix, page-title
           and click-navigation URL tracking fixes.
"""

from .contracts import (
    ExecutionMode,
    CommandEnvelope,
    CommandResult,
    SelectorInfo,
    ExecutionContext,
    FailureInfo,
)
from .executor import ExtremeExecutor, ExtremeTestExecutor
from .strategy import ExecutionStrategyEngine
from .selectors import SelectorHistorySnapshot, SelectorResolutionService
from .telemetry import ExtremeArtifact, ExtremeLifecycleEvent

# Persistence helpers (B1 / C2) — guarded import so missing DB deps don't crash
try:
    from .persistence import (
        flush_selector_history,
        load_selector_history,
        persist_command_trace,
        persist_command_trace_batch,
        fetch_command_trace,
    )
    _PERSISTENCE_AVAILABLE = True
except Exception:  # pragma: no cover
    _PERSISTENCE_AVAILABLE = False

__version__ = "2.0.0"
__all__ = [
    # Contracts
    "ExecutionMode",
    "CommandEnvelope",
    "CommandResult",
    "SelectorInfo",
    "ExecutionContext",
    "FailureInfo",
    # Executors
    "ExtremeExecutor",
    "ExtremeTestExecutor",
    # Strategy
    "ExecutionStrategyEngine",
    # Selectors
    "SelectorHistorySnapshot",
    "SelectorResolutionService",
    # Telemetry
    "ExtremeArtifact",
    "ExtremeLifecycleEvent",
    # Persistence (B1 / C2)
    "flush_selector_history",
    "load_selector_history",
    "persist_command_trace",
    "persist_command_trace_batch",
    "fetch_command_trace",
]
