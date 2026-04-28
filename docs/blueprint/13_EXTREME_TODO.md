# EXtreme TODO List

> Ordered implementation checklist for the standalone EXtreme executor.

## Current Status

- Completed:
  - EXtreme roadmap document
  - Standalone `extreme` executor registration
  - EXtreme contracts, strategy, selectors, telemetry, and AI helpers
  - Internal command pipeline
  - Independent command runner
  - Strategy profiles (`fast`, `balanced`, `reliable`, `stealth`, `distributed`)
  - Plugin-style handler registry
  - Handler metadata and lifecycle hooks
  - Richer EXtreme-native artifact types and command lifecycle events
  - History-aware selector stability scoring and per-command confidence trends

- In progress:
  - Advanced AI failure analysis with fix suggestions tied to EXtreme step traces

## Ordered TODO

1. Add richer EXtreme-native artifact types and command lifecycle events.
2. Add history-aware selector stability scoring and per-command confidence trends.
3. Add advanced AI failure analysis with fix suggestions tied to EXtreme step traces.
4. Add EXtreme-native session serialization and replay-friendly runtime snapshots.
5. Add extraction cleanup so the package can be moved out of QA-talyst with minimal rewiring.
6. Add a native-engine roadmap layer for future binary/runtime implementation.

## Working Rule

Always take the next unchecked item only after:
- the current item is implemented
- the package compiles
- a small smoke test confirms behavior
