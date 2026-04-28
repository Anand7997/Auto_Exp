# EXtreme Package

EXtreme is the independent fourth executor package for QA-talyst.

## Design goals

- Stay separate from Selenium, Playwright, and Cypress runtime flows
- Provide AI-first planning, selector analysis, strategy selection, and failure reasoning
- Remain easy to extract into another project later

## Current package structure

- `contracts.py`: normalized EXtreme contracts
- `strategy.py`: execution-mode strategy engine
- `selectors.py`: shared selector resolution
- `ai_features.py`: AI and heuristic analysis helpers
- `pipeline.py`: internal EXtreme command pipeline
- `executor.py`: `ExtremeExecutor` core and `ExtremeTestExecutor`
- `factory.py`: stable creation entrypoint

## Current state

The package is currently:
- standalone
- reporting-compatible
- planning and analysis heavy
- runtime-lifecycle aware
- lazy-health-check safe
- partially native for Chromium via direct CDP

That means the full advanced binary direction is still in progress. Right now
EXtreme has a direct Chromium CDP runtime path, while Firefox and WebKit still
flow through the Playwright-backed protocol adapter until their native engines
are completed.

## Extraction hint

If you move EXtreme into a separate repo later, start by preserving:

1. `factory.py`
2. `executor.py`
3. `contracts.py`
4. `strategy.py`
5. `selectors.py`
6. `ai_features.py`
7. `pipeline.py`

Then replace any QA-talyst-specific imports with local equivalents.
