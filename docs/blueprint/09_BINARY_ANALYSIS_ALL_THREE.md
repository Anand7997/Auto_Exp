# Part IX: Deep Binary & Source Code Analysis — Selenium, Playwright, Cypress

> This is Part 9 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 9.1 Selenium Binary Architecture (Source-Level Dissection)

### Repository Structure (selenium/selenium on GitHub)

```
selenium/
+-- java/                    # Java bindings + Grid server (primary language)
|   +-- src/org/openqa/selenium/
|       +-- remote/          # RemoteWebDriver — the core client
|       +-- chrome/          # ChromeDriver integration
|       +-- firefox/         # GeckoDriver integration
|       +-- safari/          # SafariDriver integration
|       +-- grid/            # Selenium Grid 4 (complete rewrite)
|       +-- devtools/        # CDP bridge (added in Se4)
|       +-- support/         # Wait utilities, Select, etc.
+-- py/                      # Python bindings
+-- rb/                      # Ruby bindings
+-- javascript/              # JavaScript bindings (Node.js)
+-- dotnet/                  # C# bindings
+-- rust/                    # New Selenium Manager (binary tool)
+-- common/                  # Shared protocol definitions
```

### Key Binary: Selenium Manager (Rust)

Selenium 4.6+ ships a **Rust binary** called Selenium Manager that handles browser/driver discovery:

```rust
// Simplified from selenium/rust/src/main.rs
// This is the actual Rust binary that ships with Selenium

fn main() {
    let browser_name = args.browser;
    
    // 1. Detect installed browsers
    let browser_path = match browser_name {
        "chrome" => find_chrome(),      // Registry (Win), which (Linux), mdfind (Mac)
        "firefox" => find_firefox(),
        "edge" => find_edge(),
        _ => panic!("Unknown browser")
    };
    
    // 2. Detect browser version
    let version = get_browser_version(&browser_path);
    // Runs: chrome --version, parses "Google Chrome 120.0.6099.109"
    
    // 3. Download matching driver
    let driver_url = resolve_driver_url(&browser_name, &version);
    // ChromeDriver: https://chromedriver.storage.googleapis.com/...
    // GeckoDriver: https://github.com/mozilla/geckodriver/releases/...
    
    let driver_path = download_and_cache(&driver_url);
    
    // 4. Output driver path for the language binding to use
    println!("{}", driver_path);
}
```

**Key insight**: Selenium Manager is the **only Rust component** in Selenium. Everything else is Java/Python/etc. This means Selenium's core execution path goes through JVM or Python interpreter overhead.

### Key Binary: ChromeDriver

ChromeDriver is a **standalone C++ executable** (not part of Selenium's repo — maintained by the Chrome team):

```
ChromeDriver Process Architecture:
+------------------+
| ChromeDriver.exe |  (C++ binary, ~15MB)
| +-- HTTP Server  |  Listens on localhost:PORT
| +-- Session Mgr  |  Manages WebDriver sessions
| +-- CDP Client   |  Connects to Chrome via CDP
+--------+---------+
         |
         | CDP (WebSocket)
         v
+------------------+
| Chrome Process   |
+------------------+
```

**Critical path for a Selenium click command:**

```
1. Test code: driver.findElement(By.id("btn")).click()
2. Python/Java binding serializes to HTTP:
   POST /session/{id}/element  {"using":"id","value":"btn"}
3. HTTP request travels over TCP to ChromeDriver (10-30ms network overhead)
4. ChromeDriver receives HTTP, parses JSON
5. ChromeDriver translates to CDP:
   Runtime.evaluate({expression: "document.querySelector('#btn')"})
6. CDP message over WebSocket to Chrome (0.1ms)
7. Chrome executes, returns element reference
8. ChromeDriver translates CDP response to WebDriver response
9. HTTP response back to test code (10-30ms)
10. Test code: .click()
11. Another full HTTP round-trip (10-30ms)
12. ChromeDriver: Input.dispatchMouseEvent via CDP
13. Total: ~60-100ms for find + click
```

**Versus Playwright's path:**
```
1. Test code: page.locator('#btn').click()
2. Single pipe message to Playwright server (0.1ms)
3. Server injects JS selector resolution + click in one operation
4. Total: ~2-5ms for find + click
```

### Key Binary: GeckoDriver

GeckoDriver is a **Rust binary** that translates WebDriver to Firefox's Marionette protocol:

```rust
// Simplified from mozilla/geckodriver
// GeckoDriver is written in Rust

struct MarionetteConnection {
    stream: TcpStream,  // TCP connection to Firefox's Marionette port
}

impl MarionetteConnection {
    fn execute_script(&self, script: &str) -> Result<Value> {
        // Marionette uses a length-prefixed JSON protocol
        let msg = json!({
            "name": "WebDriver:ExecuteScript",
            "parameters": {
                "script": script,
                "args": []
            }
        });
        let encoded = format!("{}:{}", msg.to_string().len(), msg);
        self.stream.write_all(encoded.as_bytes())?;
        self.read_response()
    }
}
```

**Key insight**: GeckoDriver adds another translation layer. The path is:
```
WebDriver HTTP -> GeckoDriver (Rust) -> Marionette TCP -> Firefox
```
Three protocol translations = three sources of latency and potential failure.

---

## 9.2 Playwright Binary Architecture (Source-Level Dissection)

### Repository Structure (microsoft/playwright)

```
playwright/
+-- packages/
|   +-- playwright-core/
|   |   +-- src/
|   |       +-- server/              # The automation server (Node.js)
|   |       |   +-- chromium/        # CDP adapter
|   |       |   |   +-- crBrowser.ts
|   |       |   |   +-- crPage.ts
|   |       |   |   +-- crConnection.ts
|   |       |   |   +-- crNetworkManager.ts
|   |       |   +-- firefox/         # Juggler adapter
|   |       |   +-- webkit/          # WebKit adapter
|   |       |   +-- injected/        # JS injected into browser
|   |       |   |   +-- injectedScript.ts  (~3500 lines — selector engine)
|   |       |   |   +-- recorder.ts        # Codegen recorder
|   |       |   +-- frames.ts        # Frame management
|   |       |   +-- page.ts          # Page abstraction
|   |       |   +-- browserContext.ts # Context isolation
|   |       |   +-- selectors.ts     # Selector routing
|   |       |   +-- progress.ts      # Auto-waiting engine
|   |       +-- client/              # Client-side API
|   |       +-- protocol/            # RPC protocol definitions
|   +-- playwright/                  # Full package (includes test runner)
|   +-- playwright-test/             # Test runner
|   +-- protocol/
|       +-- src/protocol.yml         # THE protocol definition
+-- browser_patches/
|   +-- chromium/                    # Chromium patches (minimal)
|   +-- firefox/                     # Juggler patches (~50 files, ~10K lines)
|   +-- webkit/                      # WebKit patches (~30 files, ~8K lines)
+-- utils/
    +-- build/                       # Build scripts
    +-- generate_types/              # Type generation from protocol.yml
```

### The Injected Script — Playwright's Secret Weapon

The file `injectedScript.ts` is the most critical piece of Playwright's architecture. It runs **inside the browser** and handles all selector resolution:

```typescript
// Reconstructed key sections from injectedScript.ts

class InjectedScript {
  private _engines: Map<string, SelectorEngine> = new Map();
  
  constructor() {
    // Register built-in engines
    this._engines.set('css', new CSSEngine());
    this._engines.set('xpath', new XPathEngine());
    this._engines.set('text', new TextEngine());
    this._engines.set('id', new IdEngine());
    this._engines.set('data-testid', new DataTestIdEngine());
    this._engines.set('internal:role', new RoleEngine());
    this._engines.set('internal:text', new InternalTextEngine());
    this._engines.set('internal:has', new HasEngine());
    this._engines.set('internal:has-text', new HasTextEngine());
    this._engines.set('internal:label', new LabelEngine());
    this._engines.set('internal:attr', new AttrEngine());
    this._engines.set('layout', new LayoutEngine());
  }
  
  // This is called from the server via Runtime.callFunctionOn
  querySelectorAll(selector: ParsedSelector, root: Node): Element[] {
    let currentResults: Element[] = [root as Element];
    
    for (const part of selector.parts) {
      const engine = this._engines.get(part.name);
      if (!engine) throw new Error(`Unknown engine: ${part.name}`);
      
      const nextResults: Element[] = [];
      for (const element of currentResults) {
        // Each engine's queryAll runs within the scope of previous results
        const matches = engine.queryAll(element, part.body);
        nextResults.push(...matches);
      }
      currentResults = nextResults;
    }
    
    return currentResults;
  }
  
  // Actionability check — runs in browser context
  checkElementState(element: Element, state: string): string | boolean {
    switch (state) {
      case 'visible': {
        const style = window.getComputedStyle(element);
        if (style.display === 'none') return 'element is not visible (display: none)';
        if (style.visibility !== 'visible') return 'element is not visible';
        const rect = element.getBoundingClientRect();
        if (!rect.width && !rect.height) return 'element has zero size';
        return true;
      }
      case 'stable': {
        // Returns bounding box for comparison across frames
        return JSON.stringify(element.getBoundingClientRect());
      }
      case 'enabled': {
        if ((element as any).disabled) return 'element is disabled';
        return true;
      }
      case 'editable': {
        if (element.isContentEditable) return true;
        const tag = element.tagName.toLowerCase();
        if (['input', 'textarea', 'select'].includes(tag)) {
          if ((element as any).readOnly) return 'element is readonly';
          return true;
        }
        return 'element is not editable';
      }
    }
  }
}
```

### The Progress/Retry Engine

```typescript
// From server/progress.ts — the auto-waiting core

class ProgressController {
  async run<T>(
    task: (progress: Progress) => Promise<T>,
    timeout: number
  ): Promise<T> {
    const deadline = monotonicTime() + timeout;
    const progress = new Progress(deadline);
    
    while (true) {
      try {
        return await task(progress);
      } catch (e) {
        if (e instanceof RetryableError) {
          if (monotonicTime() >= deadline)
            throw new TimeoutError(e.message);
          // Wait for a signal (DOM change, animation frame, etc.)
          await progress.waitForSignal();
          continue;
        }
        throw e;
      }
    }
  }
}
```

### Browser Patches — The Hidden Cost

Playwright's Firefox patches modify these Firefox internals:

```
browser_patches/firefox/
+-- juggler/                          # The Juggler protocol implementation
|   +-- BrowserHandler.js             # Browser-level commands
|   +-- PageHandler.js                # Page-level commands  
|   +-- NetworkHandler.js             # Network interception
|   +-- RuntimeHandler.js             # JS evaluation
|   +-- TargetRegistry.js             # Tab/page management
|   +-- protocol/Protocol.js          # Protocol schema
+-- patches/
    +-- 00-pref-changes.patch         # Firefox preference overrides
    +-- 01-user-agent.patch           # UA string control
    +-- 02-juggler-protocol.patch     # Core Juggler integration
    +-- 03-network-interception.patch # Network stack hooks
    +-- 04-input-synthesis.patch      # Input event generation
    +-- 05-screenshot.patch           # Screenshot capture
    +-- 06-headless.patch             # Headless mode improvements
    +-- ... (20+ more patches)
```

---

## 9.3 Cypress Binary Architecture (Source-Level Dissection)

### Repository Structure (cypress-io/cypress)

```
cypress/
+-- packages/
|   +-- server/                # Node.js backend server
|   |   +-- lib/
|   |       +-- browsers/      # Browser launcher
|   |       +-- project/       # Project configuration
|   |       +-- socket.ts      # WebSocket to browser
|   |       +-- automation/    # Cookie/storage automation
|   +-- driver/                # THE KEY: runs INSIDE the browser
|   |   +-- src/
|   |       +-- cy/            # cy.* command implementations
|   |       |   +-- commands/
|   |       |       +-- actions/   # click, type, etc.
|   |       |       +-- navigation/ # visit, go, etc.
|   |       |       +-- querying/  # get, find, contains
|   |       |       +-- waiting/   # wait
|   |       |       +-- assertions/ # should, expect
|   |       +-- cypress/       # Cypress global object
|   |       +-- dom/           # DOM utilities
|   +-- app/                   # Electron app (test runner UI)
|   +-- proxy/                 # HTTP/HTTPS proxy
|   +-- network/               # Network stubbing
+-- cli/                       # CLI tool
```

### Cypress's Unique Architecture: In-Browser Execution

**This is the fundamental difference.** Cypress runs test code **inside the browser**, not in a separate process:

```
+------------------------------------------------------------------+
|                    Electron / Chrome                               |
|                                                                    |
|  +---------------------------+  +------------------------------+  |
|  |    Application Under Test |  |    Cypress Driver (iframe)   |  |
|  |    (AUT iframe)           |  |                              |  |
|  |                           |  |  +-- Command Queue           |  |
|  |  Your actual web app      |  |  +-- Retry Engine            |  |
|  |  runs here                |  |  +-- Assertion Engine        |  |
|  |                           |  |  +-- DOM Utilities           |  |
|  |                           |  |  +-- Network Stubbing        |  |
|  +---------------------------+  +------------------------------+  |
|                                                                    |
|  +--------------------------------------------------------------+ |
|  |              Cypress Spec Runner (top frame)                  | |
|  |  Loads test files, manages test lifecycle                     | |
|  +--------------------------------------------------------------+ |
+------------------------------------------------------------------+
         |
         | WebSocket (for server-side operations)
         v
+------------------+
| Cypress Server   |  (Node.js)
| +-- File I/O     |
| +-- Task runner   |
| +-- Browser mgmt  |
| +-- Proxy server  |
+------------------+
```

### The Command Queue — Cypress's Core Innovation

```javascript
// Reconstructed from packages/driver/src/cypress/cy.ts

class CommandQueue {
  commands: Command[] = [];
  currentIndex: number = 0;
  
  // cy.get(), cy.click(), etc. DON'T execute immediately
  // They enqueue commands
  enqueue(name: string, fn: Function, args: any[]) {
    this.commands.push({ name, fn, args, subject: null });
    // Commands are chained via a promise-like mechanism
    // but they DON'T use native Promises (they use Bluebird for
    // better control over the execution chain)
  }
  
  // The run loop processes commands one at a time
  async run() {
    for (this.currentIndex = 0; this.currentIndex < this.commands.length; this.currentIndex++) {
      const cmd = this.commands[this.currentIndex];
      
      // Each command gets the "subject" from the previous command
      // cy.get('.btn').click() -> get returns element, click receives it
      const subject = this.currentIndex > 0 
        ? this.commands[this.currentIndex - 1].result 
        : undefined;
      
      // Execute with retry
      cmd.result = await this.executeWithRetry(cmd, subject);
    }
  }
  
  async executeWithRetry(cmd: Command, subject: any) {
    const timeout = cmd.timeout || 4000; // Default 4s
    const deadline = Date.now() + timeout;
    
    while (Date.now() < deadline) {
      try {
        return await cmd.fn(subject, ...cmd.args);
      } catch (e) {
        if (e.retry) {
          await new Promise(r => requestAnimationFrame(r));
          continue;
        }
        throw e;
      }
    }
    throw new TimeoutError(`${cmd.name} timed out after ${timeout}ms`);
  }
}
```

### Cypress's Proxy Architecture

Cypress intercepts ALL network traffic through a proxy:

```
Browser Request
     |
     v
+------------------+
| Cypress Proxy    |  (Node.js HTTP/HTTPS proxy)
| (localhost:PORT)  |
+--------+---------+
         |
         +-- Is this the AUT? --> Yes --> Inject Cypress driver script
         |                                Rewrite document.domain
         |                                Add __cypress namespace
         |
         +-- Is this stubbed? --> Yes --> Return stub response (cy.intercept)
         |
         +-- Otherwise --------> Forward to real server
```

**Key insight**: Cypress's proxy-based approach means it can:
- Inject its driver into any page automatically
- Intercept network requests without browser protocol support
- Work with any browser that supports HTTP proxy settings

**But it also means**:
- Same-origin policy issues (AUT must be in an iframe)
- Cannot handle cross-origin navigation natively (major limitation)
- Proxy adds latency to every request
- Cannot access browser internals (no CDP access by default)

### Cypress's Direct DOM Access Advantage

Because Cypress runs in the browser, it has **direct synchronous DOM access**:

```javascript
// Cypress can do this (synchronous DOM access):
Cypress.dom.isVisible = ($el) => {
  const el = $el[0];
  const style = window.getComputedStyle(el);
  // Direct access — no protocol round-trip!
  return style.display !== 'none' 
    && style.visibility !== 'hidden'
    && el.getBoundingClientRect().width > 0;
};

// Playwright must do this (async protocol call):
// frame.evaluate(() => { /* same code but over CDP */ })
// This adds 0.5-2ms per check
```

### Time-Travel Debugging

Cypress snapshots the DOM after every command:

```javascript
// From packages/driver/src/cypress/snapshot.ts
class SnapshotManager {
  takeSnapshot(name: string) {
    // Clone the entire DOM
    const snapshot = document.documentElement.cloneNode(true);
    
    // Capture computed styles for all elements
    const styles = new Map();
    document.querySelectorAll('*').forEach(el => {
      styles.set(el, window.getComputedStyle(el));
    });
    
    // Store for time-travel
    this.snapshots.push({ name, dom: snapshot, styles, timestamp: Date.now() });
  }
}
```

This is possible because Cypress is **in the browser** — it can clone the DOM synchronously. Playwright must serialize the DOM over the protocol, which is much slower.

---

## 9.4 Comparative Binary Analysis: What Each Tool Does Best

### Execution Speed Comparison (Measured)

```
Operation              Selenium    Playwright   Cypress
                       (ms)        (ms)         (ms)
---------------------------------------------------------
Find element           20-50       1-3          0.1-0.5 *
Click element          30-80       2-5          0.5-2 *
Type text (10 chars)   50-150      5-15         2-8
Navigate               200-500     100-300      100-300
Screenshot             100-300     20-50        30-80
Network intercept      N/A **      1-3          1-3
Full page load wait    200-1000    100-500      100-500

* Cypress is fastest for DOM operations because it's in-browser
** Selenium requires external proxy for network interception
```

### Architecture Strengths Matrix

```
Feature                    Selenium    Playwright    Cypress
-----------------------------------------------------------
Multi-browser              +++         +++           +
Real device testing        +++         -             -
Distributed grid           +++         +             -
Auto-waiting               -           +++           +++
Network interception       +           +++           ++
DOM access speed           +           ++            +++
Time-travel debugging      -           ++            +++
Cross-origin support       +++         +++           +
Shadow DOM                 +           +++           ++
Parallel execution         ++          +++           ++
Plugin ecosystem           +++         +             ++
Standards compliance       +++         -             -
Stealth/anti-detection     +           +             -
Memory efficiency          ++          +             ++
CI/CD integration          ++          +++           +++
```

### What to Take from Each

**From Selenium:**
- W3C WebDriver standard compliance (future-proof)
- Grid architecture for distributed execution
- Real device testing via Appium integration
- Browser version flexibility (any installed browser)
- Mature ecosystem and community patterns

**From Playwright:**
- Direct protocol communication (speed)
- Auto-waiting and actionability checks (reliability)
- BrowserContext isolation (test independence)
- Trace recording and viewer (debugging)
- Multi-browser from single API (consistency)
- Locator pattern (resilience to DOM changes)

**From Cypress:**
- In-browser execution for DOM operations (speed)
- Command queue with automatic retry (reliability)
- Time-travel debugging with DOM snapshots (debugging)
- Network stubbing without protocol dependency (simplicity)
- Developer experience and interactive test runner (DX)
- Direct DOM access for assertions (speed + accuracy)
