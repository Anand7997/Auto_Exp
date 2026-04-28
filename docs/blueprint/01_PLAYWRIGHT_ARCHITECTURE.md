# Part I: Playwright Architecture Deep Dive

> This is Part 1 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 1.1 High-Level Architecture Overview

Playwright's architecture is a **layered, protocol-multiplexed browser automation framework** written primarily in TypeScript (server-side) with language bindings generated via a protocol-driven RPC mechanism. The fundamental design philosophy is:

1. **Protocol-first**: Every browser interaction is a protocol message, never a direct API call.
2. **Browser-agnostic abstraction**: A unified API surface hides three completely different browser debugging protocols.
3. **Server-client separation**: The automation logic runs in a Node.js server process; clients (including other languages) communicate via a JSON-RPC channel.
4. **Deterministic by default**: Auto-waiting, actionability checks, and event-driven synchronization eliminate the class of race conditions that plague Selenium.

### Architectural Layers (Top to Bottom)

```
+-----------------------------------------------------------+
|                   User-Facing API Layer                    |
|  (TypeScript / Python / Java / C# / Go bindings)          |
+-----------------------------------------------------------+
|              Language Binding RPC Layer                     |
|  (JSON-RPC over pipe/WebSocket -- protocol.yml driven)     |
+-----------------------------------------------------------+
|              Playwright Server (Node.js)                   |
|  +----------+----------+----------+------------------+     |
|  | Dispatch | Browser  | Context  | Page/Frame/      |     |
|  | Layer    | Manager  | Manager  | Worker Manager   |     |
|  +----------+----------+----------+------------------+     |
+-----------------------------------------------------------+
|           Browser Protocol Abstraction Layer               |
|  +--------------+--------------+----------------------+    |
|  | CDP Adapter  | Juggler      | WebKit WIP           |    |
|  | (Chromium)   | Adapter (FF) | Adapter (WebKit)     |    |
|  +--------------+--------------+----------------------+    |
+-----------------------------------------------------------+
|              Transport Layer                               |
|  (WebSocket / Pipe / stdio)                               |
+-----------------------------------------------------------+
|              Browser Process Layer                         |
|  (Chromium | Firefox-Juggler | WebKit-GTK/WPE)            |
+-----------------------------------------------------------+
```

### Key Design Decisions

- **No WebDriver dependency**: Playwright bypasses the W3C WebDriver protocol entirely, opting for direct debugging protocol integration. This gives it sub-millisecond command latency versus Selenium's HTTP-based round-trips.
- **Bundled browser binaries**: Each Playwright version ships with pinned browser builds, ensuring protocol compatibility. This is both a strength (determinism) and a weakness (binary bloat, version coupling).
- **Single event loop**: The Node.js server uses a single-threaded event loop with async/await throughout, meaning all browser protocol messages are processed sequentially per connection but can interleave across connections.

---

## 1.2 Multi-Browser Abstraction Layer

### The Abstraction Contract

Playwright defines an internal interface hierarchy that every browser backend must implement:

```typescript
// Simplified reconstruction of Playwright's internal browser abstraction
interface BrowserBackend {
  name(): string;  // 'chromium' | 'firefox' | 'webkit'
  connectToTransport(transport: ConnectionTransport): BrowserConnection;
  close(): Promise<void>;
}

interface BrowserConnection {
  createBrowserContext(options: BrowserContextOptions): Promise<BrowserContextDelegate>;
  close(): Promise<void>;
}

interface BrowserContextDelegate {
  pages(): PageDelegate[];
  newPage(): Promise<PageDelegate>;
  setDefaultNavigationTimeout(timeout: number): void;
  cookies(urls?: string[]): Promise<Cookie[]>;
  addCookies(cookies: Cookie[]): void;
  clearCookies(): Promise<void>;
  grantPermissions(permissions: string[], origin?: string): Promise<void>;
  setGeolocation(geolocation: Geolocation | null): Promise<void>;
  setHTTPCredentials(credentials: Credentials | null): Promise<void>;
  setExtraHTTPHeaders(headers: Record<string, string>): Promise<void>;
  route(url: URLMatch, handler: RouteHandler): Promise<void>;
  close(): Promise<void>;
}

interface PageDelegate {
  mainFrame(): FrameDelegate;
  frames(): FrameDelegate[];
  evaluate<T>(expression: string, arg?: any): Promise<T>;
  screenshot(options?: ScreenshotOptions): Promise<Buffer>;
  close(): Promise<void>;
  // ... 50+ more methods
}

interface FrameDelegate {
  url(): string;
  name(): string;
  parentFrame(): FrameDelegate | null;
  childFrames(): FrameDelegate[];
  querySelector(selector: string): Promise<ElementHandleDelegate | null>;
  waitForSelector(selector: string, options?: WaitOptions): Promise<ElementHandleDelegate | null>;
  evaluate<T>(expression: string, arg?: any): Promise<T>;
  // ... 30+ more methods
}
```

### How the Abstraction Works

Each browser backend (Chromium, Firefox, WebKit) implements these delegate interfaces by translating the abstract operations into browser-specific protocol commands. The translation happens in dedicated adapter files:

- **Chromium**: `src/server/chromium/crBrowser.ts`, `crPage.ts`, `crConnection.ts`
- **Firefox**: `src/server/firefox/ffBrowser.ts`, `ffPage.ts`, `ffConnection.ts`
- **WebKit**: `src/server/webkit/wkBrowser.ts`, `wkPage.ts`, `wkConnection.ts`

The critical insight is that **the abstraction is not a thin wrapper**. Each adapter contains substantial logic to normalize behavioral differences:

- **Screenshot format**: Chromium returns base64-encoded PNG via `Page.captureScreenshot`, Firefox uses `Page.screenshot` in Juggler, WebKit uses `Page.snapshotRect`. Each returns data in slightly different formats that must be normalized.
- **Network interception**: Chromium uses `Fetch.requestPaused`, Firefox uses Juggler's `Network.requestWillBeSent` with interception flags, WebKit uses `Network.requestIntercepted`. The routing semantics differ significantly.
- **JavaScript evaluation**: All three support evaluating JS, but error serialization, promise handling, and object reference formats differ.

### Behavioral Normalization Challenges

The hardest normalization problems Playwright solves:

1. **Navigation semantics**: "When is a navigation complete?" differs across browsers. Chromium fires `Page.frameNavigated` + `Page.loadEventFired`, Firefox fires `Page.navigationCommitted` + `Page.load`, WebKit fires `Page.frameNavigated` + `Page.loadEventFired` but with different timing guarantees.

2. **Input event synthesis**: Chromium's `Input.dispatchMouseEvent` and Firefox's `Page.dispatchMouseEvent` have different coordinate systems, modifier key handling, and event ordering requirements.

3. **Dialog handling**: Alert/confirm/prompt dialogs are surfaced through different protocol events with different lifecycle semantics.

---

## 1.3 Chrome DevTools Protocol (CDP) Integration

### CDP Architecture

The Chrome DevTools Protocol is a JSON-RPC-style protocol over WebSocket that exposes Chrome's internal debugging capabilities. Playwright's Chromium adapter is the most mature and feature-rich of the three backends.

### Connection Establishment

```
Playwright Server                    Chromium Process
      |                                    |
      |-- Launch with --remote-debugging-port=0 -->|
      |                                    |
      |<-- stderr: "DevTools listening on  |
      |     ws://127.0.0.1:PORT/devtools/  |
      |     browser/GUID"                  |
      |                                    |
      |-- WebSocket connect -------------->|
      |                                    |
      |-- Target.setDiscoverTargets ------>|
      |<-- Target.targetCreated -----------|
      |                                    |
      |-- Target.attachToTarget ---------->|
      |<-- Target.attachedToTarget --------|
      |     (sessionId for page session)   |
      |                                    |
      |-- Page.enable -------------------->|
      |-- Network.enable ----------------->|
      |-- Runtime.enable ----------------->|
      |-- DOM.enable --------------------->|
```

### Session Multiplexing

CDP supports **session multiplexing** -- a single WebSocket connection can carry messages for multiple targets (pages, service workers, iframes). Each message includes a `sessionId` field that routes it to the correct target session. Playwright leverages this to avoid opening multiple WebSocket connections:

```typescript
// Simplified CDP session multiplexing
class CRConnection {
  private _ws: WebSocket;
  private _sessions: Map<string, CRSession> = new Map();
  private _lastId: number = 0;

  send(method: string, params: object, sessionId?: string): Promise<any> {
    const id = ++this._lastId;
    const message = JSON.stringify({ id, method, params, sessionId });
    this._ws.send(message);
    return new Promise((resolve, reject) => {
      this._callbacks.set(id, { resolve, reject });
    });
  }

  _onMessage(data: string) {
    const message = JSON.parse(data);
    if (message.id) {
      // Response to a command
      const callback = this._callbacks.get(message.id);
      if (message.error) callback.reject(new Error(message.error.message));
      else callback.resolve(message.result);
    } else {
      // Event
      const session = this._sessions.get(message.sessionId || '');
      session?.emit(message.method, message.params);
    }
  }
}
```

### Key CDP Domains Used by Playwright

| CDP Domain | Purpose in Playwright |
|---|---|
| `Target` | Browser/page/worker target discovery and attachment |
| `Page` | Navigation, lifecycle events, JavaScript dialogs |
| `Runtime` | JavaScript evaluation, object inspection, console |
| `DOM` | DOM tree inspection (used sparingly -- prefers JS evaluation) |
| `Network` | Request/response interception, caching, cookies |
| `Fetch` | Request interception at the network layer (more powerful than Network) |
| `Input` | Mouse, keyboard, touch event synthesis |
| `Emulation` | Device metrics, geolocation, timezone, media features |
| `Browser` | Browser-level operations, window management |
| `Security` | Certificate error handling |
| `Performance` | Performance metrics collection |
| `Accessibility` | Accessibility tree inspection (for role-based selectors) |
| `Tracing` | Chrome trace collection for performance analysis |
| `IO` | Stream reading for trace data |

### CDP Limitations Playwright Works Around

1. **No native selector engine**: CDP doesn't have a built-in selector engine. Playwright injects JavaScript into the page to resolve selectors, then uses `Runtime.callFunctionOn` with the resolved `RemoteObjectId`.

2. **Stale object references**: CDP's `RemoteObjectId` can become stale if the page navigates or the DOM changes. Playwright's Locator pattern (re-querying on each action) is a direct response to this.

3. **No cross-origin iframe access via single session**: Each cross-origin iframe requires a separate CDP session via `Target.attachToTarget`. Playwright manages a tree of sessions per page.

---

## 1.4 Firefox Juggler Protocol

### What is Juggler?

Juggler is a **custom debugging protocol that Playwright's team built into a patched version of Firefox**. Unlike CDP (which is Chrome-native) or WebKit's inspection protocol (which exists for Safari), Firefox had no suitable automation protocol. The existing Firefox DevTools protocol (RDP) was deemed insufficient because:

1. RDP was designed for developer tools, not automation
2. It lacked fine-grained network interception
3. It had no equivalent to CDP's `Target` domain for multi-page management
4. Input synthesis was unreliable

### Juggler Architecture

Juggler is implemented as a set of C++ and JavaScript modules patched into Firefox's source code. The patches are maintained in Playwright's repository under `browser_patches/firefox/`.

```
Firefox Process (Patched)
+-- Juggler C++ Module
|   +-- JugglerAgent (main entry point)
|   +-- NetworkObserver (request interception)
|   +-- TargetRegistry (page/tab management)
|   +-- InputDispatcher (event synthesis)
+-- Juggler JS Module (chrome-privileged JS)
|   +-- protocol/PageHandler.js
|   +-- protocol/NetworkHandler.js
|   +-- protocol/RuntimeHandler.js
|   +-- protocol/BrowserHandler.js
+-- WebSocket Server (listens for automation connections)
```

### Juggler Protocol Domains

| Domain | Purpose |
|---|---|
| `Browser` | Browser-level operations, context management |
| `Page` | Page lifecycle, navigation, screenshots, dialogs |
| `Runtime` | JavaScript evaluation, console messages |
| `Network` | Request/response interception, cookies |
| `Accessibility` | Accessibility tree |

### Key Differences from CDP

1. **BrowserContext is a first-class protocol concept**: In Juggler, you create contexts at the protocol level. In CDP, contexts are simulated by Playwright using separate browser profiles.

2. **Simpler session model**: Juggler doesn't use session multiplexing like CDP. Each page gets its own logical channel within the connection.

3. **Tighter integration with Firefox internals**: Because Juggler is patched into Firefox, it can access internal APIs that CDP cannot in Chrome (e.g., direct access to Firefox's network stack for interception).

### The Maintenance Burden

The Juggler patches represent a significant maintenance burden. Every Firefox release requires rebasing these patches, which can break due to internal API changes. This is one of Playwright's most significant ongoing engineering costs.

---

## 1.5 WebKit Inspection Protocol Bridge

### WebKit's Native Protocol

WebKit has a built-in Web Inspector Protocol (WIP) used by Safari's developer tools. However, Playwright doesn't use stock WebKit -- it uses a **patched WebKit build** (WebKit-GTK on Linux, WebKit-WPE for headless, and a custom build on macOS).

### Patches to WebKit

Similar to Firefox, Playwright maintains patches to WebKit under `browser_patches/webkit/`. These patches:

1. Add automation-specific protocol commands not in stock WIP
2. Fix input event synthesis to be more reliable
3. Add network interception capabilities
4. Improve headless mode support
5. Add BrowserContext-like isolation

### Protocol Bridge Architecture

```
Playwright Server
      |
      |-- Pipe connection (stdin/stdout) --> WebKit Process
      |                                          |
      |                                    +-----+-----+
      |                                    | WIP Server |
      |                                    | (patched)  |
      |                                    +-----+-----+
      |                                          |
      |<-- JSON messages over pipe --------------|
```

### WebKit-Specific Challenges

1. **No Windows support**: WebKit automation only works on Linux and macOS. On Linux, it uses WebKitGTK or WPE backends.
2. **Different rendering engine**: WebKit's rendering pipeline differs significantly from Blink (Chromium), causing subtle behavioral differences in screenshots, layout calculations, and event handling.
3. **Limited protocol surface**: Even with patches, WebKit's protocol is less feature-rich than CDP, requiring more JavaScript injection for operations that CDP handles natively.

---

## 1.6 Browser Server / Client Separation

### The BrowserServer and BrowserType.connect() Model

Playwright implements a clean server-client separation that enables remote browser automation:

```
+--------------------+         WebSocket          +--------------------+
|   Client Process   |<-------------------------->|  Server Process    |
|                    |                            |                    |
|  playwright.       |    JSON-RPC messages       |  BrowserServer     |
|  connect(wsUrl)    |    (playwright protocol)   |  +-- Browser       |
|                    |                            |  +-- Contexts[]    |
|  Returns:          |                            |  +-- Pages[]       |
|  Browser proxy     |                            |                    |
+--------------------+                            +--------------------+
                                                        |
                                                        | CDP/Juggler/WIP
                                                        v
                                                 +--------------+
                                                 | Browser      |
                                                 | Process      |
                                                 +--------------+
```

### The Playwright Protocol (Internal RPC)

Between client and server, Playwright uses its own protocol defined in `packages/protocol/src/protocol.yml`. This YAML file defines:

- All object types (Browser, BrowserContext, Page, Frame, ElementHandle, etc.)
- All methods on each type with parameter and return types
- All events each type can emit

The protocol is **language-agnostic** -- Python, Java, C#, and Go bindings are all generated from this single protocol definition. Each language binding:

1. Connects to the Playwright server via pipe or WebSocket
2. Sends JSON-RPC messages conforming to the protocol
3. Receives responses and events
4. Wraps them in language-idiomatic objects

### Code Generation for Language Bindings

```
protocol.yml
     |
     +-->  TypeScript types (hand-written, reference implementation)
     +-->  Python binding (generated + hand-tuned)
     +-->  Java binding (generated + hand-tuned)
     +-->  C# binding (generated + hand-tuned)
     +-->  Go binding (community, follows same protocol)
```

The generation process:
1. Parse `protocol.yml`
2. Generate channel interfaces (the RPC contract)
3. Generate dispatcher classes (server-side message routing)
4. Generate client-side proxy classes (language-specific)

---

## 1.7 Connection Transport Layer

### Transport Types

Playwright supports multiple transport mechanisms:

#### 1. Pipe Transport (Default for Local)
```
Playwright Server <---- stdin/stdout pipe ----> Browser Process
```
- Used when launching browsers locally
- Zero network overhead
- Binary-safe (messages are length-prefixed)
- Format: `<4-byte length><JSON payload>`

#### 2. WebSocket Transport (Remote Connections)
```
Client <---- WebSocket (ws://) ----> Playwright Server
```
- Used for `browserType.connect()` and `browserType.connectOverCDP()`
- Supports TLS (`wss://`)
- Each message is a single WebSocket frame containing JSON

#### 3. Electron IPC Transport
```
Playwright <---- Electron IPC ----> Electron Main Process
```
- Special transport for Electron app automation
- Uses Electron's built-in IPC mechanism

### Message Format

All transports carry the same message format:

```json
// Command
{
  "id": 42,
  "guid": "page@abc123",
  "method": "goto",
  "params": {
    "url": "https://example.com",
    "timeout": 30000,
    "waitUntil": "load"
  }
}

// Response
{
  "id": 42,
  "result": {
    "response": {
      "guid": "response@def456"
    }
  }
}

// Event
{
  "guid": "page@abc123",
  "method": "__create__",
  "params": {
    "type": "Frame",
    "guid": "frame@ghi789",
    "initializer": { "url": "https://example.com", "name": "" }
  }
}
```

### Connection Lifecycle

```
1. Client opens transport (pipe/WebSocket)
2. Server sends "__create__" events for pre-existing objects
   (Playwright -> Root -> BrowserType[chromium, firefox, webkit])
3. Client builds local object graph from these events
4. Client sends commands, server responds
5. Server pushes events as state changes occur
6. On disconnect, all remote objects are invalidated
```

---

## 1.8 BrowserContext Isolation Model

### What is a BrowserContext?

A `BrowserContext` is Playwright's equivalent of an incognito browser profile. It provides **complete isolation** between test scenarios:

- Separate cookie jar
- Separate local/session storage
- Separate cache
- Separate authentication state
- Separate permissions
- Separate geolocation
- Independent network interception rules

### Implementation Per Browser

#### Chromium
BrowserContext maps to a **Chrome browser context** (not a profile). Created via:
```
Target.createBrowserContext -> returns browserContextId
Target.createTarget({ browserContextId }) -> creates page in that context
```
Chrome's browser contexts provide process-level isolation when site isolation is enabled.

#### Firefox (Juggler)
BrowserContext is a **first-class Juggler concept**:
```
Browser.createBrowserContext -> returns browserContextId
Browser.newPage({ browserContextId }) -> creates page in that context
```
Juggler implements context isolation at the Firefox profile level internally.

#### WebKit
BrowserContext maps to a **separate WebKit web view** with isolated storage:
```
Playwright.createContext -> returns contextId
Playwright.createPage({ contextId }) -> creates page in that context
```

### Isolation Guarantees

```
Browser Instance
+-- Default Context (persistent, like normal browsing)
|   +-- Page 1
|   +-- Page 2
+-- Context A (isolated)
|   +-- Page 3 (cannot see Context B's cookies)
|   +-- Page 4
+-- Context B (isolated)
    +-- Page 5 (cannot see Context A's cookies)
    +-- Page 6
```

### Storage State Serialization

Playwright can serialize a context's authentication state:
```typescript
// Save state
const state = await context.storageState();
// { cookies: [...], origins: [{ origin: '...', localStorage: [...] }] }

// Restore state in new context
const context2 = await browser.newContext({ storageState: state });
```

This is implemented by:
1. Extracting all cookies via the browser protocol
2. Extracting localStorage by evaluating JS in each origin's frame
3. Serializing to JSON
4. On restoration: setting cookies via protocol, injecting localStorage via JS evaluation before any page loads

---

## 1.9 Page and Frame Hierarchy

### The Frame Tree

Every page has a frame tree. The main frame is the top-level document; child frames are `<iframe>` elements.

```
Page
+-- MainFrame (url: https://example.com)
    +-- ChildFrame1 (url: https://ads.example.com/banner)  [cross-origin]
    |   +-- GrandchildFrame (url: https://tracker.example.com)
    +-- ChildFrame2 (url: https://example.com/widget)  [same-origin]
```

### Frame Lifecycle Management

Playwright tracks frame lifecycle through protocol events:

```
Frame attached -> Frame navigated -> Frame lifecycle events -> Frame detached
```

Each frame maintains a set of lifecycle flags:
- `commit` -- navigation committed
- `DOMContentLoaded` -- DOM parsed
- `load` -- all resources loaded
- `networkidle` -- no network requests for 500ms

### Cross-Origin Frame Handling

#### Chromium (CDP)
Cross-origin iframes run in separate renderer processes (site isolation). Each requires a separate CDP session:
```
Main frame session (sessionId: "abc")
+-- sends Target.attachToTarget for cross-origin iframe
+-- receives new sessionId: "def" for iframe's session
```

Playwright maintains a map of `frameId -> session` and routes commands to the correct session.

#### Firefox (Juggler)
Juggler handles cross-origin frames transparently -- the protocol abstracts away process boundaries.

#### WebKit
Similar to Juggler -- the protocol handles frame isolation internally.

### Page Events

Pages emit a rich set of events that Playwright surfaces:

| Event | Trigger |
|---|---|
| `close` | Page closed |
| `console` | `console.log()` called in page |
| `dialog` | Alert/confirm/prompt opened |
| `domcontentloaded` | DOM parsed |
| `download` | Download started |
| `filechooser` | File input clicked |
| `frameattached` | iframe added |
| `framedetached` | iframe removed |
| `framenavigated` | Frame navigated |
| `load` | Page fully loaded |
| `pageerror` | Uncaught exception |
| `popup` | New window/tab opened |
| `request` | Network request sent |
| `requestfailed` | Network request failed |
| `requestfinished` | Network request completed |
| `response` | Network response received |
| `websocket` | WebSocket created |
| `worker` | Web Worker created |

---

## 1.10 Selector Engine System

### Architecture

Playwright's selector system is one of its most sophisticated subsystems. It supports multiple selector engines that can be **chained** and **combined**.

```
User Selector String
       |
       v
+------------------+
|  Selector Parser  |  Parses "role=button >> text=Submit" into segments
+--------+---------+
         |
         v
+------------------+
|  Engine Router    |  Routes each segment to the appropriate engine
+--------+---------+
         |
         +-->  CSS Engine
         +-->  XPath Engine
         +-->  Text Engine
         +-->  Role Engine (ARIA)
         +-->  Test ID Engine
         +-->  Layout Engine (left-of, right-of, above, below, near)
         +-->  Custom Registered Engines
         |
         v
+------------------+
|  Injected Script  |  Runs in browser context to resolve selectors
+------------------+
```

### Selector Syntax

```
engine=value >> engine=value >> engine=value
```

Examples:
- `css=button.primary` -- CSS selector
- `xpath=//button[@type="submit"]` -- XPath
- `text=Sign In` -- Text content match
- `role=button[name="Submit"]` -- ARIA role + accessible name
- `data-testid=login-btn` -- Test ID attribute
- `css=.form >> role=button >> text=Submit` -- Chained: CSS then Role then Text
- `internal:role=button[name="Submit"i]` -- Internal engine with flags

### The Injected Script

Selectors are resolved by injecting JavaScript into the page. The injected script (`packages/playwright-core/src/server/injected/injectedScript.ts`) is a substantial piece of code (~3000+ lines) that:

1. Registers all built-in selector engines
2. Implements the selector parsing and chaining logic
3. Provides `querySelector` and `querySelectorAll` for each engine
4. Handles shadow DOM piercing
5. Implements text matching with normalization
6. Implements ARIA role matching using the accessibility tree
7. Implements layout-based selectors using `getBoundingClientRect()`

### Shadow DOM Piercing

By default, Playwright's CSS selectors pierce shadow DOM boundaries. This is implemented by:

1. Walking the DOM tree including shadow roots
2. For each shadow root, applying the CSS selector within that shadow tree
3. Collecting all matches across all shadow boundaries

This is a significant advantage over standard `document.querySelector()` which cannot penetrate shadow DOM boundaries without explicit `shadowRoot` traversal.

### Role-Based Selectors (ARIA)

Role-based selectors are Playwright's most semantically meaningful selector type. They query the **accessibility tree** rather than the DOM:

```typescript
// Matches <button aria-label="Submit form">Submit</button>
page.getByRole('button', { name: 'Submit form' });
// Internally: role=button[name="Submit form"]
```

Implementation:
1. Playwright calls the browser's accessibility API (CDP: `Accessibility.getFullAXTree`, Juggler: `Accessibility.getFullAXTree`, WebKit: similar)
2. The accessibility tree is walked to find nodes matching the role
3. Name matching uses the **accessible name computation algorithm** (WAI-ARIA spec)
4. The matching AX node is mapped back to its DOM element via `backendDOMNodeId`

### Custom Selector Engines

Users can register custom selector engines:

```typescript
await playwright.selectors.register('tag', () => ({
  query(root, selector) {
    return root.querySelector(selector);
  },
  queryAll(root, selector) {
    return Array.from(root.querySelectorAll(selector));
  }
}));
// Usage: page.locator('tag=div')
```

Custom engines are serialized and injected into every page context. They run in the browser's JavaScript context alongside the built-in engines.

---

## 1.11 Auto-Waiting and Actionability

### The Core Innovation

Auto-waiting is arguably Playwright's most important architectural decision. Every action method (`click()`, `fill()`, `check()`, etc.) automatically waits for the target element to be **actionable** before performing the action.

### Actionability Checks

Before performing an action, Playwright checks:

| Check | Description | Actions |
|---|---|---|
| **Attached** | Element is in the DOM | All actions |
| **Visible** | Element has non-zero size and is not `visibility: hidden` or `display: none` | Most actions |
| **Stable** | Element's bounding box hasn't changed between two animation frames | click, hover |
| **Enabled** | Element is not `disabled` | click, fill, check, select |
| **Receives Events** | Element is not obscured by another element at the action point | click |
| **Editable** | Element is an editable input/textarea/contenteditable | fill |

### Auto-Waiting Algorithm (Pseudocode)

```
function performAction(locator, action, options):
    deadline = now() + options.timeout (default 30s)
    
    while now() < deadline:
        // Step 1: Resolve the selector to find the element
        element = resolveSelector(locator.selector)
        
        if element is null:
            wait for DOM mutation or timeout
            continue
        
        // Step 2: Check actionability
        checks = getRequiredChecks(action)
        
        for each check in checks:
            result = performCheck(element, check)
            if result.failed:
                log("Waiting for element to be " + check.name)
                wait for relevant event (animation frame, DOM mutation, style change)
                continue outer loop  // Re-resolve selector, element may have changed
        
        // Step 3: Perform the action
        try:
            executeAction(element, action)
            return success
        catch StaleElementError:
            // Element was removed between check and action
            continue  // Re-resolve and retry
        catch InterceptedError:
            // Another element received the event (overlay appeared)
            continue  // Re-check and retry
    
    throw TimeoutError("Action timed out waiting for element to be actionable")
```

### Stability Check Deep Dive

The stability check prevents clicking on elements that are mid-animation:

```
function checkStability(element):
    box1 = element.getBoundingClientRect()
    await requestAnimationFrame()
    box2 = element.getBoundingClientRect()
    
    if box1.x == box2.x AND box1.y == box2.y 
       AND box1.width == box2.width AND box1.height == box2.height:
        return STABLE
    else:
        return UNSTABLE  // Element is still moving
```

### Hit Target Verification

After computing the click point (center of element by default), Playwright verifies the element would actually receive the click:

```
function checkReceivesEvents(element, point):
    // Use document.elementFromPoint to check what's at the click coordinates
    hitElement = document.elementFromPoint(point.x, point.y)
    
    if hitElement == element:
        return true
    if element.contains(hitElement):
        return true  // Clicking a child is fine
    if hitElement is an overlay/modal:
        return false  // Something is blocking the element
    return false
```

### The Retry Loop and Event-Driven Waiting

Rather than polling on a fixed interval (which wastes CPU and introduces latency), Playwright uses **event-driven waiting**:

1. **MutationObserver**: Watches for DOM changes that might make the element appear/disappear
2. **requestAnimationFrame**: Watches for visual changes (position, size)
3. **Protocol events**: Watches for navigation, lifecycle changes
4. **Intersection Observer**: (In some cases) watches for visibility changes

When any of these events fire, the actionability checks are re-evaluated immediately.

---

## 1.12 Event-Driven Architecture and Lifecycle

### Event System Design

Playwright's internal event system is built on Node.js `EventEmitter` with several enhancements:

1. **Typed events**: Each class declares its event types for TypeScript safety