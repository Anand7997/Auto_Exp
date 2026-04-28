# Part I (Continued): Playwright Internals — Events, Network, Serialization, Locators, Tracing, Test Runner, Codegen, Parallelism

> This is Part 2 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 1.12 Event-Driven Architecture and Lifecycle

### Event System Design

Playwright's internal event system is built on Node.js `EventEmitter` with several enhancements:

1. **Typed events**: Each class declares its event types for TypeScript safety
2. **Event races**: `Promise.race()` patterns for waiting on multiple events
3. **Event buffering**: Events that arrive during async operations are buffered and replayed

### Lifecycle Event Management

```
Navigation Lifecycle:
  
  1. Navigation initiated (user action or page.goto())
  2. Request sent
  3. Response received (may be redirect -> go to 2)
  4. Response body received
  5. commit -- new document committed to frame
  6. DOMContentLoaded -- HTML parsed, deferred scripts executed
  7. load -- all resources (images, stylesheets, etc.) loaded
  8. networkidle -- no more than 0 network connections for 500ms
```

### waitForLoadState Implementation

```typescript
// Simplified
async waitForLoadState(state: 'load' | 'domcontentloaded' | 'networkidle') {
  if (this._lifecycleEvents.has(state))
    return; // Already reached this state
  
  await new Promise<void>(resolve => {
    this.on('lifecycle', (event) => {
      if (event === state) resolve();
    });
  });
}
```

### Network Idle Detection

Network idle is implemented by tracking active network requests:

```
class NetworkIdleTracker:
    activeRequests: Set<RequestId>
    idleTimer: Timer | null
    
    onRequestStarted(requestId):
        activeRequests.add(requestId)
        clearTimer(idleTimer)
    
    onRequestFinished(requestId):
        activeRequests.delete(requestId)
        if activeRequests.size <= threshold:
            // threshold = 0 for networkidle
            idleTimer = setTimeout(() => emit('networkidle'), 500)
```

### waitForEvent Pattern

Playwright provides a powerful `waitForEvent` pattern that combines event waiting with optional predicates:

```typescript
// Wait for a specific network response
const response = await page.waitForEvent('response', {
  predicate: (response) => response.url().includes('/api/data'),
  timeout: 10000
});
```

Internally, this creates a promise that:
1. Registers an event listener
2. For each event, runs the predicate
3. Resolves when predicate returns true
4. Rejects on timeout
5. Cleans up the listener in all cases (resolve, reject, or timeout)

### Event Ordering Guarantees

Playwright guarantees that events are delivered in the order they were received from the browser protocol. This is critical for correctness:

```
Browser:  requestStarted -> responseReceived -> requestFinished
Playwright: request event -> response event -> requestfinished event
```

The single-threaded Node.js event loop naturally preserves this ordering, which is one reason Playwright chose Node.js as its server runtime.

---

## 1.13 Network Interception and Routing

### Architecture

Network interception in Playwright operates at the **protocol level**, not by injecting a service worker or proxy:

```
Browser Network Stack
       |
       v
Protocol Interception Point
       |
       +-- Request matches route? --> Yes --> Pause request
       |                                       |
       |                                       +-- route.fulfill() -> Return custom response
       |                                       +-- route.continue() -> Modify and forward
       |                                       +-- route.abort() -> Cancel request
       |
       +-- No match --> Continue normally
```

### Per-Browser Implementation

#### Chromium
Uses the `Fetch` domain:
```
Fetch.enable({ patterns: [{ urlPattern: '*', requestStage: 'Request' }] })
-> Fetch.requestPaused event
-> Fetch.continueRequest / Fetch.fulfillRequest / Fetch.failRequest
```

#### Firefox (Juggler)
Uses Juggler's `Network` domain:
```
Network.setRequestInterception({ enabled: true })
-> Network.requestIntercepted event
-> Network.resumeInterceptedRequest / Network.fulfillInterceptedRequest / Network.abortInterceptedRequest
```

#### WebKit
Uses patched WebKit protocol:
```
Network.setInterceptionEnabled({ enabled: true })
-> Network.requestIntercepted event
-> Network.interceptContinue / Network.interceptWithResponse / Network.interceptAbort
```

### Route Matching

Routes are matched using URL patterns that support:
- String matching (exact URL)
- Glob patterns (`**/api/**`)
- Regular expressions
- Predicate functions

```typescript
// Match all API calls
await page.route('**/api/**', route => route.fulfill({ body: '{}' }));

// Match with regex
await page.route(/\.png$/, route => route.abort());

// Match with predicate
await page.route(
  url => url.hostname === 'api.example.com',
  route => route.continue({ headers: { ...route.request().headers(), 'X-Custom': 'value' } })
);
```

### Route Priority and Ordering

When multiple routes match a request, they are evaluated in **reverse registration order** (last registered = first checked). This allows overriding routes:

```typescript
// General route (registered first)
await page.route('**/*', route => route.continue());

// Specific override (registered second, checked first)
await page.route('**/api/login', route => route.fulfill({ status: 200, body: '{"token":"fake"}' }));
```

### HAR Recording and Replay

Playwright can record all network traffic to HAR (HTTP Archive) format and replay it:

```typescript
// Record
const context = await browser.newContext({ recordHar: { path: 'trace.har' } });
// ... perform actions ...
await context.close(); // HAR file written

// Replay
await page.routeFromHAR('trace.har', { notFound: 'fallback' });
```

The HAR replay implementation:
1. Loads the HAR file and indexes entries by URL + method
2. Registers a route handler for all URLs
3. For each intercepted request, looks up the matching HAR entry
4. Returns the recorded response (status, headers, body)
5. If no match found, either aborts or falls through based on `notFound` option

### Request/Response Body Handling

Network bodies are handled lazily to avoid memory pressure:

- **Request bodies**: Captured at interception time, stored in the protocol message
- **Response bodies**: Not automatically captured. `response.body()` triggers a separate protocol call to fetch the body from the browser's network cache
- **Large bodies**: Streamed via the `IO` domain (Chromium) to avoid loading entire files into memory

---

## 1.14 JS Object Serialization Across Protocol Boundary

### The Serialization Challenge

When Playwright evaluates JavaScript in the browser, it needs to:
1. Serialize arguments from Node.js to the browser
2. Execute the function in the browser
3. Serialize the return value from browser to Node.js

### Serialization Protocol

Playwright uses a custom serialization format that handles edge cases standard JSON cannot:

| Type | Serialization |
|---|---|
| `undefined` | `{ v: 'undefined' }` |
| `null` | `{ v: 'null' }` |
| `NaN` | `{ v: 'NaN' }` |
| `Infinity` | `{ v: 'Infinity' }` |
| `-Infinity` | `{ v: '-Infinity' }` |
| `-0` | `{ v: '-0' }` |
| `boolean` | `{ b: true/false }` |
| `number` | `{ n: 42 }` |
| `string` | `{ s: "hello" }` |
| `Date` | `{ d: "2024-01-01T00:00:00.000Z" }` |
| `RegExp` | `{ r: { p: "pattern", f: "flags" } }` |
| `URL` | `{ u: "https://example.com" }` |
| `Array` | `{ a: [...serialized items...] }` |
| `Object` | `{ o: [...[key, value] pairs...] }` |
| `Map` | `{ m: [...[key, value] pairs...] }` |
| `Set` | `{ se: [...serialized items...] }` |
| `Error` | `{ e: { m: "message", n: "name", s: "stack" } }` |
| `DOM Element` | `{ h: elementHandleId }` -- returns an ElementHandle reference |
| `BigInt` | `{ bi: "12345" }` |

### Circular Reference Handling

The serializer detects circular references and throws an error rather than entering an infinite loop. It maintains a `Set` of visited objects during serialization.

### Object References (Handles)

For DOM elements and complex objects that can't be serialized, Playwright creates **handles** -- remote references that live in the browser:

```
Node.js side:                    Browser side:
ElementHandle { guid: "eh@1" }  <->  DOM Element (div#login)
JSHandle { guid: "jsh@2" }     <->  JavaScript Object { complex: data }
```

Handles are reference-counted. When the Node.js handle is garbage collected (via `FinalizationRegistry`), a dispose message is sent to the browser to release the remote reference.

### evaluate() vs evaluateHandle()

```typescript
// evaluate() -- serializes the return value
const text = await page.evaluate(() => document.title);
// Returns: string "My Page"

// evaluateHandle() -- returns a handle to the object
const handle = await page.evaluateHandle(() => document);
// Returns: JSHandle pointing to the document object
```

### Protocol-Level Implementation

For Chromium (CDP), evaluation uses:
```
Runtime.callFunctionOn({
  functionDeclaration: 'function(arg) { return document.title; }',
  arguments: [{ value: serializedArg }],
  returnByValue: false,  // for evaluateHandle
  // or
  returnByValue: true,   // for evaluate
  awaitPromise: true,
  executionContextId: frameExecutionContextId
})
```

For Firefox (Juggler):
```
Runtime.evaluate({
  expression: '(() => { return document.title; })()',
  executionContextId: frameContextId,
  returnByValue: true/false
})
```

---

## 1.15 ElementHandle vs Locator Paradigm

### The ElementHandle Problem

`ElementHandle` was Playwright's original way to reference DOM elements:

```typescript
const button = await page.$('button.submit');  // Returns ElementHandle
await button.click();
```

**Problems with ElementHandle:**

1. **Stale references**: If the DOM changes between `$()` and `click()`, the handle points to a detached element, causing an error
2. **Race conditions**: The element might be replaced by a framework re-render (React, Vue, Angular)
3. **Manual lifecycle management**: Users must handle staleness themselves
4. **Snapshot semantics**: Represents the element at query time, not action time

### The Locator Solution

`Locator` was introduced to solve all of these problems:

```typescript
const button = page.locator('button.submit');  // Returns Locator (no query yet!)
await button.click();  // Queries + waits + acts, all atomically
```

**Key differences:**

| Aspect | ElementHandle | Locator |
|---|---|---|
| When query runs | At creation time | At action time |
| Staleness | Can go stale | Cannot go stale (re-queries) |
| Auto-waiting | No | Yes |
| Retry on failure | No | Yes |
| Represents | A specific DOM node | A query that finds a DOM node |
| Lifecycle | Must be disposed | No lifecycle management |
| Serializable | No (remote reference) | Yes (just a selector string) |

### Locator Internal Implementation

```typescript
class Locator {
  private _frame: Frame;
  private _selector: string;
  
  // Locator is lazy -- no browser communication happens here
  constructor(frame: Frame, selector: string) {
    this._frame = frame;
    this._selector = selector;
  }
  
  async click(options?: ClickOptions) {
    // The actual query + actionability + action happens here
    return this._frame._retryWithProgressAndTimeouts(async (progress) => {
      // 1. Query the selector
      const element = await this._frame._querySelector(this._selector);
      if (!element) throw new RetryableError('Element not found');
      
      // 2. Check actionability
      await element._checkActionability(progress, [
        'visible', 'stable', 'enabled', 'receivesEvents'
      ]);
      
      // 3. Perform click
      await element._performClick(progress, options);
    }, options?.timeout);
  }
  
  // Locators can be chained -- creates a new selector
  locator(selector: string): Locator {
    return new Locator(this._frame, this._selector + ' >> ' + selector);
  }
  
  // Filtering creates a new locator with additional constraints
  filter(options: { hasText?: string | RegExp, has?: Locator }): Locator {
    let selector = this._selector;
    if (options.hasText)
      selector += ` >> internal:has-text=${JSON.stringify(options.hasText)}`;
    if (options.has)
      selector += ` >> internal:has=${JSON.stringify(options.has._selector)}`;
    return new Locator(this._frame, selector);
  }
}
```

### Why the Paradigm Shift Happened

The shift from ElementHandle to Locator was driven by real-world usage patterns:

1. **Modern SPA frameworks** (React, Vue, Angular) frequently unmount and remount DOM elements, making handles stale
2. **Test flakiness** was the #1 user complaint, and most flakiness came from stale element references
3. **The Locator pattern maps to how users think**: "I want to click the submit button" (a description) vs "I want to click this specific DOM node" (a reference)
4. **Locators are composable and serializable**, enabling better tooling (test generators, trace viewers)

### Locator Assertions

Locators integrate with Playwright's assertion library for auto-retrying assertions:

```typescript
// This retries until the condition is met or timeout
await expect(page.locator('.status')).toHaveText('Success');
await expect(page.locator('.items')).toHaveCount(5);
await expect(page.locator('button')).toBeEnabled();
```

The assertion engine:
1. Evaluates the condition
2. If it fails, waits for DOM changes (MutationObserver)
3. Re-evaluates
4. Repeats until success or timeout (default 5s)

---

## 1.16 Trace Viewer and Debugging Infrastructure

### Trace Architecture

Playwright's trace system captures a complete record of test execution:

```
Trace File (.zip)
+-- trace.trace          -- Binary event stream (action log)
+-- trace.network        -- Network request/response data
+-- resources/           -- Screenshots, snapshots
|   +-- sha256hash1.png  -- Screenshot before action
|   +-- sha256hash2.png  -- Screenshot after action
|   +-- sha256hash3.html -- DOM snapshot
+-- trace.stacks         -- Call stack information
```

### What Gets Captured

For each action (click, fill, navigate, etc.):
1. **Before screenshot** -- visual state before the action
2. **After screenshot** -- visual state after the action
3. **DOM snapshot** -- serialized DOM tree (for the snapshot viewer)
4. **Action metadata** -- selector, timing, result/error
5. **Console logs** -- any console output during the action
6. **Network activity** -- requests/responses during the action
7. **Call stack** -- where in the test code the action was called

### DOM Snapshot Format

The DOM snapshot is a self-contained HTML file that includes:
- The complete DOM tree
- Inline styles (computed styles are captured)
- Resource references replaced with data URIs
- Shadow DOM trees serialized

This allows the trace viewer to render an exact replica of the page at any point in time without needing the original server.

### Trace Viewer Application

The trace viewer is a **standalone web application** (built with React) that:
1. Loads the trace ZIP file
2. Displays a timeline of actions
3. Shows before/after screenshots for each action
4. Renders interactive DOM snapshots (you can inspect elements)
5. Shows network waterfall
6. Shows console logs
7. Shows the test source code with the current action highlighted

### Inspector (PWDEBUG)

When `PWDEBUG=1` is set, Playwright launches an inspector window that:
1. Pauses execution before each action
2. Shows the current selector and its matches highlighted in the page
3. Allows stepping through actions
4. Provides a selector playground for testing selectors
5. Shows the action log in real-time

### Trace Collection Implementation

Traces are collected by hooking into the Playwright server's action pipeline:

```
Action Pipeline:
  1. User calls locator.click()
  2. Before hook: capture screenshot, DOM snapshot, start network recording
  3. Execute action (with auto-waiting)
  4. After hook: capture screenshot, DOM snapshot, stop network recording
  5. Write trace entry with all collected data
```

The trace data is written incrementally to avoid memory buildup. Screenshots are deduplicated by content hash (SHA-256) to reduce trace file size.

---

## 1.17 Test Runner Integration

### @playwright/test Architecture

Playwright ships its own test runner (`@playwright/test`) that is deeply integrated with the automation library:

```
Test Runner Process
+-- Configuration (playwright.config.ts)
|   +-- Projects (browser x viewport x locale combinations)
|   +-- Workers (parallel execution count)
|   +-- Reporter configuration
+-- Test Discovery
|   +-- File scanning (*.spec.ts, *.test.ts)
|   +-- Test parsing (describe/test blocks)
|   +-- Tag/grep filtering
+-- Test Scheduling
|   +-- Worker pool management
|   +-- Test distribution across workers
|   +-- Retry logic (per-test retries)
+-- Fixture System
|   +-- Built-in fixtures (page, context, browser, request)
|   +-- Worker-scoped fixtures (shared across tests in a worker)
|   +-- Test-scoped fixtures (fresh per test)
|   +-- Custom fixtures (user-defined)
+-- Reporting
    +-- Built-in reporters (list, dot, html, json, junit)
    +-- Custom reporters
```

### Fixture System Deep Dive

Fixtures are Playwright's dependency injection mechanism:

```typescript
// Built-in fixture chain:
// playwright -> browserType -> browser -> context -> page

// Each test gets:
test('example', async ({ page, context, browser }) => {
  // page -- fresh page in a fresh context
  // context -- the BrowserContext containing the page
  // browser -- the shared Browser instance
});
```

Fixture lifecycle:
```
Worker starts:
  -> Create browser fixture (shared across tests in this worker)
  
For each test:
  -> Create context fixture (fresh per test)
  -> Create page fixture (fresh per test)
  -> Run test
  -> Tear down page fixture
  -> Tear down context fixture
  
Worker ends:
  -> Tear down browser fixture
```

### Custom Fixtures

Users can extend the fixture system:

```typescript
// Define custom fixtures
const test = base.extend<{ todoPage: TodoPage }>({
  todoPage: async ({ page }, use) => {
    const todoPage = new TodoPage(page);
    await todoPage.goto();
    await use(todoPage);  // Test runs here
    await todoPage.cleanup();  // Teardown
  },
});
```

The fixture system uses **dependency injection with automatic ordering**:
1. Analyze fixture dependencies (which fixtures depend on which)
2. Create a dependency graph
3. Initialize fixtures in topological order
4. Tear down in reverse order

### Parallelism Model in Test Runner

```
Main Process (coordinator)
+-- Worker 1 (child process)
|   +-- Test A (project: chromium)
|   +-- Test B (project: chromium)
|   +-- Test C (project: chromium)
+-- Worker 2 (child process)
|   +-- Test A (project: firefox)
|   +-- Test D (project: firefox)
|   +-- Test E (project: firefox)
+-- Worker 3 (child process)
|   +-- Test A (project: webkit)
|   +-- Test F (project: webkit)
+-- Worker 4 (child process)
    +-- Test G (project: chromium)
    +-- Test H (project: chromium)
```

Tests are distributed to workers using a **greedy scheduling algorithm** that considers:
1. Test file grouping (tests in the same file go to the same worker by default)
2. Project assignment (each project can have different worker counts)
3. Serial mode (some test groups must run sequentially)
4. Test duration history (for better load balancing on subsequent runs)

---

## 1.18 Code Generation Tool (Codegen)

### Architecture

`playwright codegen` launches a browser with an overlay UI that records user interactions and generates test code:

```
+-------------------------------------------+
|           Codegen Controller               |
|  +---------------+  +------------------+  |
|  | Recorder       |  | Code Generator   |  |
|  | (injected      |  | (generates       |  |
|  |  into page)    |  |  test code)      |  |
|  +-------+-------+  +--------+---------+  |
|          |                    |             |
|          |  user actions      |  code       |
|          v                    v             |
|  +-------------------------------------------+
|  |         Inspector UI                       |
|  |  (shows generated code in real-time)       |
|  +-------------------------------------------+
+-------------------------------------------+
```

### Recording Mechanism

1. **Event listeners** are injected into every page via `page.addInitScript()`
2. These listeners capture: clicks, fills, keyboard input, navigation, assertions
3. Each captured action is sent back to the codegen controller via `page.evaluate()` callbacks
4. The controller translates raw events into high-level Playwright actions
5. **Selector generation**: For each interacted element, the recorder generates the best selector by trying (in order):
   - `data-testid` attribute
   - ARIA role + name
   - Text content
   - CSS selector (simplified)
   - XPath (last resort)

### Smart Selector Generation

```
function generateSelector(element):
    candidates = []
    
    // Priority 1: Test ID
    if element.hasAttribute('data-testid'):
        candidates.push({
            engine: 'data-testid',
            value: element.getAttribute('data-testid'),
            priority: 1
        })
    
    // Priority 2: ARIA role + name
    role = computeAriaRole(element)
    name = computeAccessibleName(element)
    if role and name:
        candidates.push({
            engine: 'role',
            value: role + '[name="' + name + '"]',
            priority: 2
        })
    
    // Priority 3: Label association
    if element is input and has associated label:
        candidates.push({
            engine: 'label',
            value: labelText,
            priority: 3
        })
    
    // Priority 4: Placeholder
    if element.hasAttribute('placeholder'):
        candidates.push({
            engine: 'placeholder',
            value: element.placeholder,
            priority: 4
        })
    
    // Priority 5: Text content
    if element.textContent is unique and short:
        candidates.push({
            engine: 'text',
            value: element.textContent.trim(),
            priority: 5
        })
    
    // Priority 6: CSS
    cssSelector = generateMinimalCSSSelector(element)
    candidates.push({
        engine: 'css',
        value: cssSelector,
        priority: 6
    })
    
    // Return highest priority candidate that uniquely identifies the element
    for candidate in candidates sorted by priority:
        if querySelectorAll(candidate).length == 1:
            return candidate
    
    // Fallback: combine selectors
    return combineSelectors(candidates)
```

### Code Output Formats

Codegen supports multiple output formats:
- **Playwright Test** (TypeScript)
- **Playwright Library** (TypeScript/JavaScript)
- **Python (pytest)**
- **Python (async)**
- **Java (JUnit)**
- **C# (NUnit)**
- **C# (MSTest)**

Each format has a code generator that translates the recorded action sequence into idiomatic code for that language/framework.

---

## 1.19 Parallel Execution Model

### Browser-Level Parallelism

Playwright supports multiple levels of parallelism:

```
Level 1: Multiple browser instances (separate processes)
  Browser 1 (Chromium) --> Process 1
  Browser 2 (Firefox)  --> Process 2
  Browser 3 (WebKit)   --> Process 3

Level 2: Multiple contexts per browser (lightweight isolation)
  Browser 1
  +-- Context A (Test 1)
  +-- Context B (Test 2)
  +-- Context C (Test 3)

Level 3: Multiple pages per context
  Context A
  +-- Page 1 (tab 1)
  +-- Page 2 (tab 2)
```

### Resource Sharing

- **Browser instances** share nothing -- complete process isolation
- **Contexts** within a browser share the browser process but have isolated state
- **Pages** within a context share cookies, storage, and cache

### Worker Process Model

The test runner uses **child processes** as workers:

```
Main Process
|
+-- IPC channel --> Worker Process 1
|                    +-- Browser instance (or shared via BrowserServer)
|                    +-- Running tests sequentially within this worker
|
+-- IPC channel --> Worker Process 2
|                    +-- Browser instance
|                    +-- Running tests sequentially
|
+-- IPC channel --> Worker Process N
                     +-- Browser instance
                     +-- Running tests sequentially
```

Each worker runs tests **sequentially** within itself, but multiple workers run **in parallel**. This avoids the complexity of concurrent test execution within a single process while still achieving parallelism.

### Sharding

For CI environments, Playwright supports sharding across machines:

```bash
# Machine 1: runs first third of tests
npx playwright test --shard=1/3

# Machine 2: runs second third
npx playwright test --shard=2/3

# Machine 3: runs last third
npx playwright test --shard=3/3
```

Sharding is implemented by:
1. Collecting all test cases
2. Sorting them deterministically (by file path + test title)
3. Dividing into N equal shards
4. Each shard runs only its assigned tests

### Limitations of the Parallel Model

1. **No shared state between workers**: Each worker has its own browser instance, so tests cannot share browser state across workers
2. **Worker startup overhead**: Each worker must launch its own browser, adding ~1-3s per worker
3. **No dynamic rebalancing**: If one worker finishes early, it cannot steal work from a slower worker
4. **Memory multiplication**: N workers = N browser instances = N * browser_memory
