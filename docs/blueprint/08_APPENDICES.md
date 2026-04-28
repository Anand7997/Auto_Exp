# Appendix A: Architecture Diagrams (Text)
# Appendix B: Critical Pseudocode

> This is Part 8 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

# Appendix A: Architecture Diagrams

## A.1 Playwright Full Architecture Diagram

```
+=========================================================================+
|                         USER LAYER                                       |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | TypeScript API   |  | Python API       |  | Java / C# API   |        |
|  | (native)         |  | (generated)      |  | (generated)     |        |
|  +--------+---------+  +--------+---------+  +--------+---------+        |
|           |                      |                      |                |
+=========================================================================+
|                         RPC LAYER                                        |
|                                                                          |
|           +----------------------------------------------+               |
|           |        Playwright Protocol (JSON-RPC)        |               |
|           |        Defined in protocol.yml               |               |
|           |        Transport: Pipe | WebSocket           |               |
|           +----------------------+-----------------------+               |
|                                  |                                       |
+=========================================================================+
|                         SERVER LAYER (Node.js)                           |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Dispatcher                                      |  |
|  |  Routes protocol messages to the correct object handler           |  |
|  +-------------------------------------------------------------------+  |
|           |                    |                    |                     |
|  +--------v--------+  +-------v--------+  +--------v--------+           |
|  | BrowserType     |  | Browser        |  | BrowserContext   |           |
|  | (launcher)      |  | (process mgr)  |  | (isolation)      |           |
|  +-----------------+  +----------------+  +-----------------+           |
|                                |                    |                     |
|                        +-------v--------+  +--------v--------+           |
|                        | Page           |  | Route           |           |
|                        | +-- Frame[]    |  | (network        |           |
|                        | +-- Worker[]   |  |  interception)  |           |
|                        +-------+--------+  +-----------------+           |
|                                |                                         |
|  +-------------------------------------------------------------------+  |
|  |                    Selector Engine                                 |  |
|  |  CSS | XPath | Text | Role | TestId | Layout | Custom            |  |
|  |  Injected into browser as JavaScript                              |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Auto-Waiting Engine                             |  |
|  |  Actionability checks: visible, stable, enabled, receives events  |  |
|  |  Retry loop with event-driven waiting                             |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
+=========================================================================+
|                         PROTOCOL ADAPTER LAYER                           |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | Chromium Adapter  |  | Firefox Adapter  |  | WebKit Adapter   |        |
|  |                   |  |                  |  |                  |        |
|  | crBrowser.ts      |  | ffBrowser.ts     |  | wkBrowser.ts     |        |
|  | crPage.ts         |  | ffPage.ts        |  | wkPage.ts        |        |
|  | crConnection.ts   |  | ffConnection.ts  |  | wkConnection.ts  |        |
|  | crNetworkMgr.ts   |  | ffNetworkMgr.ts  |  | wkInterceptor.ts |        |
|  +--------+---------+  +--------+---------+  +--------+---------+        |
|           |                      |                      |                |
+=========================================================================+
|                         TRANSPORT LAYER                                  |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | WebSocket        |  | Pipe (stdin/out) |  | Electron IPC     |        |
|  | (remote)         |  | (local, default) |  | (Electron apps)  |        |
|  +--------+---------+  +--------+---------+  +--------+---------+        |
|           |                      |                      |                |
+=========================================================================+
|                         BROWSER LAYER                                    |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | Chromium         |  | Firefox          |  | WebKit           |        |
|  | (bundled build)  |  | (patched with    |  | (patched with    |        |
|  |                  |  |  Juggler)        |  |  automation APIs)|        |
|  | Protocol: CDP    |  | Protocol: Juggler|  | Protocol: WIP    |        |
|  +------------------+  +------------------+  +------------------+        |
+=========================================================================+
```

## A.2 Nexus Engine Full Architecture Diagram

```
+=========================================================================+
|                         USER LAYER                                       |
|                                                                          |
|  +----------+ +----------+ +------+ +------+ +------+ +------+ +------+ |
|  |TypeScript| | Python   | | Java | | C#   | | Go   | | Ruby | | DSL  | |
|  |(napi-rs) | | (PyO3)   | | (JNI)| |(P/I) | |(CGo) | |(FFI) | |      | |
|  +----+-----+ +----+-----+ +--+---+ +--+---+ +--+---+ +--+---+ +--+---+|
|       |             |          |        |        |        |        |     |
|       +------+------+----+-----+--------+--------+--------+--------+    |
|              |            |                                              |
|              v            v                                              |
|  +-------------------+  +-------------------+                            |
|  | Programmatic API  |  | DSL Compiler      |                            |
|  | (Rust core FFI)   |  | (Tree-sitter)     |                            |
|  +--------+----------+  +--------+----------+                            |
|           |                       |                                      |
+=========================================================================+
|                         CORE ENGINE (Rust)                               |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Command Router                                  |  |
|  |  Receives commands, routes to appropriate subsystem               |  |
|  +-------------------------------------------------------------------+  |
|       |          |           |           |           |                    |
|  +----v---+ +----v----+ +---v----+ +----v----+ +----v----+              |
|  |Browser | |Selector | |Action  | |Network  | |Trace    |              |
|  |Manager | |Engine   | |Engine  | |Intercept| |Recorder |              |
|  +----+---+ +----+----+ +---+----+ +----+----+ +----+----+              |
|       |          |           |           |           |                    |
|  +----v---+ +----v----+ +---v----+ +----v----+ +----v----+              |
|  |Context | |Self-    | |Auto-   | |Route    | |Snapshot |              |
|  |Pool    | |Healing  | |Waiting | |Matcher  | |Manager  |              |
|  +--------+ +----+----+ +--------+ +---------+ +---------+              |
|                  |                                                        |
|  +-------------------------------------------------------------------+  |
|  |                    Plugin System                                   |  |
|  |  +----------+ +----------+ +----------+ +----------+              |  |
|  |  |Protocol  | |Selector  | |Action    | |Reporter  |              |  |
|  |  |Plugins   | |Plugins   | |Plugins   | |Plugins   |              |  |
|  |  +----------+ +----------+ +----------+ +----------+              |  |
|  |  WASM Sandbox | Native (trusted)                                  |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Observability Layer                             |  |
|  |  OpenTelemetry Tracing | Prometheus Metrics | Structured Logging  |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Anti-Detection Layer                            |  |
|  |  Fingerprint Normalizer | Behavioral Humanizer | TLS Manager      |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Memory Management                              |  |
|  |  Context Pool | Memory Monitor | Handle Tracker | Event Throttle |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Connection Resilience                          |  |
|  |  Health Monitor | State Snapshot | Reconnection | Command Replay  |  |
|  +-------------------------------------------------------------------+  |
|                                                                          |
+=========================================================================+
|                         PROTOCOL ADAPTER LAYER                           |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | CDP Adapter      |  | BiDi Adapter     |  | Nexus Protocol   |        |
|  | (Chromium/Edge)  |  | (W3C Standard)   |  | (Custom Agent)   |        |
|  +--------+---------+  +--------+---------+  +--------+---------+        |
|           |                      |                      |                |
+=========================================================================+
|                         DEVICE LAYER                                     |
|                                                                          |
|  +------------------+  +------------------+  +------------------+        |
|  | Desktop Browsers |  | iOS Devices      |  | Android Devices  |        |
|  | Chrome, FF, WK   |  | Safari (WDA)     |  | Chrome (ADB)     |        |
|  +------------------+  +------------------+  +------------------+        |
+=========================================================================+
|                         GRID LAYER (Optional)                            |
|                                                                          |
|  +-------------------------------------------------------------------+  |
|  |                    Grid Controller                                 |  |
|  |  Router | Scheduler | Registry | Queue | Auto-Scaler             |  |
|  +-------------------------------------------------------------------+  |
|       |              |              |              |                      |
|  +----v----+   +-----v-----+  +----v----+   +-----v-----+              |
|  | Node 1  |   | Node 2    |  | Node 3  |   | Node N    |              |
|  | (Linux) |   | (macOS)   |  | (Win)   |   | (Device)  |              |
|  +---------+   +-----------+  +---------+   +-----------+              |
+=========================================================================+
```

## A.3 Command Execution Flow Diagram

```
User calls page.locator("button").click()
         |
         v
+------------------+
| Locator.click()  |  (Language binding)
+--------+---------+
         |
         v
+------------------+
| Command Creation |  Command { op: Click, selector: "button", timeout: 30s }
+--------+---------+
         |
         v
+------------------+
| Plugin Pipeline  |  before_action hooks (anti-detection, logging, etc.)
+--------+---------+
         |
         v
+------------------+
| Trace: Before    |  Capture screenshot, DOM snapshot
+--------+---------+
         |
         v
+------------------+
| Selector Resolve |  Inject JS into browser, find element matching "button"
+--------+---------+
         |
    +----+----+
    |         |
    v         v
 Found    Not Found
    |         |
    |    +----v-----------+
    |    | Self-Healing   |  Try alternatives, DOM diff, ML matching
    |    +----+-----------+
    |         |
    |    +----+----+
    |    |         |
    |    v         v
    | Healed    Failed
    |    |         |
    |    |    +----v-----------+
    |    |    | Wait for DOM   |  MutationObserver, retry until timeout
    |    |    | mutation       |
    |    |    +----+-----------+
    |    |         |
    v    v         v
+------------------+
| Actionability    |  Check: visible, stable, enabled, receives events
| Checks           |
+--------+---------+
         |
    +----+----+
    |         |
    v         v
 Passes    Fails
    |         |
    |    +----v-----------+
    |    | Wait for       |  requestAnimationFrame, style changes
    |    | condition      |
    |    +----------------+
    |         |
    v         v
+------------------+
| Execute Action   |  Input.dispatchMouseEvent (via protocol adapter)
+--------+---------+
         |
    +----+----+
    |         |
    v         v
 Success   Error
    |         |
    |    +----v-----------+
    |    | Retry?         |  StaleElement -> retry, Intercepted -> retry
    |    +----+-----------+
    |         |
    v         v
+------------------+
| Trace: After     |  Capture screenshot, DOM snapshot
+--------+---------+
         |
         v
+------------------+
| Plugin Pipeline  |  after_action hooks
+--------+---------+
         |
         v
+------------------+
| Observability    |  Record metrics, span, log
+--------+---------+
         |
         v
+------------------+
| Return Result    |  Success or TimeoutError
+------------------+
```

## A.4 Selector Resolution Pipeline

```
Input: "role=button >> text=Submit"
         |
         v
+------------------+
| Parse Selector   |  Split by ">>" into segments
+--------+---------+
         |
         v
Segments: ["role=button", "text=Submit"]
         |
         v
+------------------+
| Resolve Segment 1|  engine="role", value="button"
| (role=button)    |
+--------+---------+
         |
         v
+------------------+
| Query AX Tree    |  Find all elements with role="button"
+--------+---------+
         |
         v
Results: [<button>Save</button>, <button>Submit</button>, <button>Cancel</button>]
         |
         v
+------------------+
| Resolve Segment 2|  engine="text", value="Submit"
| (text=Submit)    |  Scope: within results of segment 1
+--------+---------+
         |
         v
+------------------+
| Text Match       |  Check textContent of each candidate
+--------+---------+
         |
         v
Results: [<button>Submit</button>]
         |
         v
+------------------+
| Strictness Check |  Exactly 1 result? Good.
|                  |  0 results? Error (or self-heal)
|                  |  >1 results? Error (ambiguous)
+--------+---------+
         |
         v
Return: ElementHandle for <button>Submit</button>
```

## A.5 Grid Session Lifecycle

```
Client                Grid Controller           Node              Browser
  |                        |                      |                  |
  |-- CreateSession ------>|                      |                  |
  |   {browser: chrome}    |                      |                  |
  |                        |-- FindNodes -------->|                  |
  |                        |<-- NodeList ---------|                  |
  |                        |                      |                  |
  |                        |-- ScoreNodes         |                  |
  |                        |   (load, caps,       |                  |
  |                        |    history)           |                  |
  |                        |                      |                  |
  |                        |-- CreateSession ---->|                  |
  |                        |                      |-- Launch ------->|
  |                        |                      |<-- WS endpoint --|
  |                        |                      |                  |
  |                        |<-- SessionCreated ---|                  |
  |<-- SessionHandle ------|                      |                  |
  |   {wsUrl, sessionId}   |                      |                  |
  |                        |                      |                  |
  |== Direct WebSocket connection to Node ========|                  |
  |                                               |                  |
  |-- page.goto("...") =========================>|-- CDP/BiDi ----->|
  |<-- response <=================================|<-- response -----|
  |                                               |                  |
  |-- session.close() =========================>|-- close --------->|
  |                                               |                  |
  |                        |<-- SessionEnded -----|                  |
  |                        |-- UpdateMetrics      |                  |
```

---

# Appendix B: Critical Pseudocode

## B.1 Complete Auto-Waiting Engine

```
class AutoWaitingEngine:
    
    function performActionWithWaiting(frame, selector, action, options):
        timeout = options.timeout or DEFAULT_TIMEOUT (30000ms)
        deadline = currentTime() + timeout
        lastError = null
        attemptCount = 0
        
        // Set up DOM mutation observer for efficient waiting
        mutationPromise = frame.evaluate("""
            new Promise(resolve => {
                const observer = new MutationObserver(() => resolve());
                observer.observe(document, { 
                    childList: true, subtree: true, 
                    attributes: true, characterData: true 
                });
                // Also resolve on animation frame for position changes
                requestAnimationFrame(() => resolve());
            })
        """)
        
        while currentTime() < deadline:
            attemptCount++
            
            try:
                // PHASE 1: Element Resolution
                elementHandle = frame.querySelector(selector)
                
                if elementHandle is null:
                    lastError = ElementNotFoundError(selector)
                    // Wait for DOM change or short timeout
                    await race(mutationPromise, sleep(100ms))
                    mutationPromise = resetMutationObserver(frame)
                    continue
                
                // PHASE 2: Actionability Checks
                checks = getChecksForAction(action)
                // checks might be: [visible, stable, enabled, receivesEvents]
                
                allPassed = true
                for check in checks:
                    result = performActionabilityCheck(frame, elementHandle, check)
                    
                    if not result.passed:
                        lastError = ActionabilityError(check.name, result.reason)
                        allPassed = false
                        
                        // Wait for the specific condition to change
                        if check == "visible":
                            await race(
                                waitForStyleChange(frame, elementHandle),
                                mutationPromise,
                                sleep(100ms)
                            )
                        elif check == "stable":
                            await nextAnimationFrame(frame)
                        elif check == "enabled":
                            await race(
                                waitForAttributeChange(frame, elementHandle, "disabled"),
                                sleep(100ms)
                            )
                        elif check == "receivesEvents":
                            await race(
                                mutationPromise,
                                sleep(100ms)
                            )
                        
                        mutationPromise = resetMutationObserver(frame)
                        break  // Re-resolve selector (element may have changed)
                
                if not allPassed:
                    continue
                
                // PHASE 3: Action Execution
                try:
                    result = executeAction(frame, elementHandle, action, options)
                    
                    // PHASE 4: Post-Action Verification
                    if action.requiresNavigation:
                        await waitForNavigation(frame, options.waitUntil)
                    
                    return ActionResult.success(result)
                    
                catch StaleElementError:
                    // Element was removed between check and action
                    lastError = StaleElementError(selector)
                    continue  // Will re-resolve
                    
                catch ElementInterceptedError as e:
                    // Another element received the event
                    lastError = e
                    // Wait briefly for overlay to disappear
                    await sleep(100ms)
                    continue
                    
                catch NavigationError as e:
                    // Navigation happened during action
                    lastError = e
                    // Wait for navigation to complete
                    await waitForNavigation(frame, "load")
                    continue
                    
            catch FrameDetachedError:
                throw FrameDetachedError("Frame was removed during action")
                
            catch ConnectionClosedError:
                throw ConnectionClosedError("Browser connection lost")
        
        // Timeout reached
        throw TimeoutError(
            message: "Action '${action.name}' on '${selector}' timed out after ${timeout}ms",
            lastError: lastError,
            attemptCount: attemptCount,
            selector: selector,
            action: action.name
        )
    
    function performActionabilityCheck(frame, element, check):
        switch check:
            case "attached":
                return frame.evaluate("""
                    (element) => document.contains(element)
                """, element)
                
            case "visible":
                return frame.evaluate("""
                    (element) => {
                        const style = getComputedStyle(element);
                        if (style.display === 'none') return { passed: false, reason: 'display:none' };
                        if (style.visibility === 'hidden') return { passed: false, reason: 'visibility:hidden' };
                        if (style.opacity === '0') return { passed: false, reason: 'opacity:0' };
                        const rect = element.getBoundingClientRect();
                        if (rect.width === 0 && rect.height === 0) 
                            return { passed: false, reason: 'zero size' };
                        return { passed: true };
                    }
                """, element)
                
            case "stable":
                box1 = frame.evaluate("e => e.getBoundingClientRect().toJSON()", element)
                await nextAnimationFrame(frame)
                box2 = frame.evaluate("e => e.getBoundingClientRect().toJSON()", element)
                
                if box1 == box2:
                    return { passed: true }
                else:
                    return { passed: false, reason: "element is moving" }
                
            case "enabled":
                return frame.evaluate("""
                    (element) => {
                        if (element.disabled) return { passed: false, reason: 'disabled attribute' };
                        if (element.getAttribute('aria-disabled') === 'true')
                            return { passed: false, reason: 'aria-disabled' };
                        return { passed: true };
                    }
                """, element)
                
            case "receivesEvents":
                point = getClickPoint(frame, element)
                return frame.evaluate("""
                    (element, x, y) => {
                        const hit = document.elementFromPoint(x, y);
                        if (!hit) return { passed: false, reason: 'no element at point' };
                        if (hit === element) return { passed: true };
                        if (element.contains(hit)) return { passed: true };
                        return { 
                            passed: false, 
                            reason: 'intercepted by ' + hit.tagName + '.' + hit.className 
                        };
                    }
                """, element, point.x, point.y)
                
            case "editable":
                return frame.evaluate("""
                    (element) => {
                        if (element.isContentEditable) return { passed: true };
                        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName)) {
                            if (element.readOnly) return { passed: false, reason: 'readonly' };
                            if (element.disabled) return { passed: false, reason: 'disabled' };
                            return { passed: true };
                        }
                        return { passed: false, reason: 'not an editable element' };
                    }
                """, element)
```

## B.2 Self-Healing Selector Resolution

```
class SelfHealingResolver:
    
    function resolve(frame, selector, healingConfig):
        // Step 1: Try original selector
        elements = frame.querySelectorAll(selector)
        
        if elements.length == 1:
            // Perfect match - record snapshot for future healing
            snapshot = captureElementSnapshot(frame, elements[0])
            selectorHistory.record(selector, snapshot)
            return elements[0]
        
        if elements.length > 1:
            // Ambiguous - try to narrow down
            return disambiguate(frame, selector, elements)
        
        // elements.length == 0 - selector is broken
        if not healingConfig.enabled:
            throw ElementNotFoundError(selector)
        
        log.warn("Selector failed, attempting self-healing: " + selector)
        
        // Step 2: Get last known element snapshot
        lastSnapshot = selectorHistory.getLastSnapshot(selector)
        if lastSnapshot is null:
            throw ElementNotFoundError(selector, "No healing history available")
        
        // Step 3: Generate alternative selectors from snapshot
        alternatives = generateAlternatives(lastSnapshot)
        // alternatives might be:
        // [
        //   { selector: 'data-testid=submit-btn', priority: 1 },
        //   { selector: 'role=button[name="Submit"]', priority: 2 },
        //   { selector: 'text=Submit', priority: 3 },
        //   { selector: 'css=form > button:last-child', priority: 4 },
        // ]
        
        for alt in alternatives sorted by priority:
            elements = frame.querySelectorAll(alt.selector)
            
            if elements.length == 1:
                // Verify identity using ML model
                currentSnapshot = captureElementSnapshot(frame, elements[0])
                confidence = identityModel.predict(lastSnapshot, currentSnapshot)
                
                if confidence > healingConfig.confidenceThreshold (default 0.85):
                    log.info("Healed selector: " + selector + " -> " + alt.selector 
                             + " (confidence: " + confidence + ")")
                    
                    // Record the healing event
                    healingHistory.record({
                        originalSelector: selector,
                        healedSelector: alt.selector,
                        confidence: confidence,
                        timestamp: now(),
                        snapshotBefore: lastSnapshot,
                        snapshotAfter: currentSnapshot,
                    })
                    
                    // Update selector history
                    selectorHistory.record(alt.selector, currentSnapshot)
                    
                    return elements[0]
        
        // Step 4: DOM diffing as last resort
        currentDom = frame.getDomSnapshot()
        previousDom = selectorHistory.getLastDomSnapshot()
        
        if previousDom is not null:
            candidates = domDiffer.findSimilarElements(lastSnapshot, currentDom)
            
            for candidate in candidates:
                confidence = identityModel.predict(lastSnapshot, candidate.snapshot)
                
                if confidence > healingConfig.confidenceThreshold * 0.9:
                    // Slightly lower threshold for DOM diff results
                    healedSelector = generateSelectorFor(candidate)
                    
                    log.info("Healed via DOM diff: " + selector + " -> " + healedSelector
                             + " (confidence: " + confidence + ")")
                    
                    healingHistory.record({
                        originalSelector: selector,
                        healedSelector: healedSelector,
                        confidence: confidence,
                        method: "dom_diff",
                        timestamp: now(),
                    })
                    
                    return candidate.element
        
        // Step 5: All healing attempts failed
        throw SelectorHealingFailedError(
            selector: selector,
            attemptedAlternatives: alternatives,
            domChangeSummary: domDiffer.summarize(previousDom, currentDom),
            suggestion: generateHumanReadableSuggestion(lastSnapshot, currentDom)
        )
    
    function captureElementSnapshot(frame, element):
        return frame.evaluate("""
            (element) => ({
                tagName: element.tagName.toLowerCase(),
                id: element.id || null,
                classList: Array.from(element.classList),
                textContent: element.textContent?.trim()?.substring(0, 200) || null,
                ariaRole: element.getAttribute('role') || element.computedRole,
                ariaName: element.getAttribute('aria-label') || element.computedName,
                testId: element.getAttribute('data-testid') || 
                        element.getAttribute('data-test-id') || null,
                attributes: Object.fromEntries(
                    Array.from(element.attributes)
                        .filter(a => !['style', 'class', 'id'].includes(a.name))
                        .map(a => [a.name, a.value])
                ),
                boundingBox: element.getBoundingClientRect().toJSON(),
                siblingIndex: Array.from(element.parentElement?.children || [])
                    .indexOf(element),
                depth: getDepth(element),
                parentTag: element.parentElement?.tagName?.toLowerCase() || null,
                childCount: element.children.length,
                isVisible: isElementVisible(element),
                href: element.href || null,
                src: element.src || null,
                type: element.type || null,
                name: element.name || null,
                placeholder: element.placeholder || null,
            })
        """, element)
```

## B.3 Network Interception Pipeline

```
class NetworkInterceptor:
    routes: OrderedList<Route>  // Last added = highest priority
    
    function onRequestIntercepted(protocolEvent):
        request = Request.fromProtocol(protocolEvent)
        
        // Find matching route (reverse order = last registered first)
        for route in routes.reversed():
            if route.matches(request):
                // Create Route handler context
                routeContext = RouteContext(
                    request: request,
                    protocolRequestId: protocolEvent.requestId,
                    adapter: protocolAdapter,
                )
                
                try:
                    // Call user's route handler
                    await route.handler(routeContext)
                    
                    // Check if handler took an action
                    if routeContext.wasHandled():
                        return  // Request was fulfilled, continued, or aborted
                    
                    // Handler didn't act - fall through to next route
                    continue
                    
                catch error:
                    log.error("Route handler error: " + error)
                    // Continue request on handler error
                    protocolAdapter.continueRequest(protocolEvent.requestId)
                    return
        
        // No matching route - continue request normally
        protocolAdapter.continueRequest(protocolEvent.requestId)
    
    class RouteContext:
        handled: bool = false
        
        async function fulfill(response):
            this.handled = true
            await adapter.fulfillRequest(this.protocolRequestId, {
                status: response.status or 200,
                headers: response.headers or {},
                body: encodeBody(response.body),
            })
        
        async function continue(overrides):
            this.handled = true
            await adapter.continueRequest(this.protocolRequestId, {
                url: overrides.url,
                method: overrides.method,
                headers: mergeHeaders(this.request.headers, overrides.headers),