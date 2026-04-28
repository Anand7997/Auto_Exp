# Part IV: Next-Generation Browser Automation Engine — Engineering Plan

> This is Part 4 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## Engine Name: **Nexus** (working title)

### Design Philosophy

1. **Protocol-polyglot**: Support CDP, WebDriver BiDi, and a custom extensible protocol simultaneously
2. **Zero-flake by design**: Every operation is idempotent, retryable, and self-healing
3. **Scale-native**: Distributed execution is a first-class concern, not an afterthought
4. **Observable by default**: Every operation produces telemetry without opt-in
5. **Stealth-capable**: Anti-detection is built into the core, not bolted on
6. **Plugin-first**: Core is minimal; capabilities are delivered via plugins

### Technology Stack Overview

| Component | Technology | Rationale |
|---|---|---|
| Core Runtime | Rust | Memory safety, zero-cost abstractions, async runtime (tokio), no GC pauses |
| Protocol Layer | Rust + Protocol Buffers | High-performance serialization, schema evolution |
| Plugin System | Rust (dynamic loading) + WASM | Safe sandboxed plugins, language-agnostic |
| Language Bindings | Generated from IDL | TypeScript, Python, Java, C#, Go, Ruby |
| Selector Engine | Rust (core) + JS (in-browser) | Performance-critical path in Rust, DOM access in JS |
| Grid/Orchestrator | Rust + gRPC | Low-latency distributed communication |
| Visual Testing | Rust (image processing) | SIMD-accelerated pixel comparison |
| Observability | OpenTelemetry | Industry standard, vendor-neutral |
| DSL | Tree-sitter parser | Fast, incremental parsing for the human-readable DSL |
| Storage | SQLite (local) + PostgreSQL (grid) | Embedded for local, relational for distributed |

---

## 4.1 Protocol Layer Design

### Multi-Protocol Architecture

```
                    +---------------------------+
                    |     Nexus Core Engine      |
                    |  (Protocol-Agnostic Layer) |
                    +---------------------------+
                    |    Unified Command Model   |
                    +-------------+-------------+
                                  |
              +-------------------+-------------------+
              |                   |                   |
    +---------v--------+ +-------v--------+ +--------v--------+
    | CDP Adapter      | | BiDi Adapter   | | Nexus Protocol  |
    | (Chrome/Edge)    | | (W3C Standard) | | (Custom/Ext.)   |
    +------------------+ +----------------+ +-----------------+
              |                   |                   |
              v                   v                   v
         Chromium            Firefox/Chrome       Any Browser
                             (BiDi-capable)      (with Nexus agent)
```

### Unified Command Model

Every browser operation is represented as a `Command` in the unified model:

```rust
/// Core command representation - protocol-agnostic
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Command {
    pub id: CommandId,
    pub target: TargetRef,        // Which browser/context/page/frame
    pub operation: Operation,      // What to do
    pub timeout: Duration,         // How long to wait
    pub retry_policy: RetryPolicy, // How to handle failures
    pub metadata: CommandMetadata, // Tracing, correlation IDs
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum Operation {
    // Navigation
    Navigate { url: String, wait_until: WaitUntil },
    Reload { wait_until: WaitUntil },
    GoBack,
    GoForward,
    
    // Element interaction
    Click { selector: Selector, options: ClickOptions },
    Fill { selector: Selector, value: String, options: FillOptions },
    Type { selector: Selector, text: String, options: TypeOptions },
    SelectOption { selector: Selector, values: Vec<SelectValue> },
    Check { selector: Selector },
    Uncheck { selector: Selector },
    Hover { selector: Selector },
    
    // Evaluation
    Evaluate { expression: String, args: Vec<SerializedValue> },
    EvaluateHandle { expression: String, args: Vec<SerializedValue> },
    
    // Query
    QuerySelector { selector: Selector },
    QuerySelectorAll { selector: Selector },
    WaitForSelector { selector: Selector, state: ElementState },
    
    // Network
    InterceptRoute { pattern: RoutePattern, handler_id: HandlerId },
    FulfillRoute { request_id: RequestId, response: MockResponse },
    ContinueRoute { request_id: RequestId, overrides: RequestOverrides },
    AbortRoute { request_id: RequestId, reason: AbortReason },
    
    // Screenshots & Visual
    Screenshot { options: ScreenshotOptions },
    Pdf { options: PdfOptions },
    
    // Context management
    CreateContext { options: ContextOptions },
    CloseContext { context_id: ContextId },
    CreatePage { context_id: ContextId },
    ClosePage { page_id: PageId },
    
    // Custom (plugin-provided)
    Custom { name: String, params: serde_json::Value },
}
```

### Protocol Adapters

Each adapter implements the `ProtocolAdapter` trait:

```rust
#[async_trait]
pub trait ProtocolAdapter: Send + Sync {
    /// Connect to a browser instance
    async fn connect(&mut self, endpoint: &str) -> Result<ConnectionHandle>;
    
    /// Translate a unified command to protocol-specific messages
    async fn execute(&self, conn: &ConnectionHandle, cmd: &Command) -> Result<CommandResult>;
    
    /// Subscribe to browser events
    async fn subscribe(&self, conn: &ConnectionHandle, events: &[EventFilter]) 
        -> Result<EventStream>;
    
    /// Get adapter capabilities
    fn capabilities(&self) -> AdapterCapabilities;
    
    /// Protocol-specific health check
    async fn health_check(&self, conn: &ConnectionHandle) -> Result<HealthStatus>;
}
```

### CDP Adapter Implementation

```rust
pub struct CdpAdapter {
    sessions: DashMap<TargetId, CdpSession>,
    transport: Arc<WebSocketTransport>,
}

#[async_trait]
impl ProtocolAdapter for CdpAdapter {
    async fn execute(&self, conn: &ConnectionHandle, cmd: &Command) -> Result<CommandResult> {
        match &cmd.operation {
            Operation::Navigate { url, wait_until } => {
                let session = self.get_session(&cmd.target)?;
                
                // Send Page.navigate
                let nav_result = session.send("Page.navigate", json!({
                    "url": url,
                    "frameId": cmd.target.frame_id()
                })).await?;
                
                // Wait for lifecycle event
                let lifecycle_event = match wait_until {
                    WaitUntil::Load => "load",
                    WaitUntil::DomContentLoaded => "DOMContentLoaded",
                    WaitUntil::NetworkIdle => "networkIdle",
                };
                
                session.wait_for_event("Page.lifecycleEvent", |params| {
                    params["name"] == lifecycle_event
                }, cmd.timeout).await?;
                
                Ok(CommandResult::Navigation { 
                    url: url.clone(),
                    status: nav_result["result"]["statusCode"].as_u64()
                })
            },
            
            Operation::Click { selector, options } => {
                // 1. Resolve selector to element
                let element = self.resolve_selector(conn, &cmd.target, selector).await?;
                
                // 2. Scroll into view
                self.scroll_into_view(conn, &element).await?;
                
                // 3. Get click point
                let point = self.get_click_point(conn, &element, options).await?;
                
                // 4. Dispatch mouse events
                session.send("Input.dispatchMouseEvent", json!({
                    "type": "mousePressed",
                    "x": point.x,
                    "y": point.y,
                    "button": "left",
                    "clickCount": 1
                })).await?;
                
                session.send("Input.dispatchMouseEvent", json!({
                    "type": "mouseReleased",
                    "x": point.x,
                    "y": point.y,
                    "button": "left",
                    "clickCount": 1
                })).await?;
                
                Ok(CommandResult::Success)
            },
            // ... other operations
        }
    }
}
```

### Custom Nexus Protocol

For browsers that install the Nexus agent (a lightweight extension/module), we define a custom protocol that goes beyond CDP:

```protobuf
// nexus_protocol.proto
syntax = "proto3";

service NexusAutomation {
    // Bidirectional streaming for real-time events
    rpc Session(stream ClientMessage) returns (stream ServerMessage);
    
    // Unary RPCs for simple commands
    rpc Execute(Command) returns (CommandResult);
    rpc Query(QueryRequest) returns (QueryResult);
    rpc Screenshot(ScreenshotRequest) returns (ScreenshotResult);
}

message ClientMessage {
    oneof payload {
        Command command = 1;
        EventSubscription subscribe = 2;
        RouteResponse route_response = 3;
        Heartbeat heartbeat = 4;
    }
}

message ServerMessage {
    oneof payload {
        CommandResult result = 1;
        BrowserEvent event = 2;
        RouteRequest route_request = 3;
        HealthStatus health = 4;
    }
}
```

### Data Flow: Command Execution

```
User Code                Nexus Core              Protocol Adapter         Browser
   |                        |                        |                      |
   |-- click(selector) ---->|                        |                      |
   |                        |-- resolve selector --->|                      |
   |                        |                        |-- JS injection ----->|
   |                        |                        |<-- element ref ------|
   |                        |<-- element found ------|                      |
   |                        |                        |                      |
   |                        |-- actionability ------>|                      |
   |                        |   checks              |-- visibility ------->|
   |                        |                        |<-- visible ----------|
   |                        |                        |-- stability -------->|
   |                        |                        |<-- stable -----------|
   |                        |                        |-- hit test --------->|
   |                        |                        |<-- receives events --|
   |                        |<-- actionable ---------|                      |
   |                        |                        |                      |
   |                        |-- perform click ------>|                      |
   |                        |                        |-- Input.dispatch --->|
   |                        |                        |<-- success ----------|
   |                        |<-- click complete -----|                      |
   |<-- success ------------|                        |                      |
```

### Interface Contract: Protocol Adapter

```rust
/// What a protocol adapter must declare about its capabilities
pub struct AdapterCapabilities {
    pub supports_network_interception: bool,
    pub supports_request_body_access: bool,
    pub supports_response_body_modification: bool,
    pub supports_websocket_interception: bool,
    pub supports_service_worker_control: bool,
    pub supports_browser_context_isolation: bool,
    pub supports_accessibility_tree: bool,
    pub supports_pdf_generation: bool,
    pub supports_video_recording: bool,
    pub supports_geolocation: bool,
    pub supports_permissions: bool,
    pub supports_file_chooser: bool,
    pub max_concurrent_sessions: Option<u32>,
    pub supported_browsers: Vec<BrowserInfo>,
}
```

**Estimated Complexity**: High (8-12 weeks for CDP adapter, 4-6 weeks for BiDi adapter, 6-8 weeks for custom protocol)

---

## 4.2 Universal Browser Adapter Interface

### Design

The Universal Browser Adapter provides a single interface that works across all browsers, abstracting away protocol differences:

```rust
/// The main interface users interact with
pub struct Browser {
    adapter: Arc<dyn ProtocolAdapter>,
    connection: ConnectionHandle,
    contexts: Vec<Arc<BrowserContext>>,
    event_bus: EventBus,
    config: BrowserConfig,
}

impl Browser {
    pub async fn new_context(&self, options: ContextOptions) -> Result<Arc<BrowserContext>> {
        // Delegate to adapter, which handles browser-specific context creation
        let ctx_handle = self.adapter.execute(&self.connection, &Command {
            operation: Operation::CreateContext { options: options.clone() },
            ..Default::default()
        }).await?;
        
        let context = Arc::new(BrowserContext::new(
            ctx_handle,
            self.adapter.clone(),
            self.event_bus.clone(),
            options,
        ));
        
        Ok(context)
    }
}

pub struct BrowserContext {
    handle: ContextHandle,
    adapter: Arc<dyn ProtocolAdapter>,
    pages: RwLock<Vec<Arc<Page>>>,
    routes: RwLock<Vec<Route>>,
    storage_state: RwLock<Option<StorageState>>,
}

pub struct Page {
    handle: PageHandle,
    adapter: Arc<dyn ProtocolAdapter>,
    main_frame: Arc<Frame>,
    frames: RwLock<HashMap<FrameId, Arc<Frame>>>,
    event_emitter: EventEmitter,
}

pub struct Frame {
    handle: FrameHandle,
    adapter: Arc<dyn ProtocolAdapter>,
    url: RwLock<String>,
    name: String,
    parent: Option<Weak<Frame>>,
    children: RwLock<Vec<Arc<Frame>>>,
    lifecycle: RwLock<LifecycleState>,
}
```

### Browser Discovery and Launch

```rust
pub struct BrowserLauncher {
    /// Registry of known browser installations
    registry: BrowserRegistry,
    /// Pool of pre-warmed browser processes
    warm_pool: BrowserPool,
}

impl BrowserLauncher {
    /// Launch a new browser instance
    pub async fn launch(&self, options: LaunchOptions) -> Result<Browser> {
        // 1. Find browser binary
        let binary = self.registry.find_browser(&options.browser_type, &options.channel)?;
        
        // 2. Check warm pool for pre-launched instance
        if let Some(warm) = self.warm_pool.acquire(&options).await {
            return Ok(warm);
        }
        
        // 3. Launch new process
        let process = self.spawn_browser(binary, &options).await?;
        
        // 4. Connect via appropriate adapter
        let adapter = self.create_adapter(&options.browser_type, &process)?;
        let connection = adapter.connect(&process.endpoint()).await?;
        
        // 5. Return Browser instance
        Ok(Browser::new(adapter, connection, options.config))
    }
    
    /// Connect to an already-running browser
    pub async fn connect(&self, endpoint: &str, options: ConnectOptions) -> Result<Browser> {
        // Auto-detect protocol from endpoint
        let protocol = self.detect_protocol(endpoint).await?;
        let adapter = self.create_adapter_for_protocol(protocol)?;
        let connection = adapter.connect(endpoint).await?;
        Ok(Browser::new(adapter, connection, options.config))
    }
    
    /// Attach to user's running browser (best-effort)
    pub async fn attach(&self, options: AttachOptions) -> Result<Browser> {
        // Try to find debugging endpoint of running browser
        let endpoint = self.discover_running_browser(&options).await?;
        self.connect(&endpoint, ConnectOptions::default()).await
    }
}
```

### Browser Pool (Warm Start)

```rust
/// Pre-launches browser processes to eliminate cold start latency
pub struct BrowserPool {
    pool: Arc<RwLock<HashMap<BrowserType, Vec<WarmBrowser>>>>,
    config: PoolConfig,
}

pub struct PoolConfig {
    pub min_instances: HashMap<BrowserType, usize>,  // Keep this many warm
    pub max_instances: HashMap<BrowserType, usize>,  // Never exceed this
    pub idle_timeout: Duration,                       // Recycle after idle
    pub max_age: Duration,                           // Recycle after age
    pub health_check_interval: Duration,             // Verify instances are alive
}

impl BrowserPool {
    pub async fn acquire(&self, options: &LaunchOptions) -> Option<Browser> {
        let mut pool = self.pool.write().await;
        let instances = pool.get_mut(&options.browser_type)?;
        
        // Find a compatible warm instance
        let idx = instances.iter().position(|b| b.is_compatible(options))?;
        let warm = instances.remove(idx);
        
        // Replenish pool in background
        tokio::spawn(self.replenish(options.browser_type.clone()));
        
        Some(warm.into_browser())
    }
    
    async fn replenish(&self, browser_type: BrowserType) {
        // Launch a new instance to maintain minimum pool size
        // This happens asynchronously, so it doesn't block the caller
    }
}
```

**Estimated Complexity**: Medium-High (6-8 weeks)

---

## 4.3 Smart Selector Engine with Self-Healing

### Architecture

```
+-----------------------------------------------------------+
|                    Selector Resolution Pipeline             |
+-----------------------------------------------------------+
|                                                             |
|  User Selector --> Parser --> Resolver --> Healer --> Result |
|                                                             |
|  +----------+  +----------+  +---------+  +----------+     |
|  | Selector |  | Multi-   |  | DOM     |  | ML       |     |
|  | Parser   |  | Engine   |  | Differ  |  | Heuristic|     |
|  | (Rust)   |  | Resolver |  | (Rust)  |  | Engine   |     |
|  +----------+  +----------+  +---------+  +----------+     |
|                                                             |
|  +----------+  +----------+  +---------+                    |
|  | Selector |  | Selector |  | Selector|                    |
|  | Cache    |  | Scorer   |  | History |                    |
|  | (LRU)   |  | (ranked) |  | (DB)    |                    |
|  +----------+  +----------+  +---------+                    |
+-----------------------------------------------------------+
```

### Self-Healing Mechanism

When a selector fails to find an element, the self-healing system activates:

```rust
pub struct SelfHealingSelector {
    /// Original selector provided by the user
    original: Selector,
    /// Historical snapshots of the element's attributes
    element_history: Vec<ElementSnapshot>,
    /// ML model for predicting element identity
    identity_model: Arc<ElementIdentityModel>,
    /// DOM differ for structural comparison
    dom_differ: DomDiffer,
}

impl SelfHealingSelector {
    pub async fn resolve(&self, frame: &Frame) -> Result<ElementHandle> {
        // Step 1: Try the original selector
        if let Ok(element) = frame.query_selector(&self.original).await {
            // Update history with current snapshot
            self.record_snapshot(&element).await;
            return Ok(element);
        }
        
        // Step 2: Try alternative selectors from history
        for alt_selector in self.generate_alternatives() {
            if let Ok(element) = frame.query_selector(&alt_selector).await {
                // Verify identity using ML model
                let snapshot = ElementSnapshot::capture(&element).await?;
                let confidence = self.identity_model.predict_match(
                    &self.element_history.last().unwrap(),
                    &snapshot
                );
                
                if confidence > 0.85 {
                    // High confidence match - use this selector
                    self.record_healed_selector(&alt_selector, confidence);
                    return Ok(element);
                }
            }
        }
        
        // Step 3: DOM diffing - compare current DOM with last known good DOM
        let current_dom = frame.get_dom_snapshot().await?;
        let candidates = self.dom_differ.find_similar_elements(
            &self.element_history.last().unwrap(),
            &current_dom
        );
        
        for candidate in candidates {
            let confidence = self.identity_model.predict_match(
                &self.element_history.last().unwrap(),
                &candidate
            );
            
            if confidence > 0.80 {
                let healed_selector = self.generate_selector_for(&candidate);
                self.record_healed_selector(&healed_selector, confidence);
                return Ok(candidate.into_handle());
            }
        }
        
        // Step 4: Fail with detailed diagnostics
        Err(SelectorError::NotFound {
            selector: self.original.clone(),
            attempted_alternatives: self.generate_alternatives(),
            dom_diff: self.dom_differ.summarize_changes(),
            suggestion: self.suggest_fix(),
        })
    }
    
    fn generate_alternatives(&self) -> Vec<Selector> {
        let last_snapshot = self.element_history.last().unwrap();
        let mut alternatives = Vec::new();
        
        // Generate from attributes
        if let Some(test_id) = &last_snapshot.test_id {
            alternatives.push(Selector::TestId(test_id.clone()));
        }
        if let Some(role) = &last_snapshot.aria_role {
            if let Some(name) = &last_snapshot.aria_name {
                alternatives.push(Selector::Role(role.clone(), name.clone()));
            }
        }
        if let Some(text) = &last_snapshot.text_content {
            alternatives.push(Selector::Text(text.clone()));
        }
        // Generate from structural position
        alternatives.push(Selector::NthChild(
            last_snapshot.tag_name.clone(),
            last_snapshot.sibling_index
        ));
        
        alternatives
    }
}
```

### Element Identity Model (ML)

The ML model uses a lightweight neural network to determine if two element snapshots represent the "same" element:

```rust
pub struct ElementSnapshot {
    pub tag_name: String,
    pub id: Option<String>,
    pub class_list: Vec<String>,
    pub text_content: Option<String>,
    pub aria_role: Option<String>,
    pub aria_name: Option<String>,
    pub test_id: Option<String>,
    pub attributes: HashMap<String, String>,
    pub bounding_box: BoundingBox,
    pub sibling_index: usize,
    pub depth: usize,
    pub parent_tag: Option<String>,
    pub child_count: usize,
    pub computed_styles: HashMap<String, String>,  // key visual properties
}

pub struct ElementIdentityModel {
    // Lightweight model (runs in <1ms)
    // Features: attribute similarity, structural position, visual similarity
    weights: ModelWeights,
}

impl ElementIdentityModel {
    pub fn predict_match(&self, before: &ElementSnapshot, after: &ElementSnapshot) -> f64 {
        let features = self.extract_features(before, after);
        // Feature vector:
        // [tag_match, id_similarity, class_overlap, text_similarity,
        //  role_match, name_similarity, position_distance, size_similarity,
        //  depth_diff, parent_match, attribute_overlap]
        
        self.forward_pass(&features)  // Returns 0.0 - 1.0 confidence
    }
    
    fn extract_features(&self, a: &ElementSnapshot, b: &ElementSnapshot) -> Vec<f64> {
        vec![
            if a.tag_name == b.tag_name { 1.0 } else { 0.0 },
            string_similarity(&a.id, &b.id),
            jaccard_similarity(&a.class_list, &b.class_list),
            text_similarity(&a.text_content, &b.text_content),
            if a.aria_role == b.aria_role { 1.0 } else { 0.0 },
            string_similarity(&a.aria_name, &b.aria_name),
            position_distance(&a.bounding_box, &b.bounding_box),
            size_similarity(&a.bounding_box, &b.bounding_box),
            (a.depth as f64 - b.depth as f64).abs() / 20.0,
            if a.parent_tag == b.parent_tag { 1.0 } else { 0.0 },
            attribute_overlap(&a.attributes, &b.attributes),
        ]
    }
}
```

### DOM Differ

```rust
pub struct DomDiffer {
    /// Last known good DOM snapshot
    baseline: Option<DomSnapshot>,
}

impl DomDiffer {
    pub fn find_similar_elements(
        &self,
        target: &ElementSnapshot,
        current_dom: &DomSnapshot
    ) -> Vec<ElementCandidate> {
        let mut candidates = Vec::new();
        
        // Walk the DOM tree
        for node in current_dom.walk() {
            let similarity = self.compute_similarity(target, &node);
            if similarity > 0.5 {
                candidates.push(ElementCandidate {
                    node,
                    similarity,
                });
            }
        }
        
        // Sort by similarity (highest first)
        candidates.sort_by(|a, b| b.similarity.partial_cmp(&a.similarity).unwrap());
        
        // Return top 5 candidates
        candidates.truncate(5);
        candidates
    }
    
    pub fn summarize_changes(&self) -> DomDiffSummary {
        // Compare baseline DOM with current DOM
        // Report: added elements, removed elements, moved elements, changed attributes
        DomDiffSummary {
            added: vec![],
            removed: vec![],
            moved: vec![],
            attribute_changes: vec![],
        }
    }
}
```

**Estimated Complexity**: High (10-14 weeks including ML model training)

---

## 4.4 Anti-Detection Layer

### Architecture

```
+-----------------------------------------------------------+
|                   Anti-Detection Layer                      |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Fingerprint      |  | Behavioral       |                 |
|  | Normalizer       |  | Humanizer        |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | TLS Fingerprint  |  | Proxy            |                 |
|  | Rotator          |  | Manager          |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | WebDriver Flag   |  | Canvas/WebGL     |                 |
|  | Suppressor       |  | Noise Injector   |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Fingerprint Normalizer

```rust
pub struct FingerprintNormalizer {
    profiles: Vec<BrowserProfile>,
}

pub struct BrowserProfile {
    pub user_agent: String,
    pub platform: String,
    pub vendor: String,
    pub languages: Vec<String>,
    pub plugins: Vec<PluginInfo>,
    pub screen: ScreenInfo,
    pub webgl_vendor: String,
    pub webgl_renderer: String,
    pub timezone: String,
    pub fonts: Vec<String>,
    pub hardware_concurrency: u32,
    pub device_memory: u32,
    pub canvas_noise_seed: u64,
}

impl FingerprintNormalizer {
    /// Inject fingerprint overrides into the browser before any page loads
    pub async fn apply(&self, context: &BrowserContext, profile: &BrowserProfile) -> Result<()> {
        // 1. Override navigator properties
        context.add_init_script(&format!(r#"
            Object.defineProperty(navigator, 'webdriver', {{ get: () => undefined }});
            Object.defineProperty(navigator, 'languages', {{ get: () => {:?} }});
            Object.defineProperty(navigator, 'platform', {{ get: () => '{}' }});
            Object.defineProperty(navigator, 'hardwareConcurrency', {{ get: () => {} }});
            Object.defineProperty(navigator, 'deviceMemory', {{ get: () => {} }});
        "#, profile.languages, profile.platform, 
            profile.hardware_concurrency, profile.device_memory
        )).await?;
        
        // 2. Override WebGL fingerprint
        context.add_init_script(&format!(r#"
            const getParameter = WebGLRenderingContext.prototype.getParameter;
            WebGLRenderingContext.prototype.getParameter = function(param) {{
                if (param === 37445) return '{}';  // UNMASKED_VENDOR_WEBGL
                if (param === 37446) return '{}';  // UNMASKED_RENDERER_WEBGL
                return getParameter.call(this, param);
            }};
        "#, profile.webgl_vendor, profile.webgl_renderer)).await?;
        
        // 3. Add canvas noise
        context.add_init_script(&format!(r#"
            const origToDataURL = HTMLCanvasElement.prototype.toDataURL;
            HTMLCanvasElement.prototype.toDataURL = function(type) {{
                const ctx = this.getContext('2d');
                if (ctx) {{
                    const imageData = ctx.getImageData(0, 0, this.width, this.height);
                    // Add subtle noise based on seed
                    const seed = {};
                    for (let i = 0; i < imageData.data.length; i += 4) {{
                        imageData.data[i] ^= (seed >> (i % 32)) & 1;
                    }}
                    ctx.putImageData(imageData, 0, 0);
                }}
                return origToDataURL.call(this, type);
            }};
        "#, profile.canvas_noise_seed)).await?;
        
        Ok(())
    }
}
```

### Behavioral Humanizer

```rust
pub struct BehavioralHumanizer {
    rng: StdRng,
    mouse_model: MouseMovementModel,
    typing_model: TypingModel,
}

impl BehavioralHumanizer {
    /// Generate human-like mouse movement path
    pub fn generate_mouse_path(&mut self, from: Point, to: Point) -> Vec<MouseEvent> {
        // Use Bezier curves with random control points for natural movement
        let control1 = Point {
            x: from.x + (to.x - from.x) * self.rng.gen_range(0.2..0.4)
                + self.rng.gen_range(-50.0..50.0),
            y: from.y + (to.y - from.y) * self.rng.gen_range(0.2..0.4)
                + self.rng.gen_range(-50.0..50.0),
        };
        let control2 = Point {
            x: from.x + (to.x - from.x) * self.rng.gen_range(0.6..0.8)
                + self.rng.gen_range(-30.0..30.0),
            y: from.y + (to.y - from.y) * self.rng.gen_range(0.6..0.8)
                + self.rng.gen_range(-30.0..30.0),