# QA-talyst Comprehensive Advancement Plan
### UI/UX · Backend · AI Workflow · Architecture

> **Stack:** React 18 + TypeScript + Vite · Tailwind CSS v3 + Radix UI (ShadCN) · Framer Motion · Recharts  
> Flask + Python + SQL Server · OpenAI GPT-5.4 + Anthropic Claude Sonnet 4 · Socket.IO
>
> **Core finding:** The codebase is architecturally mature but has three classes of gaps:
> 1. **Disconnected infrastructure** — workflow engine, memory manager, command palette, checkpoints all built but not wired to the UI
> 2. **UI/UX debt** — hardcoded data, missing loading states, placeholder buttons, inconsistent styling across 40+ components
> 3. **AI quality ceiling** — stateless calls, no RAG, no streaming (now fixed), no feedback loop

---

## Status Overview

| Phase | Category | Items | Status |
|-------|----------|-------|--------|
| Phase 1 | Quick Wins | 5 | ✅ Complete |
| Phase UI-A | Design System & Global UX | 8 | ✅ Complete |
| Phase UI-B | Dashboard-by-Dashboard Polish | 12 | ✅ Complete |
| Phase UI-C | Advanced UI Interactions | 6 | ✅ Complete |
| Phase 2 | High Impact (Backend + AI wiring) | 6 | ⏳ Pending |
| Phase 3 | Advanced AI | 5 | ⏳ Pending |
| Phase 4 | Architecture | 5 | ⏳ Pending |

---

---

# PHASE 1 — Quick Wins ✅ COMPLETE
> Delivered: 2026-05-08

---

### 1.1 Global Command Palette (Cmd+K / Ctrl+K) ✅
**Complexity:** S · **Impact:** High

- Created `src/components/CommandPalette.tsx` — full search across all 9 app sections with keyword matching
- Updated `src/components/MainDashboard.tsx` — global `keydown` listener, renders palette conditionally

**Verification:** Press `Ctrl+K` anywhere → palette opens → type section name → navigates instantly.

---

### 1.2 Anthropic Prompt Caching ✅
**Complexity:** S · **Impact:** High (80% cost reduction)

- `new_backend/ai/service.py` — `system` field changed to structured block with `cache_control: {type: ephemeral}`; added `anthropic-beta` header

**Verification:** Two identical BRD calls → second is ~60% faster; Anthropic dashboard shows cache hits.

---

### 1.3 DB Connection Pooling ✅
**Complexity:** S · **Impact:** High (50–200ms saved per request)

- `new_backend/common/db.py` — `_ConnectionPool` class with `queue.Queue(maxsize=10)`
- `new_backend/config.py` — `DB_POOL_SIZE` env var added

**Verification:** 10 concurrent requests → SQL Server connection count stays ≤ 10.

---

### 1.4 AI Streaming via Server-Sent Events ✅
**Complexity:** M · **Impact:** Very High (eliminates 15–45s blank spinner)

- `new_backend/ai/service.py` — `create_streaming_completion()` via `httpx.stream()`
- `new_backend/ai/routes.py` — `POST /api/ai/stream-generate` SSE endpoint
- `src/hooks/useAIStream.ts` *(new)* — React hook with `startStream()` / `reset()`
- `src/components/AIAssistPanel.tsx` — BRD tab now shows live "AI Output" panel with streaming tokens

**Verification:** Click "Generate Modules" → live scrolling output panel appears as AI generates.

---

### 1.5 WebSocket Execution Push ✅
**Complexity:** S · **Impact:** High

- `new_backend/execution/routes.py` — emits `execution_lab_update` on every run state change
- `src/components/TestExecutionDashboard.tsx` — subscribes to socket event; polling reduced from 15s to 60s fallback

**Verification:** Trigger test → dashboard updates within 1 second.

---

---

# PHASE UI-A — Design System & Global UX ✅ COMPLETE
> Delivered: 2026-05-08

---

### UI-A.1 Replace All Hard-coded Colors with CSS Variables ✅
**Complexity:** M · **Impact:** Very High (fixes dark mode, theming, consistency everywhere)

**Problem:** Multiple dashboards use hard-coded hex/Tailwind color values instead of the CSS variable design system. This breaks dark mode and makes global theming impossible.

**Found violations:**
- `src/components/PerformanceDashboard.tsx` lines ~75–79: `COLORS = { passed: '#22c55e', failed: '#ef4444', skipped: '#f97316' }`
- `src/components/ReportingDashboard.tsx`: `text-gray-900` instead of `text-foreground`
- `src/components/Dashboard.tsx` lines ~290–294: status indicator colors hardcoded green
- Several dashboards use `text-gray-600`, `bg-white`, `border-gray-200` that don't adapt to dark mode
- Recharts charts throughout use fixed hex color arrays

**Implementation:**
- Define semantic chart color variables in `src/index.css`:
  ```css
  @layer base {
    :root {
      --chart-success: 142 71% 45%;
      --chart-danger: 0 72% 50%;
      --chart-warning: 38 92% 50%;
      --chart-info: 199 89% 48%;
      --chart-neutral: 215 16% 47%;
    }
  }
  ```
- `src/components/PerformanceDashboard.tsx` — Replace `COLORS` object with `hsl(var(--chart-success))` etc.
- All dashboards using `text-gray-*` → replace with `text-foreground`, `text-muted-foreground`
- All dashboards using `bg-white` → replace with `bg-card` or `bg-background`
- All dashboards using `border-gray-*` → replace with `border-border`

**Files to change:**
- `src/index.css`
- `src/components/PerformanceDashboard.tsx`
- `src/components/ReportingDashboard.tsx`
- `src/components/Dashboard.tsx`
- `src/components/CoverageDashboard.tsx`
- `src/components/AnalyticsDashboard.tsx`

**Verification:** Toggle dark mode → every chart, card, and text element adapts correctly; no white boxes or invisible text.

---

### UI-A.2 Standardized Loading Skeleton System ✅
**Complexity:** M · **Impact:** Very High (eliminates blank flashes and jarring content jumps)

**Problem:** Loading states are completely inconsistent across the app:
- `PerformanceDashboard.tsx` — shows plain text "Loading..."
- `TestCaseDashboard.tsx` — has `isLoadingSteps` flag but no visible skeleton UI
- `CoverageDashboard.tsx` — has catch blocks with no loading UI shown
- `AutomationPlanningDashboard.tsx` — no loading state at all
- `TestResultsDashboard.tsx` — isMountedRef tracks unmount but no loader shown
- Many dashboards show a blank white area before data arrives

**Implementation:**
- `src/components/ui/skeleton.tsx` — already built; needs to be used consistently
- Create `src/components/DashboardSkeleton.tsx` *(new)* — reusable skeletons for common layouts:
  - `<MetricCardSkeleton />` — 4-column stat card row
  - `<TableSkeleton rows={8} />` — table with shimmer rows
  - `<ChartSkeleton height={300} />` — chart area placeholder
  - `<CardListSkeleton count={3} />` — stacked card list
- Apply in every dashboard's loading branch: `if (loading) return <DashboardSkeleton />`

**Files to change:**
- `src/components/DashboardSkeleton.tsx` *(new)*
- `src/components/PerformanceDashboard.tsx`
- `src/components/TestCaseDashboard.tsx`
- `src/components/CoverageDashboard.tsx`
- `src/components/AutomationPlanningDashboard.tsx`
- `src/components/TestResultsDashboard.tsx`
- `src/components/ReportingDashboard.tsx`
- `src/components/AnalyticsDashboard.tsx`

**Verification:** Slow network (DevTools → 3G) → every dashboard shows animated skeleton before data loads; no blank areas.

---

### UI-A.3 Standardized Empty State Components ✅
**Complexity:** S · **Impact:** High (professional feel; guides user to next action)

**Problem:** Empty states are inconsistent across dashboards:
- `PerformanceDashboard.tsx` — "No test performance data available" (plain text)
- Some dashboards show nothing at all when empty
- No empty state illustrations or call-to-action buttons
- No consistent messaging pattern

**Implementation:**
- `src/components/EmptyState.tsx` *(new)* — reusable component:
  ```tsx
  <EmptyState
    icon={TestTube}
    title="No test cases yet"
    description="Create your first test case to get started"
    action={{ label: "Create Test Case", onClick: () => {} }}
  />
  ```
- Apply to every zero-data branch in all dashboards

**Files to change:**
- `src/components/EmptyState.tsx` *(new)*
- All 8+ dashboard components

**Verification:** Navigate to a section with no data → clean illustration, descriptive message, and actionable button appear.

---

### UI-A.4 Remove Debug Artifacts & Placeholder Content ✅
**Complexity:** S · **Impact:** High (professionalism, security)

**Problem:** Production code contains debug artifacts and placeholder content that would be seen by end users:

- `src/components/Dashboard.tsx` lines ~260–269: "View Analytics" button disabled with `(Coming Soon)` label visible to users
- `src/components/Dashboard.tsx` lines ~290–294: System status shows hardcoded `{ Database: "Connected", Backend: "Running" }` — fake data
- `src/components/ReportingDashboard.tsx` lines ~63–69: `console.log` debug statements
- `src/components/ProfessionalSidebar.tsx` line ~342: Settings button renders but does nothing on click

**Implementation:**
- `Dashboard.tsx` — Remove `(Coming Soon)` text; either hide the button with a feature flag or link it to the Analytics tab
- `Dashboard.tsx` — Replace hardcoded system status with a `GET /api/health` call that returns real DB/backend status
- `ReportingDashboard.tsx` — Remove all `console.log` statements
- `ProfessionalSidebar.tsx` — Wire Settings button to open a `<Sheet>` panel (even if minimal: theme, font size, notification preferences)

**Files to change:**
- `src/components/Dashboard.tsx`
- `src/components/ReportingDashboard.tsx`
- `src/components/ProfessionalSidebar.tsx`

**Verification:** Open Dashboard → no "Coming Soon" visible; System Status shows real API data; browser console shows no debug logs; clicking Settings opens a panel.

---

### UI-A.5 Global Breadcrumb Navigation ✅
**Complexity:** S · **Impact:** High (orientation in deep hierarchies)

**Problem:** Users navigating into deep views (project → module → test case → test step) have no visual indicator of where they are. The `breadcrumb.tsx` ShadCN component is already built but never used.

**Implementation:**
- `src/components/BreadcrumbNav.tsx` *(new)* — renders current navigation path using the existing `Breadcrumb`, `BreadcrumbItem`, `BreadcrumbLink` components
- `src/pages/Index.tsx` — pass current view + context down to `BreadcrumbNav`; show it in the top bar below the header on all views except Home
- Example paths:
  - `Home > Automation Planning > Projects > IRCTC > Modules > Login > Test Cases`
  - `Home > AI > AI Workflow Generation`

**Files to change:**
- `src/components/BreadcrumbNav.tsx` *(new)*
- `src/pages/Index.tsx`

**Verification:** Navigate into a module → top bar shows `Home > Planning > {ProjectName} > {ModuleName}`; each crumb is clickable to navigate back.

---

### UI-A.6 Keyboard Shortcut Hints & Help Panel ✅
**Complexity:** S · **Impact:** Medium (discoverability of power features)

**Problem:** The app has keyboard shortcuts (Ctrl+K for command palette, `b` for sidebar toggle) but there is no way for users to discover them. No help panel exists.

**Implementation:**
- `src/components/KeyboardShortcutsPanel.tsx` *(new)* — `<Dialog>` listing all shortcuts in a clean table layout
- Trigger: `Shift+?` key combination globally (add to the existing `keydown` listener in `MainDashboard.tsx`)
- Show a `?` button in the bottom-right corner of the sidebar as a persistent trigger
- Show first-time hint: after login, show a dismissible toast: "Tip: Press Ctrl+K to navigate quickly"

**Files to change:**
- `src/components/KeyboardShortcutsPanel.tsx` *(new)*
- `src/components/MainDashboard.tsx`
- `src/components/ProfessionalSidebar.tsx`

**Verification:** Press `Shift+?` → shortcut panel opens with full list; first-time login → toast tip appears once.

---

### UI-A.7 Real-Time System Status in Header ✅
**Complexity:** S · **Impact:** Medium (trust/reliability signal)

**Problem:** `src/components/Dashboard.tsx` shows hardcoded `{ Database: "Connected", Backend: "Running" }` — this is fake data. Users have no way to know if the backend is actually healthy.

**Implementation:**
- Backend: `GET /api/health` already exists in `new_backend/common/routes.py` — ensure it returns `{ database: bool, backend: bool, ai_provider: bool }`
- `src/components/StatusIndicator.tsx` *(new)* — compact `●` dot with color (green/yellow/red) + label
- Mount in `src/pages/Index.tsx` header area: poll `GET /api/health` every 60 seconds
- Replace fake status in `Dashboard.tsx` with real `StatusIndicator` components

**Files to change:**
- `new_backend/common/routes.py`
- `src/components/StatusIndicator.tsx` *(new)*
- `src/components/Dashboard.tsx`
- `src/pages/Index.tsx`

**Verification:** Stop the database → status dot turns red within 60 seconds; tooltip shows "Database unreachable".

---

### UI-A.8 Consistent Toast / Notification System ✅
**Complexity:** S · **Impact:** Medium (user feedback clarity)

**Problem:** The app has **two** competing toast systems: `@radix-ui/react-toast` (via `use-toast.ts`) and `sonner` — both imported in `App.tsx`. Some components use one, some the other, creating inconsistent styling and potential duplicate messages.

**Implementation:**
- Standardize on **Sonner** (`sonner.tsx`) — it has better UX (position control, richer variants, promise toasts)
- `src/App.tsx` — remove the Radix `<Toaster />`, keep only `<Sonner />`
- Find all `useToast()` hook calls across the codebase and replace with `import { toast } from 'sonner'`
- Define standard call patterns:
  - Success: `toast.success("Test case saved")`
  - Error: `toast.error("Failed to save", { description: err.message })`
  - Loading: `toast.promise(promise, { loading: "Saving...", success: "Saved!", error: "Failed" })`

**Files to change:**
- `src/App.tsx`
- All components using `useToast()` (search: `from '@/hooks/use-toast'`)

**Verification:** Trigger any save/error action → single styled notification appears; no duplicate toasts from two systems.

---

---

# PHASE UI-B — Dashboard-by-Dashboard Polish ✅ COMPLETE
> Delivered: 2026-05-08

---

### UI-B.1 Login / Signup — Password Strength & Recovery Flow
**Complexity:** S · **Impact:** High (first impression)

**Problem:**
- No password strength meter during signup
- No "Forgot Password" link or recovery flow
- No "Remember Me" option
- Hardcoded auto-switch to signup when user not found (`Login.tsx` ~lines 87–96)

**Implementation:**
- `src/components/Login.tsx` — Add password strength bar below password input during signup:
  - Weak / Fair / Strong / Very Strong, color-coded (red → yellow → green)
  - Simple regex scoring: length ≥ 8, has uppercase, has number, has symbol
- Add "Forgot Password?" link under password field → shows email input modal + `POST /api/auth/reset-request` (new endpoint)
- Add "Remember me" checkbox that extends refresh token TTL from 7 to 30 days
- Remove hardcoded auto-signup behavior — show proper error "Account not found. Did you mean to sign up?"

**Files to change:**
- `src/components/Login.tsx`
- `new_backend/auth/routes.py` *(add password reset request endpoint)*

**Verification:** Signup with weak password → strength bar shows red "Weak"; type `P@ssw0rd!` → bar shows green "Very Strong"; click "Forgot Password" → modal appears.

---

### UI-B.2 Sidebar — Settings Panel, Notification Badges & Favorites
**Complexity:** M · **Impact:** High (most-used UI element)

**Problem:**
- Settings button renders but does nothing
- No notification badges for pending items (pending user approvals, queued tests)
- No way to pin/favorite sections
- Section count overwhelming (8 main sections, not all equally used)

**Implementation:**
- `src/components/SettingsPanel.tsx` *(new)* — `<Sheet>` slide-out with:
  - Theme selector (Light / Dark / System — already available via `next-themes`)
  - Compact sidebar toggle
  - Default landing section picker
- Wire to Settings button in `ProfessionalSidebar.tsx`
- Add badge counts from API:
  - AUTH section: pending user approval count from `GET /api/users?status=Pending`
  - Test Lab: queued test count from `GET /api/execution/lab/queued-testcases`
- Add star icon on section hover → pins section to top of list (stored in `localStorage`)

**Files to change:**
- `src/components/SettingsPanel.tsx` *(new)*
- `src/components/ProfessionalSidebar.tsx`

**Verification:** Click Settings → panel slides out with theme/preferences; AUTH badge shows "3" when 3 users are pending; star a section → it moves to top.

---

### UI-B.3 Performance Dashboard — Interactive Charts + Export
**Complexity:** M · **Impact:** High (most-viewed reporting screen)

**Problem:**
- Hard-coded COLORS object (`#22c55e`, `#ef4444`) breaks dark mode
- Charts have no interactive drill-down
- No export button (no way to share with management)
- No date range filter
- No trend arrows on metric cards
- No refresh button

**Implementation:**
- Replace `COLORS` with CSS variable references
- Add date range picker (use existing `calendar.tsx`) to filter results
- Add `onClick` to `<Bar>` and `<Cell>` — opens `<Sheet>` with filtered test list for that status/date
- Add "Export" button → downloads CSV of visible data via `Blob` URL
- Add trend arrows on metric cards: compare current period vs previous period; show ↑ or ↓ with % change
- Add refresh icon button that re-fetches data

**Files to change:**
- `src/components/PerformanceDashboard.tsx`

**Verification:** Click a bar → sheet shows filtered tests; click Export → CSV downloads; dark mode → all chart colors adapt correctly.

---

### UI-B.4 Test Case Dashboard — Search, Bulk Actions & Step Count
**Complexity:** M · **Impact:** High (most-used editing screen)

**Problem:**
- No search/filter for test cases in the grid
- No bulk select/delete functionality
- No visible step count per test case card
- No sorting by name / priority / date
- Multiple overlapping modal states (`selectedTestCase` vs `viewingTestCase`)
- No pagination for large lists

**Implementation:**
- Add search input at top of test case grid — client-side filter by name/description
- Add sort dropdown: Name A→Z, Priority High→Low, Date Created
- Show step count badge on each card: `12 steps`
- Add select checkboxes on hover; show bulk action bar when any are selected: Delete (n), Move to Module
- Add pagination: 20 per page with prev/next buttons
- Consolidate modal state into a single `modalMode: 'view' | 'edit' | 'create' | null`

**Files to change:**
- `src/components/TestCaseDashboard.tsx`

**Verification:** Type in search box → list filters instantly; select 3 cards → bulk action bar appears; each card shows step count badge.

---

### UI-B.5 Test Results Dashboard — Step Timeline & Video Link
**Complexity:** M · **Impact:** High (post-execution analysis)

**Problem:**
- Test results show steps in a table but there's no visual timeline of pass/fail sequence
- No link to recorded execution video (VNC recording exists in backend)
- No filtering by status (show only failed steps)
- Allure report button exists but its status is unclear to users

**Implementation:**
- Add visual step timeline: horizontal bar of colored dots (green/red/yellow) — each clickable to scroll to that step's detail row
- Add "Show only failures" toggle that filters the step table
- Add "Watch Recording" button if `recorded_video_url` is present in the execution result
- Improve Allure button: show status badge (Available / Generating / Not Available) with loading spinner when generating

**Files to change:**
- `src/components/TestResultsDashboard.tsx`

**Verification:** Run a test with some failures → step timeline shows red dots at failed positions; click "Show only failures" → only 3 failed rows remain visible.

---

### UI-B.6 Analytics Dashboard — Drill-Down Sheets & Trend Comparison
**Complexity:** S · **Impact:** Medium

**Problem:** Charts are static — clicking does nothing. No period comparison (this week vs last week).

**Implementation:**
- Add `onClick` to all `<Bar>` and `<Line>` chart elements → open `<Sheet>` with filtered test list for that date/suite
- Add "Compare to previous period" toggle — renders a second line series on trend charts
- Add `GET /api/results/filtered?date=&suite=` endpoint to `new_backend/reporting/routes.py`

**Files to change:**
- `src/components/AnalyticsDashboard.tsx`
- `new_backend/reporting/routes.py`

**Verification:** Click failure bar → drawer shows test names that failed that day; toggle comparison → previous period line appears on chart.

---

### UI-B.7 Coverage Dashboard — Real Flaky Detection UI
**Complexity:** M · **Impact:** High

**Problem:** Coverage dashboard loads flaky tests and failure clusters but the loading state and empty states are missing. The visualization for flaky tests is unclear.

**Implementation:**
- Add `<TableSkeleton>` while loading
- Flaky tests section: show each flaky test as a card with a mini sparkline of last 10 run results (pass/fail dots)
- Failure clusters section: visual grouping with cluster count badge
- Add `<EmptyState>` for each section when no data

**Files to change:**
- `src/components/CoverageDashboard.tsx`

**Verification:** No data → empty state shown per section; with data → flaky test shows 10-run sparkline history.

---

### UI-B.8 Reporting Dashboard — Remove Debug Logs & Add Filters
**Complexity:** S · **Impact:** Medium

**Problem:**
- `console.log` debug statements in production code (lines ~63–69)
- No date filter or search on the executions list
- Execution grouping by `testcase_name` can produce duplicate keys

**Implementation:**
- Remove all `console.log` statements
- Fix execution key to use `testcase_name + execution_id` instead of just `testcase_name`
- Add date range filter at top (last 7 / 30 / 90 days)
- Add search by test case name

**Files to change:**
- `src/components/ReportingDashboard.tsx`

**Verification:** Browser console shows no debug output; date filter changes visible results.

---

### UI-B.9 Dashboard (Auth/Welcome) — Real System Status
**Complexity:** S · **Impact:** Medium

**Problem:** System status section shows hardcoded fake green indicators. Analytics button is disabled with visible "(Coming Soon)" text.

**Implementation:**
- Replace `systemStatuses` hardcoded array with live data from `GET /api/health` (see UI-A.7)
- Remove `(Coming Soon)` button — either hide or link to the Analytics section in `MainDashboard`
- Wire "Quick Actions" buttons to actual navigation (some appear non-functional)

**Files to change:**
- `src/components/Dashboard.tsx`

**Verification:** Stop Flask → Database status dot turns red; click Analytics quick action → navigates to Reporting tab.

---

### UI-B.10 Requirements Analysis Dashboard — Progress Indicator
**Complexity:** S · **Impact:** Medium

**Problem:** BRD analysis runs for 30–60 seconds. The progress indicator uses a `setInterval` that fakes log-based progress estimates — it's disconnected from reality. Users see "22%" and wonder if anything is happening.

**Implementation:**
- Replace fake progress estimate with real streaming progress using the `useAIStream` hook from Phase 1.4
- Show animated pipeline stages: Uploading → Parsing → Analyzing → Generating → Complete
- Each stage animates with a spinning icon and a checkmark when done

**Files to change:**
- `src/components/RequirementsAnalysisDashboard.tsx`

**Verification:** Upload BRD → see 5 pipeline stages animate one by one; no fake % counter.

---

### UI-B.11 Maintenance Dashboard — Real Metrics + Webhook Config Tab
**Complexity:** S · **Impact:** Medium

**Problem:** Maintenance dashboard auto-refreshes system metrics every 30 seconds via `setInterval` but Socket.IO is already available. Settings/webhook configuration has no UI.

**Implementation:**
- Replace 30-second `setInterval` with Socket.IO subscription to `system_metrics_update` event (emit from a background monitor thread)
- Add "Webhooks" tab for Phase 4.4 webhook configuration (URL, events, secret)
- Add "API Keys" tab showing configured AI provider status (masked key, model used, last successful call time)

**Files to change:**
- `src/components/MaintenanceDashboard.tsx`
- `new_backend/system_monitor.py` *(add socketio emit)*

**Verification:** System metrics update in real time without polling; Webhooks tab shows endpoint configuration UI.

---

### UI-B.12 User Management — Bulk Approve & Inline Role Edit
**Complexity:** S · **Impact:** High (admin daily task)

**Problem:** User approval is done one at a time. Admins dealing with 20 pending users must click Approve 20 times individually. Role assignment requires a modal.

**Implementation:**
- `src/components/UserManagement.tsx` — Add checkboxes to pending user rows; show "Approve Selected" bulk action button
- Replace role selection modal with an inline `<Select>` dropdown in the user row (edit in place)
- Add user count badge on the AUTH sidebar section (from UI-B.2)

**Files to change:**
- `src/components/UserManagement.tsx`

**Verification:** Select 5 pending users → click "Approve All (5)" → all approved in one request; role dropdown updates inline without modal.

---

---

# PHASE UI-C — Advanced UI Interactions ✅ COMPLETE
> Delivered: 2026-05-08

---

### UI-C.1 Drag-and-Drop Test Steps with Inline AI Suggestions
**Complexity:** M · **Impact:** Very High

**Problem:** Test step reordering uses up/down arrow buttons — painful for 20+ step tests. Framer Motion's `Reorder` component is already installed; zero new dependencies.

**Implementation:**
- `src/components/TestStepsGrid.tsx` — Wrap list with `<Reorder.Group axis="y">` from `framer-motion`; add drag handle icon on each row
- Add "Suggest next step" button at the bottom of the list; calls `POST /api/ai/suggest-next-step` with surrounding context
- `new_backend/ai/ai_authoring_routes.py` — new endpoint using 3 prior steps as context

**Files to change:**
- `src/components/TestStepsGrid.tsx`
- `new_backend/ai/ai_authoring_routes.py`

**Verification:** Drag step 3 to position 7 → order persists on save; click "Suggest" → relevant step appears inline.

---

### UI-C.2 Test Case History / Diff View (Audit Trail UI)
**Complexity:** M · **Impact:** High (enterprise compliance)

**Problem:** No recovery path when test steps are changed incorrectly. No way to see what changed or who changed it.

**Implementation:**
- `new_backend/common/db.py` — Add `AuditLog` table: `(entity_type, entity_id, field_changed, old_value, new_value, changed_by, changed_at)`
- `new_backend/runtime.py` — Write audit rows on every test case / test step update
- Add `GET /api/testcases/<id>/history` endpoint
- `src/components/TestCaseDashboard.tsx` — Add "History" tab rendering a timeline with old/new value diff display (highlight changed words using simple string diff)

**Files to change:**
- `new_backend/common/db.py`
- `new_backend/runtime.py`
- `src/components/TestCaseDashboard.tsx`

**Verification:** Edit a step → History tab shows timestamped entry with old/new values highlighted.

---

### UI-C.3 AI Conversation Panel (Persistent Chat per Test Case)
**Complexity:** M · **Impact:** High

**Problem:** Every AI interaction is stateless. Users re-explain context on every new form submit. `MemoryManager` already has `add_to_conversation()` and `get_conversation_history()` built — just never exposed.

**Implementation:**
- `new_backend/ai/routes.py` — `POST /api/ai/chat` stores/retrieves history from `MemoryManager` keyed by `user_email + testcase_id`
- `new_backend/ai/service.py` — extend `create_chat_completion` to accept prior `messages: list[dict]`
- `src/components/AIAssistPanel.tsx` — add "Chat" tab with scrollable message list, input box, using streaming from Phase 1.4

**Files to change:**
- `new_backend/ai/routes.py`
- `new_backend/ai/service.py`
- `src/components/AIAssistPanel.tsx`

**Verification:** Ask AI "generate a login test" → follow up "now add a forgot password step" → AI references the prior test case correctly.

---

### UI-C.4 Live Workflow Orchestration Canvas
**Complexity:** M · **Impact:** Very High

**Problem:** `OrchestrationCanvas.tsx` renders a hardcoded static DAG. The real backend workflow engine (16 node types, parallel execution, checkpoints) is never called from the UI.

**Implementation:**
- `src/services/aiWorkflowService.ts` — add `executeWorkflowTemplate()` and `getWorkflowExecution(id)`
- `src/components/ai-workflow/OrchestrationCanvas.tsx` — accept live `executionId`; subscribe to `workflow_node_update` socket events; animate nodes through `idle → running → done / error` states
- `new_backend/ai/workflow_engine/routes.py` — emit `socketio.emit("workflow_node_update", ...)` in engine event callbacks
- `new_backend/ai/workflow_engine/factory.py` — wire socketio emit as `event_callback`

**Files to change:**
- `src/services/aiWorkflowService.ts`
- `src/components/ai-workflow/OrchestrationCanvas.tsx`
- `new_backend/ai/workflow_engine/routes.py`
- `new_backend/ai/workflow_engine/factory.py`

**Verification:** Click Run Workflow → canvas nodes pulse and change color as engine executes; completed nodes show output on click.

---

### UI-C.5 Human-in-the-Loop Checkpoint Dialog
**Complexity:** M · **Impact:** High

**Problem:** `CheckpointManager` has a `notification_callback` that receives `None` — workflows requiring human approval are permanently paused. Users never hear about pending checkpoints.

**Implementation:**
- `new_backend/ai/workflow_engine/factory.py` — pass `lambda cp: socketio.emit("checkpoint_pending", cp.to_dict())` as `notification_callback`
- `src/components/AIWorkflowGeneration.tsx` — `socket.on("checkpoint_pending", ...)` shows a `<Dialog>` with checkpoint details; Approve/Reject buttons call `POST /api/workflows/checkpoints/<id>/decide`
- Show a persistent badge in the AI nav section when checkpoints are pending

**Files to change:**
- `new_backend/ai/workflow_engine/factory.py`
- `src/components/AIWorkflowGeneration.tsx`

**Verification:** Workflow hits `HUMAN_REVIEW` node → browser dialog appears automatically; click Approve → workflow resumes.

---

### UI-C.6 Smart Page Object Mapper — Visual XPath Inspector
**Complexity:** L · **Impact:** High

**Problem:** Page objects are added by manually typing XPaths. The browser extension sends XPaths but the UI for reviewing and mapping them in `MapExtensionController.tsx` is complex and shows raw data without visual context.

**Implementation:**
- `src/components/MapExtensionController.tsx` — Add a side-by-side view: left panel shows incoming XPath list from extension; right panel shows the page objects catalog
- Add color-coded confidence badges next to each incoming XPath: High / Medium / Low (based on XPath complexity)
- Add one-click "Accept all high-confidence" button
- Show XPath type tag: `data-testid`, `class`, `text`, `xpath-complex`

**Files to change:**
- `src/components/MapExtensionController.tsx`

**Verification:** Browser extension sends 10 XPaths → left panel shows all with confidence badges; click "Accept High Confidence" → 7 are added to catalog instantly.

---

---

# PHASE 2 — High Impact (Backend + AI Wiring)
> **Timeline:** 3–5 weeks

---

### 2.1 Background Task Queue for AI Operations (Redis + RQ)
**Complexity:** L · **Impact:** High

**Problem:** BRD file parsing blocks Flask worker threads for 30–120 seconds, freezing the app for all concurrent users.

**Implementation:**
- `new_backend/requirements.txt` — Add `rq==1.16.2`, `redis==5.0.8`
- `new_backend/extensions.py` — Initialize `rq.Queue` alongside `SocketIO`
- `new_backend/ai/routes.py` — BRD generation returns `{"task_id": "..."}` immediately; job enqueued
- Add `GET /api/tasks/<task_id>/status` endpoint
- `src/services/aiWorkflowService.ts` — handle `task_id` via `task_complete` Socket.IO event

**Verification:** Upload large BRD → API returns instantly; app stays responsive; notification arrives on completion.

---

### 2.2 Test Case Edit Audit Trail (backend)
**Complexity:** M · **Impact:** High

*(Frontend implementation in UI-C.2 above — this covers the backend half)*

- `new_backend/common/db.py` — Create `AuditLog` table
- `new_backend/runtime.py` — Write audit rows on all test case/step mutations
- Add `GET /api/testcases/<id>/history` endpoint

---

### 2.3 Analytics Drill-Down Endpoint
**Complexity:** S · **Impact:** Medium

*(Frontend in UI-B.6 — backend half)*

- `new_backend/reporting/routes.py` — Add `GET /api/results/filtered?date=&suite=&status=`

---

### 2.4 AI Conversation Memory API
**Complexity:** S · **Impact:** High

*(Frontend in UI-C.3 — backend half)*

- `new_backend/ai/routes.py` — `POST /api/ai/chat` with conversation history management
- `new_backend/ai/service.py` — multi-turn message support

---

### 2.5 Workflow Engine WebSocket Events
**Complexity:** M · **Impact:** Very High

*(Frontend in UI-C.4 — backend half)*

- `new_backend/ai/workflow_engine/factory.py` — wire socketio as event_callback
- `new_backend/ai/workflow_engine/routes.py` — emit node update events

---

### 2.6 Webhook / External Integration System
**Complexity:** L · **Impact:** High

**Problem:** Zero integration with Slack, Jira, or Teams. Enterprise teams require external notifications.

**Implementation:**
- `new_backend/webhooks/` *(new module)* — `models.py`, `service.py` (dispatch + HMAC signing), `routes.py` (CRUD)
- `new_backend/runtime.py` — call `webhook_service.dispatch("test_completed", ...)` after execution
- `src/components/MaintenanceDashboard.tsx` — Webhooks tab (already planned in UI-B.11)

**Verification:** Configure webhook URL → run test → webhook fires with signed payload within 2 seconds.

---

---

# PHASE 3 — Advanced AI
> **Timeline:** 5–8 weeks

---

### 3.1 Real RAG with FAISS Vector Search
**Complexity:** L · **Impact:** Very High

**Problem:** Entire page object catalog injected into every prompt regardless of relevance.

**Implementation:**
- `new_backend/ai/vector_store.py` *(new)* — FAISS flat index + `sentence-transformers` local embeddings
- `new_backend/ai/ai_authoring_service.py` — replace `_build_page_object_catalog()` with `vector_store.search(prompt, k=10)`
- `new_backend/ai/workflow_engine/memory/manager.py` — replace `_keyword_search` with FAISS lookup
- `new_backend/ai/requirements.txt` — add `faiss-cpu==1.7.4`, `sentence-transformers==2.7.0`
- Auto-embed page objects on save via `new_backend/runtime.py`

**Verification:** Step generation with 50+ objects → only 10 most relevant appear in prompt; quality improves measurably.

---

### 3.2 AI Feedback Loop — Healed Locators to Knowledge Graph
**Complexity:** M · **Impact:** High

**Problem:** Every locator healing call hits the AI even if the same XPath was healed minutes ago.

**Implementation:**
- `new_backend/ai/service.py` — after healing, write `broken→healed` edge to `KnowledgeGraph`
- `new_backend/ai/ai_authoring_service.py` — check knowledge graph before calling AI
- `new_backend/ai/workflow_engine/factory.py` — expose `memory_manager` singleton

**Verification:** Heal locator → heal same locator → second call < 10ms (cache hit, no AI request).

---

### 3.3 Multi-Model Consensus for BRD Generation
**Complexity:** M · **Impact:** High

**Problem:** Single-model generation can hallucinate requirements. Consensus template already exists in `qa_workflows.py` but is never triggered from the UI.

**Implementation:**
- `new_backend/ai/routes.py` — `use_consensus: bool` param on BRD endpoint
- `new_backend/ai/workflow_engine/templates/qa_workflows.py` — `create_multi_model_brd_workflow()` wrapper
- `src/components/ai-workflow/ConfigurationPanel.tsx` — "Use consensus mode" toggle

**Verification:** Enable consensus → two AI calls in parallel in logs; result shows merged output from GPT and Claude.

---

### 3.4 OpenAPI Schema + Auto-Generated TypeScript Types
**Complexity:** L · **Impact:** High

**Problem:** Frontend types drift from backend shapes; every API change needs two edits.

**Implementation:**
- `new_backend/requirements.txt` — add `flask-openapi3==3.1.0`
- `new_backend/app_factory.py` — switch to `OpenAPI` class; add Pydantic models to top 20 endpoints
- `package.json` — add `"generate-types"` script
- `src/types/api.generated.ts` — auto-generated types

**Verification:** Rename a backend field → `npm run generate-types` → TypeScript immediately surfaces all affected callers.

---

### 3.5 LLM-Based Workflow Router
**Complexity:** M · **Impact:** Medium

**Problem:** `classify_domain()` in `router.py` uses keyword lists; misclassifies ambiguous natural language.

**Implementation:**
- `new_backend/ai/workflow_engine/routing/router.py` — replace `classify_domain()` with fast LLM call (2s timeout, keyword fallback)

**Verification:** "this element isn't working" → classified as `qa_testing`, not `general`.

---

---

# PHASE 4 — Architecture
> **Timeline:** 8–12 weeks

---

### 4.1 Tailwind CSS v3 → v4 Migration
**Complexity:** M · **Impact:** Medium (5–10x faster builds)

- Run `npx @tailwindcss/upgrade`
- `tailwind.config.ts` → obsolete; tokens move to CSS `@theme` in `src/index.css`
- `postcss.config.js` → `@tailwindcss/postcss`
- **Risk:** Custom glassmorphism/neon tokens need manual porting

**Verification:** Cold build drops from ~4s to ~400ms; all visual effects identical.

---

### 4.2 Persistent Memory and Learning Storage
**Complexity:** M · **Impact:** High

**Problem:** `AdaptiveLearningEngine` and `MemoryManager` lose all state on Flask restart. `maintenance.db` SQLite already exists.

**Implementation:**
- `new_backend/ai/workflow_engine/memory/manager.py` — `load_from_db()` / `persist_to_db()`
- `new_backend/ai/workflow_engine/learning/adaptive_engine.py` — same for `execution_history`
- `new_backend/ai/workflow_engine/factory.py` — load on startup, `atexit` save

**Verification:** Heal locator → restart Flask → same locator healed again → cache hit (remembered across restart).

---

### 4.3 WebSocket Checkpoint Notifications
**Complexity:** M · **Impact:** High

*(Covered in UI-C.5 — this is the backend half)*

- `new_backend/ai/workflow_engine/factory.py` — wire `socketio.emit` as `notification_callback`

---

### 4.4 Webhook System
**Complexity:** L · **Impact:** High

*(Covered in Phase 2.6)*

---

### 4.5 Self-Testing Infrastructure
**Complexity:** L · **Impact:** High

**Problem:** A testing tool with no automated tests of itself.

**Implementation:**
- `cypress_runtime_project/cypress/e2e/` — auth, test-case-crud, ai-generation, execution-trigger specs
- `package.json` — add `vitest`
- `src/services/aiWorkflowService.test.ts` *(new)* — unit tests
- `new_backend/tests/` — pytest for AI service, WorkflowEngine, MemoryManager

**Verification:** `npm test` passes; `npx cypress run` passes all E2E specs.

---

---

## Complete Prioritized Implementation Order

| # | Item | Category | Effort | Impact | Dependencies |
|---|------|----------|--------|--------|--------------|
| ✅ 1.1 | Command Palette | UX | S | High | — |
| ✅ 1.2 | Anthropic Caching | AI | S | High | — |
| ✅ 1.3 | DB Connection Pool | Backend | S | High | — |
| ✅ 1.4 | AI Streaming SSE | AI + UX | M | Very High | — |
| ✅ 1.5 | WebSocket Execution Push | Backend + UX | S | High | — |
| UI-A.1 | Replace Hard-coded Colors | Design | M | Very High | — |
| UI-A.2 | Loading Skeleton System | UX | M | Very High | — |
| UI-A.3 | Empty State Components | UX | S | High | UI-A.2 |
| UI-A.4 | Remove Debug / Placeholders | UX | S | High | — |
| UI-A.5 | Breadcrumb Navigation | UX | S | High | — |
| UI-A.6 | Keyboard Shortcuts Panel | UX | S | Medium | 1.1 |
| UI-A.7 | Real System Status | UX | S | Medium | — |
| UI-A.8 | Consolidate Toast System | UX | S | Medium | — |
| UI-B.1 | Login Password Strength | UX | S | High | — |
| UI-B.2 | Sidebar Settings & Badges | UX | M | High | — |
| UI-B.3 | Performance Dashboard Polish | UX | M | High | UI-A.1 |
| UI-B.4 | Test Case Search & Bulk | UX | M | High | — |
| UI-B.5 | Test Results Timeline | UX | M | High | — |
| UI-B.6 | Analytics Drill-Down | UX | S | Medium | 2.3 |
| UI-B.7 | Coverage Flaky Sparklines | UX | M | High | UI-A.2 |
| UI-B.8 | Reporting Debug Cleanup | UX | S | Medium | — |
| UI-B.9 | Dashboard Real Status | UX | S | Medium | UI-A.7 |
| UI-B.10 | Requirements Pipeline UI | UX | S | Medium | 1.4 |
| UI-B.11 | Maintenance Socket + Tabs | UX | S | Medium | — |
| UI-B.12 | Bulk User Approve | UX | S | High | — |
| UI-C.1 | Drag-Drop Test Steps | UX | M | Very High | — |
| UI-C.2 | History / Diff View | UX | M | High | 2.2 |
| UI-C.3 | AI Chat Panel | UX + AI | M | High | 1.4, 2.4 |
| UI-C.4 | Live Workflow Canvas | UX + AI | M | Very High | 2.5 |
| UI-C.5 | Checkpoint Dialog | UX + AI | M | High | — |
| UI-C.6 | XPath Inspector | UX | L | High | — |
| 2.1 | Background Task Queue | Backend | L | High | 1.5 |
| 2.2 | Audit Trail (backend) | Backend | M | High | — |
| 2.3 | Filtered Results API | Backend | S | Medium | — |
| 2.4 | Chat Memory API | Backend | S | High | — |
| 2.5 | Workflow WS Events | Backend | M | Very High | — |
| 2.6 | Webhook System | Backend | L | High | — |
| 3.1 | FAISS RAG | AI | L | Very High | — |
| 3.2 | Locator Feedback Loop | AI | M | High | 3.1 |
| 3.3 | Multi-Model Consensus | AI | M | High | 2.5 |
| 3.4 | OpenAPI Types | DX | L | High | — |
| 3.5 | LLM Router | AI | M | Medium | — |
| 4.1 | Tailwind v4 | DX | M | Medium | — |
| 4.2 | Persistent Memory | AI | M | High | 3.1 |
| 4.3 | WS Checkpoints | Backend | M | High | — |
| 4.4 | Webhook System | Backend | L | High | — |
| 4.5 | Self-Testing | QA | L | High | — |

---

## All Files Affected

| File | Phases |
|------|--------|
| `src/index.css` | UI-A.1, 4.1 |
| `src/components/Dashboard.tsx` | UI-A.4, UI-A.7, UI-B.9 |
| `src/components/Login.tsx` | UI-B.1 |
| `src/components/ProfessionalSidebar.tsx` | UI-A.4, UI-A.6, UI-B.2 |
| `src/components/MainDashboard.tsx` | 1.1, UI-A.5, UI-A.6 |
| `src/components/PerformanceDashboard.tsx` | UI-A.1, UI-A.2, UI-B.3 |
| `src/components/TestCaseDashboard.tsx` | UI-A.2, UI-B.4, UI-C.2 |
| `src/components/TestResultsDashboard.tsx` | UI-A.2, UI-B.5, 1.5 |
| `src/components/AnalyticsDashboard.tsx` | UI-A.1, UI-A.2, UI-B.6 |
| `src/components/CoverageDashboard.tsx` | UI-A.1, UI-A.2, UI-B.7 |
| `src/components/ReportingDashboard.tsx` | UI-A.1, UI-A.2, UI-B.8 |
| `src/components/AutomationPlanningDashboard.tsx` | UI-A.2, UI-A.3 |
| `src/components/RequirementsAnalysisDashboard.tsx` | UI-B.10 |
| `src/components/MaintenanceDashboard.tsx` | UI-B.11, 2.6 |
| `src/components/UserManagement.tsx` | UI-B.12 |
| `src/components/TestStepsGrid.tsx` | UI-C.1 |
| `src/components/AIAssistPanel.tsx` | 1.4, UI-C.3 |
| `src/components/AIWorkflowGeneration.tsx` | UI-C.5 |
| `src/components/MapExtensionController.tsx` | UI-C.6 |
| `src/components/ai-workflow/OrchestrationCanvas.tsx` | UI-C.4 |
| `src/components/ai-workflow/ConfigurationPanel.tsx` | 3.3 |
| `src/App.tsx` | UI-A.8 |
| `src/pages/Index.tsx` | UI-A.5, UI-A.7 |
| `src/hooks/useAIStream.ts` | 1.4 |
| `src/components/DashboardSkeleton.tsx` | UI-A.2 *(new)* |
| `src/components/EmptyState.tsx` | UI-A.3 *(new)* |
| `src/components/BreadcrumbNav.tsx` | UI-A.5 *(new)* |
| `src/components/StatusIndicator.tsx` | UI-A.7 *(new)* |
| `src/components/KeyboardShortcutsPanel.tsx` | UI-A.6 *(new)* |
| `src/components/SettingsPanel.tsx` | UI-B.2 *(new)* |
| `new_backend/ai/service.py` | 1.2, 1.4, 2.4, 3.2 |
| `new_backend/ai/routes.py` | 1.4, 2.4, 3.3 |
| `new_backend/ai/ai_authoring_routes.py` | UI-C.1 |
| `new_backend/ai/ai_authoring_service.py` | 3.1, 3.2 |
| `new_backend/ai/vector_store.py` | 3.1 *(new)* |
| `new_backend/ai/workflow_engine/factory.py` | UI-C.4, UI-C.5, 3.2, 4.2 |
| `new_backend/ai/workflow_engine/routes.py` | UI-C.4 |
| `new_backend/ai/workflow_engine/memory/manager.py` | 3.1, 3.2, 4.2 |
| `new_backend/ai/workflow_engine/routing/router.py` | 3.5 |
| `new_backend/common/db.py` | 1.3, 2.2 |
| `new_backend/common/routes.py` | UI-A.7 |
| `new_backend/config.py` | 1.3 |
| `new_backend/execution/routes.py` | 1.5 |
| `new_backend/reporting/routes.py` | 2.3 |
| `new_backend/runtime.py` | 2.2, 3.1 |
| `new_backend/auth/routes.py` | UI-B.1 |
| `new_backend/webhooks/` | 2.6 *(new module)* |
| `new_backend/requirements.txt` | 2.1, 3.1, 3.4 |
| `new_backend/extensions.py` | 2.1 |
| `new_backend/app_factory.py` | 3.4 |
| `tailwind.config.ts` | 4.1 *(deleted)* |
| `postcss.config.js` | 4.1 |
| `package.json` | 3.4, 4.5 |

---

## New Components to Create

| Component | Purpose | Phase |
|-----------|---------|-------|
| `src/components/DashboardSkeleton.tsx` | Reusable skeleton layouts for all dashboards | UI-A.2 |
| `src/components/EmptyState.tsx` | Standardized zero-data placeholder with CTA | UI-A.3 |
| `src/components/BreadcrumbNav.tsx` | Navigation path indicator | UI-A.5 |
| `src/components/StatusIndicator.tsx` | Real-time system health dot | UI-A.7 |
| `src/components/KeyboardShortcutsPanel.tsx` | Keyboard shortcut reference dialog | UI-A.6 |
| `src/components/SettingsPanel.tsx` | Theme/preferences sheet panel | UI-B.2 |
| `src/hooks/useAIStream.ts` | SSE streaming hook | 1.4 ✅ |
| `src/components/CommandPalette.tsx` | Global search/navigation | 1.1 ✅ |
| `new_backend/ai/vector_store.py` | FAISS + sentence-transformers RAG | 3.1 |
| `new_backend/webhooks/` | Webhook dispatch module | 2.6 |

---

## Technology Additions

| Library | Phase | Purpose | New? |
|---------|-------|---------|------|
| `cmdk` | 1.1 | Command palette | Already installed ✅ |
| Anthropic caching headers | 1.2 | Cost reduction | API feature ✅ |
| `queue.Queue` (stdlib) | 1.3 | DB connection pool | stdlib ✅ |
| `httpx.stream()` | 1.4 | AI SSE streaming | Already installed ✅ |
| Socket.IO emit | 1.5 | WS push | Already installed ✅ |
| Framer Motion `Reorder` | UI-C.1 | Drag-drop steps | Already installed ✅ |
| `rq` + `redis` | 2.1 | Background jobs | **New** |
| `faiss-cpu` | 3.1 | Vector search index | **New** |
| `sentence-transformers` | 3.1 | Local text embeddings | **New** |
| `flask-openapi3` | 3.4 | OpenAPI schema gen | **New** |
| `openapi-typescript` | 3.4 | TS type codegen | **New** (devDep) |
| `vitest` | 4.5 | Frontend unit testing | **New** (devDep) |
| Tailwind CSS v4 | 4.1 | Build performance | Upgrade |

---

*Last updated: 2026-05-08 · Phase 1 ✅ · Phase UI-A ✅ · Phase UI-B ✅ · Phase UI-C ✅ · Phase 2 ⏳ · 46 improvements across UI/UX, Backend, AI, Architecture*
