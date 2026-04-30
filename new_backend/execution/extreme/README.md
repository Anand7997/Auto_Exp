# EXtreme Package v2.0.0

EXtreme is the independent fourth executor for QA-talyst with its own
built-in browser engine (Chromium via Chrome DevTools Protocol).

## Design goals

- **Independent** — has its own browser binary management and CDP engine;
  no runtime dependency on Selenium, Playwright, or Cypress for Chromium.
- **AI-first** — planning, selector analysis, strategy selection, failure
  triage, and self-healing.
- **Observable** — real-time Cypress-like Live Execution Panel via SocketIO.
- **Extractable** — designed to be moved into a separate repo.

## Package structure

### Core
- `contracts.py` — normalized data models
- `strategy.py` — execution-mode strategy engine
- `selectors.py` — selector resolution + AI healing
- `ai_features.py` — AI and heuristic analysis
- `pipeline.py` — command pipeline (retry, screenshot-on-failure, live events)
- `executor.py` — `ExtremeExecutor` core + `ExtremeTestExecutor`
- `factory.py` — stable creation entrypoint
- `live_panel.py` — SocketIO broadcaster + journal for live UI panel

### Native engine (`engine/`)
- `browser_manager.py` — download, cache, launch Chromium/Firefox/WebKit
- `cdp_client.py` — WebSocket CDP client (sessions, events, evaluate)
- `dom_service.py` — querySelector, XPath, ElementHandle
- `input_service.py` — mouse clicks, keyboard, drag-and-drop, char-by-char typing
- `navigation_service.py` — Page.navigate, reload, back/forward
- `screenshot_service.py` — viewport, full-page, element-level captures
- `network_service.py` — request capture, route interception (Fetch domain)
- `wait_service.py` — selector polling, network-idle, JS expression waits

### Adapters (`adapters/`)
- `native.py` — **NativeExecutorAdapter** (primary — Chromium CDP)
- `playwright.py` — Playwright fallback (Firefox, WebKit)
- `selenium.py` — Selenium/Grid fallback
- `cypress.py` — Cypress in-browser fallback

### Frontend
- `src/components/ExtremeLivePanel.tsx` — Cypress-like left panel showing
  live step execution, API/network calls, errors, and timings.

## Current state

| Browser   | Native CDP | Playwright fallback | Status |
|-----------|:----------:|:-------------------:|--------|
| Chromium  | ✅          | —                   | Full   |
| Firefox   | ❌          | ✅                   | Fallback |
| WebKit    | ❌          | ✅                   | Fallback |

## Extraction hint

If you move EXtreme into a separate repo later, preserve:

1. `engine/` — the whole native engine sub-package
2. `adapters/native.py` — the primary adapter
3. `executor.py`, `pipeline.py`, `contracts.py`, `strategy.py`,
   `selectors.py`, `ai_features.py`, `live_panel.py`
4. `factory.py` — the creation entrypoint

Then replace any QA-talyst-specific imports with local equivalents.
