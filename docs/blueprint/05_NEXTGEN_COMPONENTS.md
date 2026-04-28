# Part IV (Continued): Next-Gen Engine Components — Real Devices, Grid, Plugins, Visual Testing, Memory, Hot-Reload, DSL, Observability

> This is Part 5 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 4.4 Anti-Detection Layer (Continued)

### Behavioral Humanizer (Continued)

```rust
impl BehavioralHumanizer {
    /// Generate human-like mouse movement path using Bezier curves
    pub fn generate_mouse_path(&mut self, from: Point, to: Point) -> Vec<MouseEvent> {
        let distance = from.distance_to(&to);
        let duration_ms = (distance * 1.5 + self.rng.gen_range(50.0..150.0)) as u64;
        let steps = (duration_ms / 16) as usize; // ~60fps
        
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
        };
        
        let mut events = Vec::with_capacity(steps);
        for i in 0..steps {
            let t = i as f64 / steps as f64;
            // Apply easing (slow start, fast middle, slow end)
            let eased_t = ease_in_out_cubic(t);
            let point = cubic_bezier(from, control1, control2, to, eased_t);
            
            // Add micro-jitter (humans can't move perfectly smoothly)
            let jittered = Point {
                x: point.x + self.rng.gen_range(-0.5..0.5),
                y: point.y + self.rng.gen_range(-0.5..0.5),
            };
            
            events.push(MouseEvent {
                x: jittered.x,
                y: jittered.y,
                timestamp: i as u64 * 16 + self.rng.gen_range(0..4),
                event_type: MouseEventType::Move,
            });
        }
        
        events
    }
    
    /// Generate human-like typing delays
    pub fn generate_typing_delays(&mut self, text: &str) -> Vec<KeyDelay> {
        let mut delays = Vec::new();
        let chars: Vec<char> = text.chars().collect();
        
        for i in 0..chars.len() {
            let base_delay = match chars[i] {
                ' ' => self.rng.gen_range(80..150),      // Space is fast
                '.' | ',' => self.rng.gen_range(100..200), // Punctuation is slower
                _ if chars[i].is_uppercase() => self.rng.gen_range(120..250), // Shift key
                _ => self.rng.gen_range(50..120),          // Normal keys
            };
            
            // Occasional longer pauses (thinking)
            let thinking_pause = if self.rng.gen_bool(0.05) {
                self.rng.gen_range(200..500)
            } else {
                0
            };
            
            // Occasional typo + correction
            let typo = if self.rng.gen_bool(0.02) {
                Some(TypoCorrection {
                    wrong_char: self.nearby_key(chars[i]),
                    delay_before_backspace: self.rng.gen_range(100..300),
                    delay_before_correct: self.rng.gen_range(50..150),
                })
            } else {
                None
            };
            
            delays.push(KeyDelay {
                char: chars[i],
                delay_ms: base_delay + thinking_pause,
                typo,
            });
        }
        
        delays
    }
}
```

### TLS Fingerprint Management

```rust
pub struct TlsFingerprintManager {
    /// Map of browser profiles to their expected JA3 fingerprints
    ja3_profiles: HashMap<String, Ja3Profile>,
}

impl TlsFingerprintManager {
    /// Configure the browser's TLS settings to match a real browser's JA3 fingerprint
    pub fn apply_profile(&self, browser_args: &mut Vec<String>, profile: &str) -> Result<()> {
        let ja3 = self.ja3_profiles.get(profile)
            .ok_or(Error::UnknownProfile(profile.to_string()))?;
        
        // Set cipher suites to match the target profile
        browser_args.push(format!("--cipher-suite-blacklist={}", ja3.blacklisted_ciphers));
        
        // Set TLS version constraints
        browser_args.push(format!("--ssl-version-min={}", ja3.min_version));
        browser_args.push(format!("--ssl-version-max={}", ja3.max_version));
        
        Ok(())
    }
}
```

**Estimated Complexity**: Medium (6-8 weeks)

---

## 4.5 Real Device Testing Support

### Architecture

```
+-----------------------------------------------------------+
|                   Nexus Device Bridge                      |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | iOS Bridge       |  | Android Bridge   |                 |
|  | (XCUITest/WDA)   |  | (UIAutomator2)   |                 |
|  +--------+---------+  +--------+---------+                 |
|           |                      |                          |
|           v                      v                          |
|  +------------------+  +------------------+                 |
|  | WebDriverAgent   |  | Appium UIA2      |                 |
|  | (on device)      |  | (on device)      |                 |
|  +------------------+  +------------------+                 |
|           |                      |                          |
|           v                      v                          |
|  +------------------+  +------------------+                 |
|  | iOS Device       |  | Android Device   |                 |
|  | (USB/WiFi)       |  | (USB/WiFi/ADB)   |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Device Adapter Interface

```rust
#[async_trait]
pub trait DeviceAdapter: Send + Sync {
    /// List connected devices
    async fn list_devices(&self) -> Result<Vec<DeviceInfo>>;
    
    /// Connect to a specific device
    async fn connect(&self, device_id: &str) -> Result<DeviceConnection>;
    
    /// Launch browser on device
    async fn launch_browser(
        &self, 
        conn: &DeviceConnection, 
        browser: MobileBrowser,
        options: MobileLaunchOptions
    ) -> Result<MobileBrowserHandle>;
    
    /// Get browser automation endpoint
    async fn get_automation_endpoint(
        &self,
        handle: &MobileBrowserHandle
    ) -> Result<String>;
    
    /// Take device screenshot (not just browser)
    async fn device_screenshot(&self, conn: &DeviceConnection) -> Result<Vec<u8>>;
    
    /// Get device metrics (battery, memory, CPU)
    async fn device_metrics(&self, conn: &DeviceConnection) -> Result<DeviceMetrics>;
}
```

### iOS Bridge Implementation

```rust
pub struct IosBridge {
    /// Path to WebDriverAgent
    wda_path: PathBuf,
    /// Connected devices via libimobiledevice
    devices: DashMap<String, IosDevice>,
}

impl IosBridge {
    pub async fn setup_device(&self, device_id: &str) -> Result<()> {
        // 1. Install WebDriverAgent on device
        self.install_wda(device_id).await?;
        
        // 2. Start WDA session
        let wda_port = self.start_wda(device_id).await?;
        
        // 3. Set up port forwarding (USB -> localhost)
        self.setup_port_forward(device_id, wda_port).await?;
        
        // 4. Enable Safari remote debugging
        self.enable_safari_debugging(device_id).await?;
        
        Ok(())
    }
    
    pub async fn get_safari_debugger_url(&self, device_id: &str) -> Result<String> {
        // Use ios-webkit-debug-proxy to get WebKit inspection endpoint
        // This gives us a CDP-like interface to Safari on the device
        let proxy_port = self.start_webkit_debug_proxy(device_id).await?;
        Ok(format!("ws://localhost:{}/devtools/page/1", proxy_port))
    }
}
```

### Android Bridge Implementation

```rust
pub struct AndroidBridge {
    adb_path: PathBuf,
    devices: DashMap<String, AndroidDevice>,
}

impl AndroidBridge {
    pub async fn setup_chrome_debugging(&self, device_id: &str) -> Result<String> {
        // 1. Enable Chrome debugging via ADB
        self.adb_command(device_id, &[
            "shell", "am", "set-debug-app", "--persistent", "com.android.chrome"
        ]).await?;
        
        // 2. Launch Chrome with debugging
        self.adb_command(device_id, &[
            "shell", "am", "start",
            "-n", "com.android.chrome/com.google.android.apps.chrome.Main",
            "--ez", "enable-remote-debugging", "true"
        ]).await?;
        
        // 3. Forward debugging port
        let local_port = self.find_free_port();
        self.adb_command(device_id, &[
            "forward", &format!("tcp:{}", local_port), "localabstract:chrome_devtools_remote"
        ]).await?;
        
        // 4. Get WebSocket URL from /json/version
        let ws_url = self.get_ws_url(local_port).await?;
        Ok(ws_url)
    }
}
```

### Unified Mobile + Desktop API

```rust
// The same Nexus API works for both desktop and mobile
let browser = if target.is_mobile() {
    let device = nexus.devices().find(target.device_id()).await?;
    device.launch_browser(MobileBrowser::Safari, options).await?
} else {
    nexus.launch(LaunchOptions::chromium()).await?
};

// Same API from here on
let page = browser.new_page().await?;
page.goto("https://example.com").await?;
page.locator("button").click().await?;
```

**Estimated Complexity**: High (12-16 weeks, requires device lab infrastructure)

---

## 4.6 Distributed Execution Grid

### Architecture

```
+-----------------------------------------------------------+
|                    Nexus Grid                               |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+                                       |
|  | Grid Controller  |  (Rust, single binary)                |
|  | +-- Router       |  Routes sessions to nodes             |
|  | +-- Scheduler    |  Intelligent test distribution        |
|  | +-- Registry     |  Node discovery and health tracking   |
|  | +-- Queue        |  Session request queuing              |
|  | +-- Metrics      |  Real-time grid metrics               |
|  +--------+---------+                                       |
|           |                                                 |
|     gRPC  |  (bidirectional streaming)                      |
|           |                                                 |
|  +--------v---------+  +------------------+                 |
|  | Grid Node 1      |  | Grid Node 2      |                 |
|  | +-- Chromium x3   |  | +-- Firefox x2   |                 |
|  | +-- Firefox x2    |  | +-- WebKit x2    |                 |
|  | +-- Resource Mon  |  | +-- Resource Mon  |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Grid Node 3      |  | Grid Node 4      |                 |
|  | +-- Android x5    |  | +-- iOS x3        |                 |
|  | +-- Chromium x2   |  | +-- Safari x3     |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Grid Controller

```rust
pub struct GridController {
    router: Router,
    scheduler: Scheduler,
    registry: NodeRegistry,
    queue: SessionQueue,
    metrics: MetricsCollector,
}

impl GridController {
    /// Handle a new session request
    pub async fn create_session(&self, request: SessionRequest) -> Result<SessionHandle> {
        // 1. Find matching nodes
        let candidates = self.registry.find_matching_nodes(&request.capabilities).await;
        
        if candidates.is_empty() {
            // Queue the request
            let ticket = self.queue.enqueue(request).await?;
            return self.wait_for_session(ticket).await;
        }
        
        // 2. Score candidates
        let scored = self.scheduler.score_candidates(&candidates, &request);
        
        // 3. Select best node
        let node = scored.first().ok_or(Error::NoAvailableNode)?;
        
        // 4. Create session on node
        let session = node.create_session(request).await?;
        
        // 5. Register session
        self.registry.register_session(&session).await;
        
        Ok(session)
    }
}
```

### Intelligent Scheduler

```rust
pub struct Scheduler {
    strategy: SchedulingStrategy,
    history: TestHistory,
}

pub enum SchedulingStrategy {
    /// Distribute evenly across nodes
    RoundRobin,
    /// Send to least loaded node
    LeastConnections,
    /// Consider node capabilities, load, and test history
    Intelligent,
    /// Sticky sessions (same test -> same node for caching benefits)
    Affinity,
}

impl Scheduler {
    pub fn score_candidates(
        &self, 
        candidates: &[NodeInfo], 
        request: &SessionRequest
    ) -> Vec<ScoredNode> {
        match self.strategy {
            SchedulingStrategy::Intelligent => {
                candidates.iter().map(|node| {
                    let load_score = 1.0 - (node.active_sessions as f64 / node.max_sessions as f64);
                    let capability_score = self.capability_match_score(node, request);
                    let history_score = self.history_score(node, request);
                    let resource_score = self.resource_score(node);
                    
                    ScoredNode {
                        node: node.clone(),
                        score: load_score * 0.3 
                             + capability_score * 0.3 
                             + history_score * 0.2 
                             + resource_score * 0.2,
                    }
                }).sorted_by(|a, b| b.score.partial_cmp(&a.score).unwrap())
                .collect()
            },
            // ... other strategies
        }
    }
    
    fn history_score(&self, node: &NodeInfo, request: &SessionRequest) -> f64 {
        // If this node has run similar tests before, it may have warm caches
        // (browser already launched, pages pre-loaded, etc.)
        if let Some(history) = self.history.get_node_history(&node.id) {
            if history.recently_ran_browser(&request.capabilities.browser_name) {
                return 0.8; // Warm browser available
            }
        }
        0.5 // Neutral
    }
    
    fn resource_score(&self, node: &NodeInfo) -> f64 {
        let cpu_available = 1.0 - node.metrics.cpu_usage;
        let mem_available = 1.0 - node.metrics.memory_usage;
        (cpu_available + mem_available) / 2.0
    }
}
```

### Auto-Scaling

```rust
pub struct AutoScaler {
    provider: Box<dyn CloudProvider>,
    config: ScalingConfig,
}

pub struct ScalingConfig {
    pub min_nodes: usize,
    pub max_nodes: usize,
    pub scale_up_threshold: f64,    // Queue depth / capacity ratio
    pub scale_down_threshold: f64,
    pub cooldown_period: Duration,
    pub node_template: NodeTemplate,
}

#[async_trait]
pub trait CloudProvider: Send + Sync {
    async fn launch_node(&self, template: &NodeTemplate) -> Result<NodeId>;
    async fn terminate_node(&self, node_id: &NodeId) -> Result<()>;
    async fn list_nodes(&self) -> Result<Vec<NodeInfo>>;
}

// Implementations for:
// - Kubernetes (K8s pods)
// - AWS EC2/ECS
// - Google Cloud Run
// - Azure Container Instances
// - Docker Compose (local)
```

**Estimated Complexity**: Very High (16-20 weeks)

---

## 4.7 Plugin Architecture

### Design

```
+-----------------------------------------------------------+
|                    Plugin System                            |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Plugin Registry  |  | Plugin Loader    |                 |
|  | (discovery)      |  | (WASM + native)  |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  Plugin Types:                                              |
|  +------------------+  +------------------+                 |
|  | Protocol Plugin  |  | Selector Plugin  |                 |
|  | (new protocols)  |  | (new engines)    |                 |
|  +------------------+  +------------------+                 |
|  +------------------+  +------------------+                 |
|  | Action Plugin    |  | Reporter Plugin  |                 |
|  | (new actions)    |  | (output formats) |                 |
|  +------------------+  +------------------+                 |
|  +------------------+  +------------------+                 |
|  | Transform Plugin |  | Auth Plugin      |                 |
|  | (request/resp)   |  | (CAPTCHA, OAuth) |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Plugin Interface

```rust
/// Base trait all plugins must implement
#[async_trait]
pub trait Plugin: Send + Sync {
    fn name(&self) -> &str;
    fn version(&self) -> &str;
    fn plugin_type(&self) -> PluginType;
    
    /// Called when plugin is loaded
    async fn initialize(&mut self, context: &PluginContext) -> Result<()>;
    
    /// Called when plugin is unloaded
    async fn shutdown(&mut self) -> Result<()>;
    
    /// Plugin health check
    async fn health_check(&self) -> Result<HealthStatus>;
}

/// Plugin that adds new protocol support
#[async_trait]
pub trait ProtocolPlugin: Plugin {
    fn create_adapter(&self) -> Box<dyn ProtocolAdapter>;
}

/// Plugin that adds new selector engines
#[async_trait]
pub trait SelectorPlugin: Plugin {
    fn engine_name(&self) -> &str;
    fn create_engine(&self) -> Box<dyn SelectorEngine>;
}

/// Plugin that intercepts and transforms actions
#[async_trait]
pub trait ActionPlugin: Plugin {
    /// Called before an action is executed
    async fn before_action(&self, action: &mut Command) -> Result<ActionDecision>;
    
    /// Called after an action is executed
    async fn after_action(&self, action: &Command, result: &CommandResult) -> Result<()>;
}

pub enum ActionDecision {
    Continue,           // Proceed with the action
    Skip,               // Skip this action
    Replace(Command),   // Replace with a different action
    Retry(Duration),    // Retry after delay
}

/// Plugin that adds reporting capabilities
#[async_trait]
pub trait ReporterPlugin: Plugin {
    async fn on_test_start(&self, test: &TestInfo) -> Result<()>;
    async fn on_test_end(&self, test: &TestInfo, result: &TestResult) -> Result<()>;
    async fn on_action(&self, action: &ActionRecord) -> Result<()>;
    async fn generate_report(&self) -> Result<ReportOutput>;
}
```

### WASM Plugin Sandbox

```rust
pub struct WasmPluginLoader {
    engine: wasmtime::Engine,
    linker: wasmtime::Linker<PluginState>,
}

impl WasmPluginLoader {
    pub async fn load(&self, wasm_bytes: &[u8]) -> Result<Box<dyn Plugin>> {
        let module = wasmtime::Module::new(&self.engine, wasm_bytes)?;
        let instance = self.linker.instantiate_async(&mut store, &module).await?;
        
        // WASM plugins run in a sandboxed environment:
        // - No filesystem access (unless explicitly granted)
        // - No network access (unless explicitly granted)
        // - Memory limited (configurable)
        // - CPU time limited (configurable)
        
        Ok(Box::new(WasmPlugin { instance, store }))
    }
}
```

### Plugin Discovery and Loading

```rust
pub struct PluginRegistry {
    plugins: Vec<LoadedPlugin>,
    search_paths: Vec<PathBuf>,
}

impl PluginRegistry {
    pub async fn discover_and_load(&mut self) -> Result<()> {
        for path in &self.search_paths {
            for entry in fs::read_dir(path)? {
                let entry = entry?;
                let path = entry.path();
                
                if path.extension() == Some("wasm".as_ref()) {
                    let bytes = fs::read(&path)?;
                    let plugin = self.wasm_loader.load(&bytes).await?;
                    self.register(plugin).await?;
                } else if path.extension() == Some("so".as_ref()) 
                       || path.extension() == Some("dll".as_ref()) {
                    // Native plugin (unsafe, requires trust)
                    let plugin = self.native_loader.load(&path)?;
                    self.register(plugin).await?;
                }
            }
        }
        Ok(())
    }
}
```

**Estimated Complexity**: High (10-12 weeks)

---

## 4.8 Native Visual Testing

### Architecture

```
+-----------------------------------------------------------+
|                   Visual Testing Engine                     |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Screenshot       |  | Comparison       |                 |
|  | Capture          |  | Engine           |                 |
|  | (per-browser     |  | (perceptual diff)|                 |
|  |  normalized)     |  |                  |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Baseline         |  | Report           |                 |
|  | Manager          |  | Generator        |                 |
|  | (git-aware)      |  | (HTML dashboard) |                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Anti-Aliasing    |  | Layout Shift     |                 |
|  | Normalizer       |  | Detector         |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Perceptual Diff Algorithm

```rust
pub struct PerceptualDiff {
    /// Sensitivity threshold (0.0 = exact match, 1.0 = anything matches)
    threshold: f64,
    /// Anti-aliasing detection radius
    aa_radius: u32,
    /// Ignore regions (dynamic content areas)
    ignore_regions: Vec<Region>,
}

impl PerceptualDiff {
    pub fn compare(&self, baseline: &Image, current: &Image) -> DiffResult {
        // 1. Normalize images (same size, color space)
        let (base_norm, curr_norm) = self.normalize(baseline, current);
        
        // 2. Convert to perceptual color space (CIE Lab)
        let base_lab = to_lab(&base_norm);
        let curr_lab = to_lab(&curr_norm);
        
        // 3. Compute per-pixel difference using CIEDE2000
        let mut diff_map = vec![0.0f64; base_lab.len()];
        let mut diff_count = 0u64;
        let mut max_diff = 0.0f64;
        
        for i in 0..base_lab.len() {
            // Skip ignored regions
            if self.is_in_ignore_region(i, base_norm.width) {
                continue;
            }
            
            let delta_e = ciede2000(&base_lab[i], &curr_lab[i]);
            diff_map[i] = delta_e;
            
            if delta_e > self.threshold {
                // Check if this is anti-aliasing
                if self.is_anti_aliasing(i, &base_lab, &curr_lab) {
                    continue; // Skip AA differences
                }
                
                diff_count += 1;
                max_diff = max_diff.max(delta_e);
            }
        }
        
        let total_pixels = base_lab.len() as f64;
        let diff_percentage = diff_count as f64 / total_pixels * 100.0;
        
        DiffResult {
            matches: diff_count == 0,
            diff_percentage,
            diff_pixel_count: diff_count,
            max_difference: max_diff,
            diff_image: self.generate_diff_image(&base_norm, &curr_norm, &diff_map),
            diff_regions: self.cluster_diff_regions(&diff_map, base_norm.width),
        }
    }
    
    fn is_anti_aliasing(&self, pixel_idx: usize, base: &[LabColor], curr: &[LabColor]) -> bool {
        // Check if surrounding pixels have the opposite difference
        // (characteristic of anti-aliasing)
        let neighbors = self.get_neighbors(pixel_idx, self.aa_radius);
        let mut has_darker = false;
        let mut has_lighter = false;
        
        for n in neighbors {
            let base_l = base[n].l;
            let curr_l = curr[n].l;
            if curr_l > base_l + 1.0 { has_lighter = true; }
            if curr_l < base_l - 1.0 { has_darker = true; }
        }
        
        has_darker && has_lighter // Both darker and lighter neighbors = AA
    }
}
```

### Baseline Management

```rust
pub struct BaselineManager {
    storage: Box<dyn BaselineStorage>,
    git_integration: Option<GitIntegration>,
}

#[async_trait]
pub trait BaselineStorage: Send + Sync {
    async fn get_baseline(&self, key: &BaselineKey) -> Result<Option<Image>>;
    async fn set_baseline(&self, key: &BaselineKey, image: &Image) -> Result<()>;
    async fn list_baselines(&self, filter: &BaselineFilter) -> Result<Vec<BaselineKey>>;
}

pub struct BaselineKey {
    pub test_name: String,
    pub browser: String,
    pub viewport: String,
    pub platform: String,
    pub branch: Option<String>,  // Git branch
}

impl BaselineManager {
    pub async fn compare_or_create(
        &self,
        key: &BaselineKey,
        current: &Image,
        options: &VisualTestOptions,
    ) -> Result<VisualTestResult> {
        match self.storage.get_baseline(key).await? {
            Some(baseline) => {
                let diff = PerceptualDiff::new(options.threshold)
                    .compare(&baseline, current);
                
                if diff.matches {
                    Ok(VisualTestResult::Pass)
                } else {
                    Ok(VisualTestResult::Fail {
                        diff_percentage: diff.diff_percentage,
                        diff_image: diff.diff_image,
                        baseline,
                        current: current.clone(),
                    })
                }
            },
            None => {
                // No baseline exists - create one
                self.storage.set_baseline(key, current).await?;
                Ok(VisualTestResult::BaselineCreated)
            }
        }
    }
}
```

### Platform Normalization

```rust
/// Normalize screenshots across platforms to reduce false positives
pub struct PlatformNormalizer {
    font_normalizer: FontNormalizer,
    subpixel_normalizer: SubpixelNormalizer,
}

impl PlatformNormalizer {
    pub fn normalize(&self, image: &Image, platform: &Platform) -> Image {
        let mut normalized = image.clone();
        
        // 1. Normalize sub-pixel rendering
        // Different platforms use different sub-pixel rendering (ClearType, FreeType, CoreText)
        normalized = self.subpixel_normalizer.normalize(&normalized);
        
        // 2. Normalize font rendering
        // Apply slight Gaussian blur to text regions to reduce font rendering differences
        let text_regions = self.detect_text_regions(&normalized);
        for region in text_regions {
            normalized = self.font_normalizer.blur_region(&normalized, &region, 0.5);
        }
        
        normalized
    }
}
```

**Estimated Complexity**: High (8-10 weeks)

---

## 4.9 Memory-Efficient Long-Running Sessions

### Architecture

```
+-----------------------------------------------------------+
|              Memory Management System                      |
+-----------------------------------------------------------+
|                                                             |
|  +------------------+  +------------------+                 |
|  | Context Pool     |  | Memory Monitor   |                 |
|  | (recycling)      |  | (pressure detect)|                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Handle Tracker   |  | Browser Recycler |                 |
|  | (leak detection) |  | (process restart)|                 |
|  +------------------+  +------------------+                 |
|                                                             |
|  +------------------+  +------------------+                 |
|  | Event Throttler  |  | Snapshot Manager |                 |
|  | (backpressure)   |  | (disk offload)   |                 |
|  +------------------+  +------------------+                 |
+-----------------------------------------------------------+
```

### Context Pool