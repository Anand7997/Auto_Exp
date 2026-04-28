# Part X: The Hybrid Executor — Best of Selenium + Playwright + Cypress + AI

> This is Part 10 of the [Next-Generation Browser Automation Engine Blueprint](./00_INDEX.md)

---

## 10.1 The Hybrid Execution Model

The key insight is that **no single execution model is optimal for all scenarios**. Our engine — **Nexus** — uses a **hybrid executor** that dynamically selects the best execution strategy:

```
+===================================================================+
|                    NEXUS HYBRID EXECUTOR                           |
+===================================================================+
|                                                                     |
|  +-------------------+  +-------------------+  +-----------------+ |
|  | Protocol Mode     |  | In-Browser Mode   |  | Grid Mode       | |
|  | (like Playwright) |  | (like Cypress)    |  | (like Selenium) | |
|  |                   |  |                   |  |                 | |
|  | CDP / BiDi / WIP  |  | Injected driver   |  | WebDriver +     | |
|  | Direct protocol   |  | Direct DOM access  |  | Distributed     | |
|  | Fast, full control|  | Fastest DOM ops    |  | Any browser     | |
|  +--------+----------+  +--------+----------+  +--------+--------+ |
|           |                       |                      |          |
|           +----------+------------+----------+-----------+          |
|                      |                       |                      |
|              +-------v-------+       +-------v-------+              |
|              | AI Strategy   |       | Fallback      |              |
|              | Selector      |       | Chain         |              |
|              | (picks best   |       | (if one mode  |              |
|              |  mode per op) |       |  fails, try   |              |
|              +---------------+       |  another)     |              |
|                                      +---------------+              |
+===================================================================+
```

### When to Use Each Mode

| Scenario | Best Mode | Why |
|---|---|---|
| DOM queries & assertions | **In-Browser** | Zero protocol overhead, synchronous access |
| Network interception | **Protocol** | Direct access to network stack |
| Input synthesis (click, type) | **Protocol** | OS-level events, more realistic |
| Screenshot/PDF | **Protocol** | Native browser rendering pipeline |
| Cross-origin navigation | **Protocol** | No iframe restrictions |
| Real device testing | **Grid** | WebDriver + Appium for real devices |
| Distributed execution | **Grid** | Session routing across machines |
| Time-travel debugging | **In-Browser** | Synchronous DOM snapshots |
| Visual assertions | **In-Browser** | Direct computed style access |
| File upload/download | **Protocol** | Browser-level file handling |
| Browser extension testing | **Protocol** | Extension API access |
| Legacy browser testing | **Grid** | WebDriver compatibility |

### The Execution Strategy Engine

```rust
pub struct HybridExecutor {
    protocol_executor: ProtocolExecutor,    // Playwright-style
    in_browser_executor: InBrowserExecutor, // Cypress-style
    grid_executor: GridExecutor,            // Selenium-style
    ai_strategy: AiStrategyEngine,          // AI picks the best mode
    fallback_chain: FallbackChain,
}

impl HybridExecutor {
    pub async fn execute(&self, command: Command) -> Result<CommandResult> {
        // AI decides the best execution mode for this command
        let strategy = self.ai_strategy.select_mode(&command).await;
        
        let result = match strategy.primary_mode {
            ExecutionMode::Protocol => {
                self.protocol_executor.execute(&command).await
            },
            ExecutionMode::InBrowser => {
                self.in_browser_executor.execute(&command).await
            },
            ExecutionMode::Grid => {
                self.grid_executor.execute(&command).await
            },
            ExecutionMode::Auto => {
                // AI couldn't decide — use heuristics
                self.auto_select_and_execute(&command).await
            }
        };
        
        // If primary mode fails, try fallback chain
        match result {
            Ok(r) => {
                // Record success for AI learning
                self.ai_strategy.record_outcome(&command, &strategy, true).await;
                Ok(r)
            },
            Err(e) if strategy.allow_fallback => {
                self.ai_strategy.record_outcome(&command, &strategy, false).await;
                self.fallback_chain.execute(&command, &e).await
            },
            Err(e) => Err(e),
        }
    }
    
    async fn auto_select_and_execute(&self, command: &Command) -> Result<CommandResult> {
        match &command.operation {
            // DOM queries are fastest in-browser
            Operation::QuerySelector { .. } | 
            Operation::QuerySelectorAll { .. } => {
                self.in_browser_executor.execute(command).await
            },
            
            // Network operations need protocol access
            Operation::InterceptRoute { .. } |
            Operation::FulfillRoute { .. } => {
                self.protocol_executor.execute(command).await
            },
            
            // Input needs protocol for realistic events
            Operation::Click { .. } |
            Operation::Fill { .. } |
            Operation::Type { .. } => {
                self.protocol_executor.execute(command).await
            },
            
            // Navigation needs protocol for cross-origin
            Operation::Navigate { .. } => {
                self.protocol_executor.execute(command).await
            },
            
            // Screenshots need protocol for full-page capture
            Operation::Screenshot { .. } => {
                self.protocol_executor.execute(command).await
            },
            
            // Default to protocol mode
            _ => self.protocol_executor.execute(command).await,
        }
    }
}
```

### In-Browser Executor (Cypress-Style)

```rust
pub struct InBrowserExecutor {
    /// JavaScript driver injected into the browser
    driver_script: String,
    /// WebSocket connection to the injected driver
    driver_connection: Option<WebSocketConnection>,
}

impl InBrowserExecutor {
    /// Inject the Nexus driver into the page
    pub async fn inject_driver(&mut self, page: &Page) -> Result<()> {
        // Inject via protocol (one-time cost)
        page.evaluate(&format!(r#"
            (() => {{
                // Create Nexus namespace
                window.__nexus = window.__nexus || {{}};
                
                // Inject the driver script
                {}
                
                // Set up WebSocket back-channel to Nexus server
                window.__nexus.ws = new WebSocket('ws://localhost:{}/__nexus_driver');
                window.__nexus.ws.onmessage = (event) => {{
                    const cmd = JSON.parse(event.data);
                    window.__nexus.executeCommand(cmd).then(result => {{
                        window.__nexus.ws.send(JSON.stringify({{ id: cmd.id, result }}));
                    }}).catch(error => {{
                        window.__nexus.ws.send(JSON.stringify({{ id: cmd.id, error: error.message }}));
                    }});
                }};
                
                // DOM query engine (runs synchronously in browser)
                window.__nexus.querySelector = (selector) => {{
                    // Direct DOM access — no protocol overhead!
                    return document.querySelector(selector);
                }};
                
                window.__nexus.querySelectorAll = (selector) => {{
                    return Array.from(document.querySelectorAll(selector));
                }};
                
                // Visibility check (synchronous)
                window.__nexus.isVisible = (element) => {{
                    const style = getComputedStyle(element);
                    const rect = element.getBoundingClientRect();
                    return style.display !== 'none' 
                        && style.visibility !== 'hidden'
                        && rect.width > 0 && rect.height > 0;
                }};
                
                // DOM snapshot for time-travel (synchronous)
                window.__nexus.snapshot = () => {{
                    return document.documentElement.outerHTML;
                }};
                
                // MutationObserver for reactive waiting
                window.__nexus.waitForMutation = () => {{
                    return new Promise(resolve => {{
                        const observer = new MutationObserver(() => {{
                            observer.disconnect();
                            resolve();
                        }});
                        observer.observe(document, {{ 
                            childList: true, subtree: true, 
                            attributes: true 
                        }});
                    }});
                }};
            }})();
        "#, self.driver_script, self.driver_port)).await?;
        
        Ok(())
    }
    
    pub async fn execute(&self, command: &Command) -> Result<CommandResult> {
        // Send command to in-browser driver via WebSocket
        let msg = serde_json::to_string(&command)?;
        self.driver_connection.as_ref().unwrap().send(&msg).await?;
        
        // Wait for response
        let response = self.driver_connection.as_ref().unwrap().recv().await?;
        serde_json::from_str(&response).map_err(Into::into)
    }
}
```

### Grid Executor (Selenium-Style)

```rust
pub struct GridExecutor {
    grid_url: String,
    http_client: reqwest::Client,
    sessions: DashMap<SessionId, GridSession>,
}

impl GridExecutor {
    pub async fn execute(&self, command: &Command) -> Result<CommandResult> {
        let session = self.get_or_create_session(command).await?;
        
        // Translate to WebDriver protocol
        let (method, path, body) = self.translate_to_webdriver(command, &session)?;
        
        // Send HTTP request to grid
        let response = self.http_client
            .request(method, format!("{}{}", self.grid_url, path))
            .json(&body)
            .send()
            .await?;
        
        // Translate response back
        self.translate_from_webdriver(response).await
    }
    
    fn translate_to_webdriver(&self, cmd: &Command, session: &GridSession) 
        -> Result<(Method, String, Value)> 
    {
        let sid = &session.session_id;
        match &cmd.operation {
            Operation::Navigate { url, .. } => Ok((
                Method::POST,
                format!("/session/{}/url", sid),
                json!({ "url": url }),
            )),
            Operation::Click { selector, .. } => {
                // First find element, then click
                // WebDriver requires two separate requests
                Ok((
                    Method::POST,
                    format!("/session/{}/element", sid),
                    json!({ "using": "css selector", "value": selector.to_css() }),
                ))
            },
            // ... translate all operations
            _ => Err(Error::UnsupportedInGridMode(cmd.operation.name())),
        }
    }
}
```

### Fallback Chain

```rust
pub struct FallbackChain {
    strategies: Vec<(ExecutionMode, Box<dyn Executor>)>,
}

impl FallbackChain {
    pub async fn execute(&self, command: &Command, original_error: &Error) -> Result<CommandResult> {
        let mut last_error = original_error.clone();
        
        for (mode, executor) in &self.strategies {
            log::info!("Falling back to {:?} mode for {:?}", mode, command.operation.name());
            
            match executor.execute(command).await {
                Ok(result) => {
                    log::info!("Fallback to {:?} succeeded", mode);
                    return Ok(result);
                },
                Err(e) => {
                    log::warn!("Fallback to {:?} also failed: {}", mode, e);
                    last_error = e;
                    continue;
                }
            }
        }
        
        Err(last_error)
    }
}
```

---

## 10.2 AI Integration — Making Every Component Smarter

### AI Architecture Overview

```
+===================================================================+
|                    NEXUS AI LAYER                                   |
+===================================================================+
|                                                                     |
|  +-------------------+  +-------------------+  +-----------------+ |
|  | AI Selector       |  | AI Test Generator |  | AI Failure      | |
|  | Engine            |  |                   |  | Analyzer        | |
|  | - Self-healing    |  | - From URL        |  | - Root cause    | |
|  | - Best selector   |  | - From BRD/spec   |  | - Fix suggest   | |
|  | - Stability score |  | - From recording  |  | - Flake detect  | |
|  +-------------------+  +-------------------+  +-----------------+ |
|                                                                     |
|  +-------------------+  +-------------------+  +-----------------+ |
|  | AI Strategy       |  | AI Visual         |  | AI Performance  | |
|  | Engine            |  | Validator         |  | Optimizer       | |
|  | - Mode selection  |  | - Layout check    |  | - Parallel plan | |
|  | - Timeout tuning  |  | - Content verify  |  | - Wait tuning   | |
|  | - Retry policy    |  | - Responsive test |  | - Cache strategy| |
|  +-------------------+  +-------------------+  +-----------------+ |
|                                                                     |
|  +-------------------+  +-------------------+  +-----------------+ |
|  | AI Anti-Detection |  | AI Code Generator |  | AI Maintenance  | |
|  | - Behavior model  |  | - Natural lang    |  | - Selector rot  | |
|  | - Fingerprint     |  | - Step-by-step    |  | - Test health   | |
|  | - Timing patterns |  | - Multi-language  |  | - Deprecation   | |
|  +-------------------+  +-------------------+  +-----------------+ |
+===================================================================+
```

### 10.2.1 AI Selector Engine

The AI selector engine goes far beyond simple self-healing. It uses multiple AI models:

```rust
pub struct AiSelectorEngine {
    /// LLM for understanding page semantics
    semantic_model: Arc<dyn LlmProvider>,
    /// Lightweight model for element identity matching
    identity_model: Arc<ElementIdentityModel>,
    /// Embedding model for selector similarity
    embedding_model: Arc<SelectorEmbeddingModel>,
    /// Historical selector performance data
    history: SelectorHistory,
}

impl AiSelectorEngine {
    /// Generate the best selector for an element using AI
    pub async fn generate_best_selector(
        &self, 
        page: &Page, 
        element: &ElementHandle
    ) -> Result<RankedSelectors> {
        // 1. Capture element context
        let context = self.capture_element_context(page, element).await?;
        
        // 2. Generate candidate selectors
        let candidates = self.generate_candidates(&context);
        
        // 3. Score each candidate using AI
        let mut scored = Vec::new();
        for candidate in &candidates {
            let score = self.score_selector(candidate, &context).await;
            scored.push(ScoredSelector {
                selector: candidate.clone(),
                stability_score: score.stability,      // How likely to survive DOM changes
                uniqueness_score: score.uniqueness,    // How uniquely it identifies the element
                readability_score: score.readability,  // How human-readable it is
                performance_score: score.performance,  // How fast it resolves
                overall_score: score.overall,
            });
        }
        
        // 4. Sort by overall score
        scored.sort_by(|a, b| b.overall_score.partial_cmp(&a.overall_score).unwrap());
        
        Ok(RankedSelectors { selectors: scored })
    }
    
    async fn score_selector(&self, selector: &Selector, context: &ElementContext) -> SelectorScore {
        // Use the embedding model to predict selector stability
        let embedding = self.embedding_model.embed(selector);
        
        // Check historical data for similar selectors
        let historical_stability = self.history
            .get_stability_for_similar(embedding)
            .unwrap_or(0.5);
        
        // Heuristic scoring
        let stability = match selector {
            Selector::TestId(_) => 0.95,           // Test IDs are very stable
            Selector::Role(_, _) => 0.90,          // ARIA roles are stable
            Selector::Label(_) => 0.85,            // Labels are fairly stable
            Selector::Text(_) => 0.70,             // Text can change
            Selector::Css(css) if css.contains("nth-child") => 0.30, // Position-based = fragile
            Selector::Css(css) if css.contains("[class=") => 0.40,   // Class-based = moderate
            Selector::Css(_) => 0.60,              // General CSS
            Selector::XPath(_) => 0.40,            // XPath is often fragile
            _ => 0.50,
        };
        
        // Blend heuristic with historical data
        let blended_stability = stability * 0.6 + historical_stability * 0.4;
        
        SelectorScore {
            stability: blended_stability,
            uniqueness: self.check_uniqueness(selector, context),
            readability: self.score_readability(selector),
            performance: self.score_performance(selector),
            overall: blended_stability * 0.4 
                   + self.check_uniqueness(selector, context) * 0.3
                   + self.score_readability(selector) * 0.2
                   + self.score_performance(selector) * 0.1,
        }
    }
    
    /// Use LLM to understand what an element "is" semantically
    pub async fn semantic_identify(&self, page: &Page, element: &ElementHandle) -> Result<String> {
        let html = element.outer_html().await?;
        let surrounding = self.get_surrounding_context(page, element).await?;
        
        let prompt = format!(
            "Given this HTML element and its surrounding context, describe what this element \
             is in one sentence. Focus on its purpose and role in the UI.\n\n\
             Element: {}\n\nSurrounding context: {}\n\nPage title: {}",
            html, surrounding, page.title().await?
        );
        
        let description = self.semantic_model.complete(&prompt).await?;
        // Example output: "The primary login submit button in the authentication form"
        
        Ok(description)
    }
}
```

### 10.2.2 AI Test Generator

```rust
pub struct AiTestGenerator {
    llm: Arc<dyn LlmProvider>,
    vision_model: Arc<dyn VisionModel>,
    page_analyzer: PageAnalyzer,
}

impl AiTestGenerator {
    /// Generate tests from a URL by analyzing the page
    pub async fn generate_from_url(
        &self, 
        page: &Page, 
        url: &str,
        options: TestGenOptions
    ) -> Result<Vec<GeneratedTest>> {
        // 1. Navigate and analyze the page
        page.goto(url).await?;
        let screenshot = page.screenshot(ScreenshotOptions::full_page()).await?;
        let dom = page.content().await?;
        let accessibility_tree = page.accessibility_snapshot().await?;
        
        // 2. Use vision model to understand the page layout
        let visual_analysis = self.vision_model.analyze(&screenshot).await?;
        // Output: "This is a login page with email field, password field, 
        //          submit button, forgot password link, and social login options"
        
        // 3. Use LLM to generate test scenarios
        let prompt = format!(
            "You are a QA engineer. Analyze this web page and generate comprehensive \
             test scenarios.\n\n\
             Page URL: {}\n\
             Visual Analysis: {}\n\
             Accessibility Tree: {}\n\
             DOM Structure (simplified): {}\n\n\
             Generate test scenarios in this JSON format:\n\
             [{{\n\
               \"name\": \"test name\",\n\
               \"steps\": [{{\"action\": \"click|fill|navigate|assert\", \
                            \"target\": \"selector\", \"value\": \"...\"}}\n],\n\
               \"assertions\": [{{\"type\": \"visible|text|url|count\", \
                                 \"target\": \"selector\", \"expected\": \"...\"}}\n]\n\
             }}]",
            url, visual_analysis, 
            self.simplify_ax_tree(&accessibility_tree),
            self.simplify_dom(&dom)
        );
        
        let scenarios_json = self.llm.complete(&prompt).await?;
        let scenarios: Vec<TestScenario> = serde_json::from_str(&scenarios_json)?;
        
        // 4. Convert scenarios to executable tests
        let mut tests = Vec::new();
        for scenario in scenarios {
            let test = self.scenario_to_test(&scenario, &options).await?;
            tests.push(test);
        }
        
        // 5. Validate generated tests by dry-running them
        for test in &mut tests {
            let validation = self.validate_test(page, test).await;
            test.validation_status = validation;
        }
        
        Ok(tests)
    }
    
    /// Generate tests from a BRD (Business Requirements Document)
    pub async fn generate_from_brd(
        &self,
        brd_content: &str,
        app_url: &str,
        options: TestGenOptions
    ) -> Result<Vec<GeneratedTest>> {
        // 1. Extract test scenarios from BRD using LLM
        let prompt = format!(
            "Extract all testable scenarios from this Business Requirements Document. \
             For each scenario, identify:\n\
             - The user story or requirement being tested\n\
             - The preconditions\n\
             - The step-by-step actions\n\
             - The expected outcomes\n\n\
             BRD Content:\n{}\n\n\
             Application URL: {}\n\n\
             Output as JSON array of test scenarios.",
            brd_content, app_url
        );
        
        let scenarios = self.llm.complete(&prompt).await?;
        
        // 2. For each scenario, generate concrete selectors by analyzing the app
        // ... (navigate to app, match BRD steps to UI elements)
        
        // 3. Generate executable test code
        // ...
        
        todo!()
    }
    
    /// Generate tests from a user recording (enhanced codegen)
    pub async fn generate_from_recording(
        &self,
        recording: &ActionRecording,
        options: TestGenOptions
    ) -> Result<Vec<GeneratedTest>> {
        // 1. Analyze the recording to understand intent
        let prompt = format!(
            "Analyze this sequence of user actions and determine:\n\
             1. What is the user trying to accomplish?\n\
             2. What are the key assertions that should be made?\n\
             3. What edge cases should be tested?\n\
             4. What data variations should be tested?\n\n\
             Actions:\n{}",
            self.format_recording(recording)
        );
        
        let analysis = self.llm.complete(&prompt).await?;
        
        // 2. Generate the main test + edge case tests + data-driven tests
        // ...
        
        todo!()
    }
}
```

### 10.2.3 AI Failure Analyzer

```rust
pub struct AiFailureAnalyzer {
    llm: Arc<dyn LlmProvider>,
    history: TestHistoryDb,
}

impl AiFailureAnalyzer {
    /// Analyze a test failure and provide root cause + fix suggestion
    pub async fn analyze_failure(
        &self,
        test: &TestInfo,
        error: &TestError,
        trace: &ExecutionTrace,
    ) -> Result<FailureAnalysis> {
        // 1. Gather context
        let recent_runs = self.history.get_recent_runs(&test.id, 20).await?;
        let flakiness_rate = self.calculate_flakiness(&recent_runs);
        let last_code_change = self.history.get_last_code_change(&test.id).await?;
        
        // 2. Classify the failure
        let classification = self.classify_failure(error, trace);
        
        // 3. Use LLM for deep analysis
        let prompt = format!(
            "Analyze this test failure and provide:\n\
             1. Root cause (one sentence)\n\
             2. Category (selector_broken | timing_issue | app_bug | test_bug | environment)\n\
             3. Suggested fix (code snippet)\n\
             4. Confidence (0-1)\n\n\
             Test: {}\n\
             Error: {}\n\
             Last action before failure: {}\n\
             Screenshot at failure: [described as: {}]\n\
             Flakiness rate: {}%\n\
             Last code change: {}\n\
             Recent pass/fail pattern: {}",
            test.name,
            error.message,
            trace.last_action_description(),
            trace.failure_screenshot_description(),
            flakiness_rate * 100.0,
            last_code_change.map(|c| c.summary.clone()).unwrap_or_default(),
            self.format_run_pattern(&recent_runs),
        );
        
        let analysis = self.llm.complete(&prompt).await?;
        
        // 4. Parse and return structured analysis
        Ok(FailureAnalysis {
            root_cause: analysis.root_cause,
            category: analysis.category,
            suggested_fix: analysis.suggested_fix,
            confidence: analysis.confidence,
            is_flaky: flakiness_rate > 0.1,
            similar_failures: self.find_similar_failures(error).await?,
        })
    }
    
    fn classify_failure(&self, error: &TestError, trace: &ExecutionTrace) -> FailureCategory {
        // Quick heuristic classification before LLM analysis
        if error.message.contains("Timeout") && error.message.contains("selector") {
            FailureCategory::SelectorBroken
        } else if error.message.contains("Timeout") && error.message.contains("navigation") {
            FailureCategory::TimingIssue
        } else if error.message.contains("net::ERR") {
            FailureCategory::NetworkError
        } else if error.message.contains("assertion") {
            FailureCategory::AssertionFailed
        } else {
            FailureCategory::Unknown
        }
    }
}
```

### 10.2.4 AI Strategy Engine (Execution Mode Selection)

```rust
pub struct AiStrategyEngine {
    /// Lightweight model trained on execution history
    model: StrategyModel,
    /// Historical execution data
    history: ExecutionHistory,
}

impl AiStrategyEngine {
    pub async fn select_mode(&self, command: &Command) -> ExecutionStrategy {
        // Features for the model
        let features = StrategyFeatures {
            operation_type: command.operation.type_id(),
            selector_type: command.operation.selector_type(),
            page_complexity: self.estimate_page_complexity(command),
            network_dependency: command.operation.has_network_dependency(),
            cross_origin: command.operation.is_cross_origin(),
            historical_success_rate: self.history
                .get_mode_success_rate(&command.operation)
                .await,
            current_load: self.get_system_load(),
        };
        
        // Model predicts best mode
        let prediction = self.model.predict(&features);
        
        ExecutionStrategy {
            primary_mode: prediction.best_mode,
            fallback_modes: prediction.fallback_order,
            allow_fallback: true,
            timeout_adjustment: prediction.timeout_multiplier,
            retry_policy: prediction.retry_policy,
        }
    }
    
    pub async fn record_outcome(
        &self, 
        command: &Command, 
        strategy: &ExecutionStrategy, 
        success: bool
    ) {
        // Record for continuous learning
        self.history.record(ExecutionRecord {
            command_type: command.operation.type_id(),
            mode_used: strategy.primary_mode,
            success,
            duration: command.duration(),
            timestamp: Utc::now(),
        }).await;
        
        // Periodically retrain the model
        if self.history.records_since_last_train() > 1000 {
            self.retrain_model().await;
        }
    }
}
```

### 10.2.5 AI Visual Validator

```rust
pub struct AiVisualValidator {
    vision_model: Arc<dyn VisionModel>,
    llm: Arc<dyn LlmProvider>,
}

impl AiVisualValidator {
    /// Validate page layout using AI vision
    pub async fn validate_layout(
        &self,
        screenshot: &[u8],
        expectations: &[LayoutExpectation],
    ) -> Result<LayoutValidation> {
        let analysis = self.vision_model.analyze(screenshot).await?;
        
        let prompt = format!(
            "Analyze this web page screenshot and verify these layout expectations:\n\n\
             {}\n\n\
             Page analysis: {}\n\n\
             For each expectation, respond with PASS or FAIL and a brief explanation.",
            expectations.iter()
                .map(|e| format!("- {}", e.description))
                .collect::<Vec<_>>()
                .join("\n"),
            analysis
        );
        
        let validation = self.llm.complete(&prompt).await?;
        
        Ok(LayoutValidation::parse(&validation))
    }
    
    /// Detect visual regressions using AI (beyond pixel diff)
    pub async fn smart_visual_diff(
        &self,
        baseline: &[u8],
        current: &[u8],
    ) -> Result<SmartDiffResult> {
        // 1. Traditional pixel diff
        let pixel_diff = PerceptualDiff::new(0.1).compare(baseline, current);
        
        // 2. If pixel diff finds changes, use AI to classify them
        if !pixel_diff.matches {
            let prompt = format!(
                "Compare these two screenshots of a web page. \
                 The pixel diff found {}% difference.\n\n\
                 Classify each difference as:\n\
                 - REGRESSION: A real visual bug\n\
                 - ACCEPTABLE: Expected change (content update, animation state)\n\
                 - NOISE: Rendering difference (anti-aliasing, font rendering)\n\n\
                 Provide your analysis.",
                pixel_diff.diff_percentage
            );
            
            let ai_analysis = self.vision_model.compare(baseline, current, &prompt).await?;
            
            return Ok(SmartDiffResult {
                pixel_diff,
                ai_classification: ai_analysis.classification,
                is_regression: ai_analysis.has_regressions,
                explanation: ai_analysis.explanation,
            });
        }
        
        Ok(SmartDiffResult {
            pixel_diff,
            ai_classification: DiffClassification::NoChange,
            is_regression: false,
            explanation: "No visual differences detected".to_string(),
        })
    }
}
```

### 10.2.6 AI Performance Optimizer

```rust
pub struct AiPerformanceOptimizer {
    history: PerformanceHistory,
    model: PerformanceModel,
}

impl AiPerformanceOptimizer {
    /// Optimize test execution plan
    pub async fn optimize_execution_plan(
        &self,
        tests