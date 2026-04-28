# Part IV (Final): Memory Management, Hot-Reload, DSL, Observability

> This is Part 6 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 4.9 Memory-Efficient Long-Running Sessions (Continued)

### Context Pool with Automatic Recycling

```rust
pub struct ContextPool {
    browser: Arc<Browser>,
    active_contexts: DashMap<ContextId, PooledContext>,
    config: PoolConfig,
    metrics: ContextPoolMetrics,
}

pub struct PoolConfig {
    pub max_contexts: usize,
    pub max_pages_per_context: usize,
    pub max_context_age: Duration,
    pub max_context_navigations: u64,
    pub memory_threshold_mb: u64,
    pub recycle_strategy: RecycleStrategy,
}

pub enum RecycleStrategy {
    /// Recycle after N navigations
    NavigationCount(u64),
    /// Recycle after duration
    Age(Duration),
    /// Recycle when memory exceeds threshold
    MemoryPressure(u64),
    /// Combination of all above
    Adaptive,
}

impl ContextPool {
    pub async fn acquire(&self) -> Result<PooledContext> {
        // Check if we have a recyclable context
        if let Some(ctx) = self.find_recyclable_context().await {
            // Clear state but reuse the browser context
            ctx.clear_cookies().await?;
            ctx.clear_storage().await?;
            ctx.clear_cache().await?;
            return Ok(ctx);
        }
        
        // Check pool limits
        if self.active_contexts.len() >= self.config.max_contexts {
            // Force recycle the oldest context
            self.force_recycle_oldest().await?;
        }
        
        // Create new context
        let ctx = self.browser.new_context(ContextOptions::default()).await?;
        let pooled = PooledContext::new(ctx, self.config.clone());
        self.active_contexts.insert(pooled.id(), pooled.clone());
        Ok(pooled)
    }
    
    pub async fn release(&self, context: PooledContext) {
        if context.should_recycle(&self.config) {
            // Context is too old/heavy, destroy it
            let _ = context.close().await;
            self.active_contexts.remove(&context.id());
        } else {
            // Mark as available for reuse
            context.mark_available();
        }
    }
}
```

### Memory Pressure Monitor

```rust
pub struct MemoryMonitor {
    browser_pid: u32,
    thresholds: MemoryThresholds,
    callback: Box<dyn Fn(MemoryPressureLevel) + Send + Sync>,
}

pub struct MemoryThresholds {
    pub warning_mb: u64,    // Start recycling contexts
    pub critical_mb: u64,   // Force close pages
    pub emergency_mb: u64,  // Restart browser
}

pub enum MemoryPressureLevel {
    Normal,
    Warning,    // > warning threshold
    Critical,   // > critical threshold
    Emergency,  // > emergency threshold
}

impl MemoryMonitor {
    pub async fn start_monitoring(&self) {
        loop {
            let usage = self.get_process_tree_memory(self.browser_pid).await;
            
            let level = if usage > self.thresholds.emergency_mb {
                MemoryPressureLevel::Emergency
            } else if usage > self.thresholds.critical_mb {
                MemoryPressureLevel::Critical
            } else if usage > self.thresholds.warning_mb {
                MemoryPressureLevel::Warning
            } else {
                MemoryPressureLevel::Normal
            };
            
            (self.callback)(level);
            
            tokio::time::sleep(Duration::from_secs(5)).await;
        }
    }
    
    async fn get_process_tree_memory(&self, pid: u32) -> u64 {
        // Sum memory of browser process + all child processes
        // (renderer processes, GPU process, utility processes)
        let mut total = 0u64;
        let children = get_child_processes(pid);
        for child_pid in std::iter::once(pid).chain(children) {
            total += get_process_rss(child_pid);
        }
        total / (1024 * 1024) // Convert to MB
    }
}
```

### Handle Leak Detector

```rust
pub struct HandleLeakDetector {
    handles: DashMap<HandleId, HandleInfo>,
    leak_threshold: Duration,
}

struct HandleInfo {
    created_at: Instant,
    last_used: Instant,
    creation_stack: String,
    handle_type: HandleType,
}

impl HandleLeakDetector {
    pub fn track(&self, handle_id: HandleId, handle_type: HandleType) {
        self.handles.insert(handle_id, HandleInfo {
            created_at: Instant::now(),
            last_used: Instant::now(),
            creation_stack: capture_stack_trace(),
            handle_type,
        });
    }
    
    pub fn touch(&self, handle_id: &HandleId) {
        if let Some(mut info) = self.handles.get_mut(handle_id) {
            info.last_used = Instant::now();
        }
    }
    
    pub fn release(&self, handle_id: &HandleId) {
        self.handles.remove(handle_id);
    }
    
    pub fn detect_leaks(&self) -> Vec<LeakReport> {
        let now = Instant::now();
        self.handles.iter()
            .filter(|entry| now - entry.last_used > self.leak_threshold)
            .map(|entry| LeakReport {
                handle_id: entry.key().clone(),
                handle_type: entry.handle_type.clone(),
                age: now - entry.created_at,
                idle_time: now - entry.last_used,
                creation_stack: entry.creation_stack.clone(),
            })
            .collect()
    }
}
```

### Event Backpressure System

```rust
pub struct EventThrottler {
    /// Maximum events per second per event type
    rate_limits: HashMap<String, u32>,
    /// Buffer for events that exceed the rate limit
    buffer: DashMap<String, VecDeque<BrowserEvent>>,
    /// Drop policy when buffer is full
    drop_policy: DropPolicy,
}

pub enum DropPolicy {
    DropOldest,     // Drop oldest events when buffer is full
    DropNewest,     // Drop newest events (keep historical)
    Sample(f64),    // Keep a random sample (e.g., 10% of events)
    Aggregate,      // Merge similar events into summaries
}

impl EventThrottler {
    pub fn process_event(&self, event: BrowserEvent) -> Option<BrowserEvent> {
        let event_type = event.event_type();
        let limit = self.rate_limits.get(event_type).copied().unwrap_or(u32::MAX);
        
        let buffer = self.buffer.entry(event_type.to_string()).or_default();
        
        if buffer.len() < limit as usize {
            buffer.push_back(event.clone());
            Some(event) // Pass through
        } else {
            match self.drop_policy {
                DropPolicy::DropOldest => {
                    buffer.pop_front();
                    buffer.push_back(event.clone());
                    Some(event)
                },
                DropPolicy::DropNewest => {
                    None // Drop this event
                },
                DropPolicy::Sample(rate) => {
                    if rand::random::<f64>() < rate {
                        Some(event)
                    } else {
                        None
                    }
                },
                DropPolicy::Aggregate => {
                    // Merge with last event of same type
                    if let Some(last) = buffer.back_mut() {
                        last.merge(&event);
                    }
                    None
                }
            }
        }
    }
}
```

**Estimated Complexity**: Medium (6-8 weeks)

---

## 4.10 Hot-Reloadable Browser Connections

### Problem Statement

When a browser process crashes or becomes unresponsive, current tools require restarting the entire automation session. Hot-reloadable connections allow transparent recovery.

### Architecture

```
+-----------------------------------------------------------+
|              Connection Resilience Layer                    |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Health Monitor   |  | State Snapshot   |                 |
|  | (heartbeat)      |  | Manager          |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Reconnection     |  | State Restore    |                 |
|  | Engine           |  | Engine           |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+                                       |
|  | Command Replay   |                                       |
|  | Buffer           |                                       |
|  +------------------+                                       |
+-----------------------------------------------------------+
```

### Implementation

```rust
pub struct ResilientConnection {
    /// The actual protocol connection
    inner: Arc<RwLock<Option<Box<dyn ProtocolAdapter>>>>,
    /// Connection configuration for reconnection
    config: ConnectionConfig,
    /// State snapshot for restoration
    state_snapshot: Arc<RwLock<StateSnapshot>>,
    /// Command buffer for replay
    command_buffer: Arc<RwLock<VecDeque<Command>>>,
    /// Health monitor
    health: Arc<HealthMonitor>,
}

pub struct StateSnapshot {
    pub contexts: Vec<ContextSnapshot>,
    pub routes: Vec<RouteSnapshot>,
    pub cookies: Vec<CookieSnapshot>,
    pub storage_states: HashMap<String, StorageState>,
    pub current_urls: HashMap<PageId, String>,
    pub viewport_sizes: HashMap<PageId, ViewportSize>,
}

impl ResilientConnection {
    pub async fn execute(&self, cmd: &Command) -> Result<CommandResult> {
        // Record command for potential replay
        self.command_buffer.write().await.push_back(cmd.clone());
        
        // Trim buffer to last N commands
        let mut buffer = self.command_buffer.write().await;
        while buffer.len() > 1000 {
            buffer.pop_front();
        }
        drop(buffer);
        
        // Try to execute
        match self.try_execute(cmd).await {
            Ok(result) => {
                // Update state snapshot
                self.update_snapshot(cmd, &result).await;
                Ok(result)
            },
            Err(e) if e.is_connection_error() => {
                // Connection lost - attempt recovery
                self.recover().await?;
                // Retry the command
                self.try_execute(cmd).await
            },
            Err(e) => Err(e),
        }
    }
    
    async fn recover(&self) -> Result<()> {
        log::warn!("Connection lost, attempting recovery...");
        
        // 1. Try to reconnect to existing browser
        if let Ok(conn) = self.reconnect_existing().await {
            *self.inner.write().await = Some(conn);
            log::info!("Reconnected to existing browser");
            return self.restore_state().await;
        }
        
        // 2. Launch new browser and restore state
        log::warn!("Cannot reconnect, launching new browser...");
        let conn = self.launch_new_browser().await?;
        *self.inner.write().await = Some(conn);
        self.restore_state().await
    }
    
    async fn restore_state(&self) -> Result<()> {
        let snapshot = self.state_snapshot.read().await;
        let conn = self.inner.read().await;
        let conn = conn.as_ref().ok_or(Error::NotConnected)?;
        
        for ctx_snapshot in &snapshot.contexts {
            // Recreate context with same options
            let ctx = conn.execute(&conn, &Command {
                operation: Operation::CreateContext {
                    options: ctx_snapshot.options.clone()
                },
                ..Default::default()
            }).await?;
            
            // Restore cookies
            for cookie in &ctx_snapshot.cookies {
                // ... set cookies
            }
            
            // Restore storage state
            if let Some(storage) = snapshot.storage_states.get(&ctx_snapshot.id) {
                // ... restore localStorage, sessionStorage
            }
            
            // Navigate to last known URLs
            for page_snapshot in &ctx_snapshot.pages {
                let page = conn.execute(&conn, &Command {
                    operation: Operation::CreatePage { 
                        context_id: ctx_snapshot.id.clone() 
                    },
                    ..Default::default()
                }).await?;
                
                conn.execute(&conn, &Command {
                    operation: Operation::Navigate {
                        url: page_snapshot.url.clone(),
                        wait_until: WaitUntil::Load,
                    },
                    ..Default::default()
                }).await?;
            }
        }
        
        // Restore routes
        for route in &snapshot.routes {
            // ... re-register route handlers
        }
        
        log::info!("State restored successfully");
        Ok(())
    }
}

pub struct HealthMonitor {
    interval: Duration,
    timeout: Duration,
    consecutive_failures: AtomicU32,
    max_failures: u32,
}

impl HealthMonitor {
    pub async fn start(&self, connection: Arc<ResilientConnection>) {
        loop {
            tokio::time::sleep(self.interval).await;
            
            match tokio::time::timeout(
                self.timeout,
                connection.ping()
            ).await {
                Ok(Ok(_)) => {
                    self.consecutive_failures.store(0, Ordering::Relaxed);
                },
                _ => {
                    let failures = self.consecutive_failures.fetch_add(1, Ordering::Relaxed) + 1;
                    if failures >= self.max_failures {
                        log::error!("Health check failed {} times, triggering recovery", failures);
                        let _ = connection.recover().await;
                        self.consecutive_failures.store(0, Ordering::Relaxed);
                    }
                }
            }
        }
    }
}
```

**Estimated Complexity**: Medium-High (6-8 weeks)

---

## 4.11 Human-Readable DSL + Multi-Language API

### DSL Design

The Nexus DSL provides a human-readable way to write automation scripts:

```
# Nexus DSL Example

@config
  browser: chromium
  viewport: 1280x720
  timeout: 30s

@test "User can log in and see dashboard"
  navigate to "https://app.example.com/login"
  
  fill "Email" with "user@example.com"
  fill "Password" with "secret123"
  click "Sign In"
  
  wait for "Dashboard" to be visible
  
  expect page title to be "Dashboard - MyApp"
  expect "Welcome, User" to be visible
  expect url to contain "/dashboard"

@test "User can create a new project"
  click "New Project"
  fill "Project Name" with "Test Project"
  select "Team" as "Engineering"
  click "Create"
  
  expect "Test Project" to be visible in ".project-list"
  expect notification "Project created successfully"
```

### DSL Grammar (Tree-sitter)

```javascript
// grammar.js for tree-sitter
module.exports = grammar({
  name: 'nexus',
  
  rules: {
    source_file: $ => repeat(choice(
      $.config_block,
      $.test_block,
      $.fixture_block,
      $.comment,
    )),
    
    config_block: $ => seq(
      '@config',
      repeat($.config_entry),
    ),
    
    test_block: $ => seq(
      '@test',
      $.string,
      repeat($.statement),
    ),
    
    statement: $ => choice(
      $.navigate_statement,
      $.click_statement,
      $.fill_statement,
      $.select_statement,
      $.wait_statement,
      $.expect_statement,
      $.screenshot_statement,
      $.custom_statement,
    ),
    
    navigate_statement: $ => seq(
      'navigate', 'to', $.string,
    ),
    
    click_statement: $ => seq(
      'click', $.selector_expression,
    ),
    
    fill_statement: $ => seq(
      'fill', $.selector_expression, 'with', $.string,
    ),
    
    expect_statement: $ => seq(
      'expect', $.expectation,
    ),
    
    selector_expression: $ => choice(
      $.string,                    // "Submit" -> text selector
      $.css_selector,              // css(".btn") -> CSS selector
      $.role_selector,             // role("button", "Submit") -> ARIA
      $.test_id_selector,          // testid("login-btn") -> test ID
    ),
    
    // ... more rules
  }
});
```

### DSL Compiler

```rust
pub struct DslCompiler {
    parser: tree_sitter::Parser,
    language: tree_sitter::Language,
}

impl DslCompiler {
    /// Compile DSL to executable command sequence
    pub fn compile(&self, source: &str) -> Result<CompiledScript> {
        let tree = self.parser.parse(source, None)
            .ok_or(Error::ParseError)?;
        
        let root = tree.root_node();
        let mut script = CompiledScript::new();
        
        for child in root.children(&mut root.walk()) {
            match child.kind() {
                "config_block" => {
                    script.config = self.compile_config(child, source)?;
                },
                "test_block" => {
                    let test = self.compile_test(child, source)?;
                    script.tests.push(test);
                },
                _ => {}
            }
        }
        
        Ok(script)
    }
    
    /// Compile DSL to target language code
    pub fn transpile(&self, source: &str, target: Language) -> Result<String> {
        let script = self.compile(source)?;
        
        match target {
            Language::TypeScript => TypeScriptGenerator::generate(&script),
            Language::Python => PythonGenerator::generate(&script),
            Language::Java => JavaGenerator::generate(&script),
            Language::CSharp => CSharpGenerator::generate(&script),
            Language::Rust => RustGenerator::generate(&script),
        }
    }
}
```

### Multi-Language API Generation

```
nexus.idl (Interface Definition Language)
     |
     +-->  Rust (native, reference implementation)
     +-->  TypeScript/JavaScript (via napi-rs or wasm-bindgen)
     +-->  Python (via PyO3)
     +-->  Java (via JNI)
     +-->  C# (via P/Invoke + generated wrapper)
     +-->  Go (via CGo)
     +-->  Ruby (via FFI)
```

### IDL Definition

```
// nexus.idl
namespace nexus;

interface Browser {
    async new_context(options: ContextOptions) -> BrowserContext;
    async close() -> void;
    property connected: bool;
    event disconnected();
}

interface BrowserContext {
    async new_page() -> Page;
    async close() -> void;
    async cookies(urls: string[]?) -> Cookie[];
    async add_cookies(cookies: Cookie[]) -> void;
    async clear_cookies() -> void;
    async storage_state() -> StorageState;
    async route(pattern: string, handler: RouteHandler) -> void;
    event page(page: Page);
    event close();
}

interface Page {
    async goto(url: string, options: GotoOptions?) -> Response?;
    async reload(options: ReloadOptions?) -> Response?;
    async go_back(options: GoBackOptions?) -> Response?;
    async go_forward(options: GoForwardOptions?) -> Response?;
    
    locator(selector: string) -> Locator;
    get_by_role(role: string, options: ByRoleOptions?) -> Locator;
    get_by_text(text: string, options: ByTextOptions?) -> Locator;
    get_by_label(text: string, options: ByLabelOptions?) -> Locator;
    get_by_test_id(id: string) -> Locator;
    
    async screenshot(options: ScreenshotOptions?) -> bytes;
    async pdf(options: PdfOptions?) -> bytes;
    async evaluate(expression: string, arg: any?) -> any;
    async close() -> void;
    
    property url: string;
    property title: string;
    
    event load();
    event domcontentloaded();
    event close();
    event console(message: ConsoleMessage);
    event dialog(dialog: Dialog);
    event request(request: Request);
    event response(response: Response);
}

interface Locator {
    async click(options: ClickOptions?) -> void;
    async fill(value: string, options: FillOptions?) -> void;
    async type(text: string, options: TypeOptions?) -> void;
    async check(options: CheckOptions?) -> void;
    async uncheck(options: UncheckOptions?) -> void;
    async select_option(values: SelectValue[], options: SelectOptions?) -> string[];
    async hover(options: HoverOptions?) -> void;
    async screenshot(options: ScreenshotOptions?) -> bytes;
    async text_content() -> string?;
    async inner_text() -> string;
    async inner_html() -> string;
    async get_attribute(name: string) -> string?;
    async is_visible() -> bool;
    async is_enabled() -> bool;
    async is_checked() -> bool;
    async count() -> int;
    
    locator(selector: string) -> Locator;
    filter(options: FilterOptions) -> Locator;
    first() -> Locator;
    last() -> Locator;
    nth(index: int) -> Locator;
}
```

**Estimated Complexity**: High (12-16 weeks for DSL + code generation for all languages)

---

## 4.12 Observability Layer

### Architecture

```
+-----------------------------------------------------------+
|                   Observability Layer                       |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Distributed      |  | Metrics          |                 |
|  | Tracing          |  | Collector        |                 |
|  | (OpenTelemetry)  |  | (Prometheus)     |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Structured       |  | Performance      |                 |
|  | Logging          |  | Profiler         |                 |
|  | (JSON/logfmt)    |  | (flamegraphs)    |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Action Recorder  |  | Network          |                 |
|  | (trace viewer)   |  | Analyzer         |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### OpenTelemetry Integration

```rust
use opentelemetry::{trace::Tracer, metrics::Meter, KeyValue};

pub struct NexusTracer {
    tracer: Box<dyn Tracer>,
    meter: Box<dyn Meter>,
}

impl NexusTracer {
    pub async fn trace_action<F, T>(&self, action_name: &str, f: F) -> Result<T>
    where
        F: Future<Output = Result<T>>,
    {
        let span = self.tracer.span_builder(action_name)
            .with_kind(SpanKind::Internal)
            .start(&*self.tracer);
        
        let cx = opentelemetry::Context::current_with_span(span);
        let _guard = cx.attach();
        
        let start = Instant::now();
        let result = f.await;
        let duration = start.elapsed();
        
        // Record metrics
        let status = if result.is_ok() { "success" } else { "error" };
        self.meter
            .f64_histogram("nexus.action.duration")
            .record(duration.as_secs_f64(), &[
                KeyValue::new("action", action_name.to_string()),
                KeyValue::new("status", status),
            ]);
        
        self.meter
            .u64_counter("nexus.action.count")
            .add(1, &[
                KeyValue::new("action", action_name.to_string()),
                KeyValue::new("status", status),
            ]);
        
        // Set span status
        let span = opentelemetry::Context::current()
            .span();
        match &result {
            Ok(_) => span.set_status(StatusCode::Ok, ""),
            Err(e) => {
                span.set_status(StatusCode::Error, e.to_string());
                span.record_error(e);
            }
        }
        
        result
    }
}
```

### Built-in Metrics

```rust
pub struct NexusMetrics {
    // Browser metrics
    pub browser_launch_duration: Histogram<f64>,
    pub browser_memory_usage: Gauge<f64>,
    pub active_contexts: Gauge<u64>,
    pub active_pages: Gauge<u64>,
    
    // Action metrics
    pub action_duration: Histogram<f64>,
    pub action_count: Counter<u64>,
    pub action_retry_count: Counter<u64>,
    pub action_error_count: Counter<u64>,
    
    // Selector metrics
    pub selector_resolution_time: Histogram<f64>,
    pub selector_heal_count: Counter<u64>,
    pub selector_cache_hit_rate: Gauge<f64>,
    
    // Network metrics
    pub intercepted_requests: Counter<u64>,
    pub network_bytes_transferred: Counter<u64>,
    pub request_duration: Histogram<f64>,
    
    // Connection metrics
    pub protocol_message_count: Counter<u64>,
    pub protocol_message_size: Histogram<f64>,
    pub connection_reconnect_count: Counter<u64>,
    
    // Grid metrics (if running in grid mode)
    pub grid_active_sessions: Gauge<u64>,
    pub grid_queued_requests: Gauge<u64>,
    pub grid_node_count: Gauge<u64>,
    pub session_creation_time: Histogram<f64>,
}
```

### Structured Logging

```rust
pub struct NexusLogger {
    inner: slog::Logger,
    level: LogLevel,
}

impl NexusLogger {
    pub fn action(&self, action: &str, selector: &str, duration: Duration, result: &str) {
        slog::info!(self.inner, "action_executed";
            "action" => action,
            "selector" => selector,
            "duration_ms" => duration.as_millis(),
            "result" => result,
            "timestamp" => chrono::Utc::now().to_rfc3339(),
        );
    }
    
    pub fn network(&self, method: &str, url: &str, status: u16, duration: Duration) {
        slog::debug!(self.inner, "network_request";
            "method" => method,
            "url" => url,
            "status" => status,
            "duration_ms" => duration.as_millis(),
        );
    }
    
    pub fn selector_healed(&self, original: &str, healed: &str, confidence: f64) {
        slog::warn!(self.inner, "selector_healed";
            "original_selector" => original,
            "healed_selector" => healed,
            "confidence" => confidence,
        );
    }
}
```

### Performance Profiler

```rust
pub struct PerformanceProfiler {
    /// Collect browser performance metrics
    pub async fn collect_page_metrics(&self, page: &Page) -> PagePerformanceMetrics {
        let timing = page.evaluate(r#"
            () => {
                const t = performance.timing;
                return {
                    dns: t.domainLookupEnd - t.domainLookupStart,
                    tcp: t.connectEnd - t.connectStart,
                    ttfb: t.responseStart - t.requestStart,
                    download: t.responseEnd - t.responseStart,
                    domParse: t.domInteractive - t.domLoading,
                    domReady: t.domContentLoadedEventEnd - t.navigationStart,
                    load: t.loadEventEnd - t.navigationStart,
                    firstPaint: performance.getEntriesByType('paint')
                        .find(e => e.name === 'first-paint')?.startTime || 0,
                    firstContentfulPaint: performance.getEntriesByType('paint')
                        .find(e => e.name === 'first-contentful-paint')?.startTime || 0,
                    largestContentfulPaint: 0, // Requires PerformanceObserver
                    cumulativeLayoutShift: 0,  // Requires PerformanceObserver
                };
            }
        "#).await.unwrap();
        
        PagePerformanceMetrics::from_json(timing)
    }
    
    /// Generate flamegraph of automation execution
    pub fn generate_flamegraph(&self, trace: &ExecutionTrace) -> String {
        let mut flamegraph = FlameGraph::new();
        
        for action in &trace.actions {
            let stack = format!(
                "nexus;{};{};{}",
                action.test_name,
                action.action_type,
                action.selector.unwrap_or_default()
            );
            flamegraph.add_sample(&stack, action.duration.as_micros() as u64);
        }
        
        flamegraph.render_svg()
    }
}
```

### Enhanced Trace Viewer

The Nexus trace viewer improves on Playwright's by adding:

1. **Real-time streaming**: View traces as tests execute (not just after)
2. **Collaborative debugging**: Share trace URLs with team members
3. **AI-powered analysis**: Automatic identification of flaky patterns, slow actions, and optimization suggestions
4. **Diff view**: Compare two trace runs side-by-side
5. **Performance overlay**: Show Core Web Vitals alongside action timeline
6. **Network waterfall**: Full HAR-compatible network view with timing breakdown

**Estimated Complexity**: Medium-High (8-10 weeks)
