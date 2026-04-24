# P1-B: AI Natural Language Test Authoring - UI Flow Diagram

## User Interface Flow

### Step 1: Test Steps Grid View
```
┌─────────────────────────────────────────────────────────────────┐
│  Test Case: "Login and Navigate to Dashboard"                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  [+ Add Step]  [Generate with AI ✨]  [Reusable Design]         │  ← NEW BUTTON
│                                                                   │
├─────────────────────────────────────────────────────────────────┤
│  Step #  │ Description        │ Page      │ Element    │ Action  │
├──────────┼────────────────────┼───────────┼────────────┼─────────┤
│  1       │ Navigate to login  │ Login Pg  │ username   │ CLICK   │
│  2       │ Enter username     │ Login Pg  │ username   │ TYPE    │
│  3       │ Enter password     │ Login Pg  │ password   │ TYPE    │
│  4       │ Click login button │ Login Pg  │ login_btn  │ CLICK   │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

### Step 2: User Clicks "Generate with AI ✨" Button
```
┌─────────────────────────────────────────────────────────────────┐
│  Test Case: "Login and Navigate to Dashboard"                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  [+ Add Step]  [Generate with AI ✨] ← CLICKED                  │
│                                                                   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  MODAL OPENS: "Generate Test Steps from Natural Language"│   │
│  │                                                            │   │
│  │  ┌────────────────────────────────────────────────────┐  │   │
│  │  │ Describe what you want to test:                    │  │   │
│  │  │                                                     │  │   │
│  │  │ ┌──────────────────────────────────────────────┐  │  │   │
│  │  │ │ Login with valid credentials and navigate   │  │  │   │
│  │  │ │ to the dashboard                            │  │  │   │
│  │  │ │                                              │  │  │   │
│  │  │ │                                              │  │  │   │
│  │  │ │                                              │  │  │   │
│  │  │ └──────────────────────────────────────────────┘  │  │   │
│  │  │                                                     │  │   │
│  │  │ Character count: 52 / 2000                         │  │   │
│  │  │                                                     │  │   │
│  │  │ Model: [GPT-4 ▼]                                   │  │   │
│  │  │                                                     │  │   │
│  │  │ [Clear]  [Cancel]  [Generate]                      │  │   │
│  │  └────────────────────────────────────────────────────┘  │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

### Step 3: User Types Natural Language Prompt
```
┌─────────────────────────────────────────────────────────────────┐
│  MODAL: "Generate Test Steps from Natural Language"             │
│                                                                   │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ Describe what you want to test:                        │     │
│  │                                                         │     │
│  │ ┌──────────────────────────────────────────────────┐   │     │
│  │ │ Login with valid credentials and navigate to    │   │     │
│  │ │ the dashboard                                   │   │     │
│  │ │                                                  │   │     │
│  │ │ ← USER TYPES HERE                               │   │     │
│  │ │                                                  │   │     │
│  │ └──────────────────────────────────────────────────┘   │     │
│  │                                                         │     │
│  │ Character count: 52 / 2000                             │     │
│  │                                                         │     │
│  │ Model: [GPT-4 ▼]                                       │     │
│  │                                                         │     │
│  │ [Clear]  [Cancel]  [Generate]                          │     │
│  └────────────────────────────────────────────────────────┘     │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

### Step 4: User Clicks "Generate" Button
```
┌─────────────────────────────────────────────────────────────────┐
│  MODAL: "Generate Test Steps from Natural Language"             │
│                                                                   │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ Describe what you want to test:                        │     │
│  │                                                         │     │
│  │ ┌──────────────────────────────────────────────────┐   │     │
│  │ │ Login with valid credentials and navigate to    │   │     │
│  │ │ the dashboard                                   │   │     │
│  │ │                                                  │   │     │
│  │ └──────────────────────────────────────────────────┘   │     │
│  │                                                         │     │
│  │ Character count: 52 / 2000                             │     │
│  │                                                         │     │
│  │ Model: [GPT-4 ▼]                                       │     │
│  │                                                         │     │
│  │ [Clear]  [Cancel]  [Generate ⏳]  ← LOADING            │     │
│  │                                                         │     │
│  │ ⏳ Generating test steps...                             │     │
│  └────────────────────────────────────────────────────────┘     │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

### Step 5: AI Generates Steps - Preview Shown
```
┌─────────────────────────────────────────────────────────────────┐
│  MODAL: "Generated Test Steps Preview"                          │
│                                                                   │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ ✅ Steps Generated Successfully                        │     │
│  │                                                         │     │
│  │ Confidence Score: ████████░ 87%                        │     │
│  │                                                         │     │
│  │ ⚠️  Warnings:                                           │     │
│  │    • "dashboard_button" was inferred (not in project)  │     │
│  │                                                         │     │
│  │ Generated Steps:                                        │     │
│  │ ┌──────────────────────────────────────────────────┐   │     │
│  │ │ 1. Navigate to login page                        │   │     │
│  │ │    Page: Login Page                              │   │     │
│  │ │    Element: login_page_url                       │   │     │
│  │ │    Action: NAVIGATE_TO_URL                       │   │     │
│  │ │    XPath: //div[@id='login-container']           │   │     │
│  │ │    Value: https://app.example.com/login          │   │     │
│  │ │                                                   │   │     │
│  │ │ 2. Enter username                                │   │     │
│  │ │    Page: Login Page                              │   │     │
│  │ │    Element: username_field                       │   │     │
│  │ │    Action: CLICK_AND_TYPE                        │   │     │
│  │ │    XPath: //input[@id='username']                │   │     │
│  │ │    Value: test_user@example.com                  │   │     │
│  │ │                                                   │   │     │
│  │ │ 3. Enter password                                │   │     │
│  │ │    Page: Login Page                              │   │     │
│  │ │    Element: password_field                       │   │     │
│  │ │    Action: CLICK_AND_TYPE                        │   │     │
│  │ │    XPath: //input[@id='password']                │   │     │
│  │ │    Value: password123                            │   │     │
│  │ │                                                   │   │     │
│  │ │ 4. Click login button                            │   │     │
│  │ │    Page: Login Page                              │   │     │
│  │ │    Element: login_button                         │   │     │
│  │ │    Action: CLICK                                 │   │     │
│  │ │    XPath: //button[@id='login-btn']              │   │     │
│  │ │    Value: (empty)                                │   │     │
│  │ │                                                   │   │     │
│  │ │ 5. Verify dashboard loaded                       │   │     │
│  │ │    Page: Dashboard                               │   │     │
│  │ │    Element: dashboard_header                     │   │     │
│  │ │    Action: ASSERTION                             │   │     │
│  │ │    XPath: //h1[contains(text(), 'Dashboard')]    │   │     │
│  │ │    Value: (empty)                                │   │     │
│  │ └──────────────────────────────────────────────────┘   │     │
│  │                                                         │     │
│  │ [Discard]  [Append Steps]                              │     │
│  └────────────────────────────────────────────────────────┘     │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

### Step 6: User Clicks "Append Steps"
```
┌─────────────────────────────────────────────────────────────────┐
│  Test Case: "Login and Navigate to Dashboard"                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  [+ Add Step]  [Generate with AI ✨]  [Reusable Design]         │
│                                                                   │
│  ✅ 5 steps appended successfully!                              │
│                                                                   │
├─────────────────────────────────────────────────────────────────┤
│  Step #  │ Description        │ Page      │ Element    │ Action  │
├──────────┼────────────────────┼───────────┼────────────┼─────────┤
│  1       │ Navigate to login  │ Login Pg  │ login_page │ NAVIGATE│
│  2       │ Enter username     │ Login Pg  │ username   │ CLICK_  │
│  3       │ Enter password     │ Login Pg  │ password   │ CLICK_  │
│  4       │ Click login button │ Login Pg  │ login_btn  │ CLICK   │
│  5       │ Verify dashboard   │ Dashboard │ dashboard_ │ ASSERT  │
│                                                                   │
│  ← NEW STEPS ADDED TO GRID                                       │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## Detailed Component Structure

### AIGenerationModal Component

```typescript
<Dialog open={isOpen} onOpenChange={onClose}>
  <DialogContent className="max-w-2xl">
    <DialogHeader>
      <DialogTitle>Generate Test Steps from Natural Language</DialogTitle>
    </DialogHeader>

    {/* State: Input */}
    {!generatedSteps.length && (
      <div className="space-y-4">
        <div>
          <Label>Describe what you want to test:</Label>
          <Textarea
            placeholder="e.g., Login with valid credentials and navigate to dashboard"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            maxLength={2000}
            rows={6}
            disabled={isLoading}
          />
          <div className="text-sm text-gray-500 mt-1">
            {prompt.length} / 2000 characters
          </div>
        </div>

        <div>
          <Label>Model (Optional):</Label>
          <Select value={selectedModel} onValueChange={setSelectedModel}>
            <SelectTrigger>
              <SelectValue placeholder="Use default model" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="gpt-4">GPT-4</SelectItem>
              <SelectItem value="gpt-3.5-turbo">GPT-3.5 Turbo</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex gap-2 justify-end">
          <Button variant="outline" onClick={() => setPrompt('')}>
            Clear
          </Button>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button 
            onClick={handleGenerate} 
            disabled={!prompt.trim() || isLoading}
          >
            {isLoading ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Generating...
              </>
            ) : (
              <>
                <Wand2 className="mr-2 h-4 w-4" />
                Generate
              </>
            )}
          </Button>
        </div>
      </div>
    )}

    {/* State: Loading */}
    {isLoading && (
      <div className="flex flex-col items-center justify-center py-8">
        <Loader2 className="h-8 w-8 animate-spin mb-4" />
        <p>Generating test steps...</p>
      </div>
    )}

    {/* State: Error */}
    {error && !isLoading && (
      <div className="bg-red-50 border border-red-200 rounded p-4">
        <p className="text-red-800">{error}</p>
        <Button 
          variant="outline" 
          onClick={() => setError('')}
          className="mt-4"
        >
          Try Again
        </Button>
      </div>
    )}

    {/* State: Preview */}
    {generatedSteps.length > 0 && !isLoading && (
      <div className="space-y-4">
        <div className="bg-green-50 border border-green-200 rounded p-4">
          <p className="text-green-800 font-semibold">✅ Steps Generated Successfully</p>
        </div>

        <div>
          <Label>Confidence Score:</Label>
          <div className="flex items-center gap-2">
            <div className="flex-1 bg-gray-200 rounded-full h-2">
              <div 
                className="bg-blue-500 h-2 rounded-full" 
                style={{ width: `${confidenceScore * 100}%` }}
              />
            </div>
            <span className="text-sm font-semibold">{Math.round(confidenceScore * 100)}%</span>
          </div>
        </div>

        {warnings.length > 0 && (
          <div className="bg-yellow-50 border border-yellow-200 rounded p-4">
            <p className="font-semibold text-yellow-800 mb-2">⚠️ Warnings:</p>
            <ul className="list-disc list-inside space-y-1">
              {warnings.map((warning, idx) => (
                <li key={idx} className="text-yellow-700 text-sm">{warning}</li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <Label>Generated Steps:</Label>
          <div className="border rounded p-4 max-h-96 overflow-y-auto space-y-3">
            {generatedSteps.map((step, idx) => (
              <div key={idx} className="border-l-4 border-blue-500 pl-4 py-2">
                <p className="font-semibold">{step.step_no}. {step.test_step_description}</p>
                <div className="text-sm text-gray-600 mt-1 space-y-1">
                  <p><strong>Page:</strong> {step.page}</p>
                  <p><strong>Element:</strong> {step.element_name}</p>
                  <p><strong>Action:</strong> {step.action_type}</p>
                  <p><strong>XPath:</strong> <code className="bg-gray-100 px-2 py-1 rounded">{step.xpath}</code></p>
                  {step.values && <p><strong>Value:</strong> {step.values}</p>}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex gap-2 justify-end">
          <Button variant="outline" onClick={handleDiscard}>
            Discard
          </Button>
          <Button onClick={handleAppend}>
            Append Steps
          </Button>
        </div>
      </div>
    )}
  </DialogContent>
</Dialog>
```

---

## Integration with TestStepsGrid

```typescript
const TestStepsGrid = forwardRef<TestStepsGridRef, TestStepsGridProps>(({
  selectedProject,
  selectedModule,
  testSteps,
  onTestStepsChange,
  // ... other props
}, ref) => {
  const [isAIModalOpen, setIsAIModalOpen] = useState(false);

  const handleAppendAISteps = (newSteps: TestStep[]) => {
    // Renumber existing steps
    const maxStepNo = Math.max(0, ...testSteps.map(s => s.step_no));
    
    // Renumber new steps
    const renumberedSteps = newSteps.map((step, idx) => ({
      ...step,
      step_no: maxStepNo + idx + 1,
      id: Math.max(0, ...testSteps.map(s => s.id)) + idx + 1
    }));

    // Append to existing steps
    const updatedSteps = [...testSteps, ...renumberedSteps];
    onTestStepsChange(updatedSteps);
    
    setIsAIModalOpen(false);
    toast({
      title: "Steps Added",
      description: `${newSteps.length} test steps added successfully`,
    });
  };

  return (
    <>
      <div className="flex gap-2 mb-4">
        <Button onClick={() => setIsAddingNewStep(true)}>
          <PlusCircle className="mr-2 h-4 w-4" />
          Add Step
        </Button>
        
        <Button 
          onClick={() => setIsAIModalOpen(true)}
          variant="secondary"
        >
          <Wand2 className="mr-2 h-4 w-4" />
          Generate with AI
        </Button>

        {showReusableDesignButton && (
          <Button onClick={() => setIsReusableDesignOpen(true)}>
            <Layers3 className="mr-2 h-4 w-4" />
            Reusable Design
          </Button>
        )}
      </div>

      {/* Test Steps Grid */}
      {/* ... existing grid code ... */}

      {/* AI Generation Modal */}
      <AIGenerationModal
        isOpen={isAIModalOpen}
        onClose={() => setIsAIModalOpen(false)}
        onAppendSteps={handleAppendAISteps}
        selectedProject={selectedProject}
        selectedModule={selectedModule}
      />
    </>
  );
});
```

---

## Summary

**Where does the user type?**
1. User clicks **"Generate with AI ✨"** button above the test steps grid
2. A **modal dialog** opens with a large **textarea**
3. User types their natural language instruction (e.g., "Login with valid credentials and navigate to dashboard")
4. User clicks **"Generate"** button
5. AI generates steps and shows a **preview** with confidence score and warnings
6. User clicks **"Append Steps"** to add them to the test case

The entire interaction happens in a **modal popup** without leaving the test case editor.
