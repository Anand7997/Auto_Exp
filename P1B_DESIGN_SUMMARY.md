# P1-B: AI Natural Language Test Authoring - Complete Design Summary

## Quick Answer: Where Does User Type?

**User types in a modal dialog that opens when they click the "Generate with AI ✨" button above the test steps grid.**

```
Test Steps Grid
    ↓
[+ Add Step] [Generate with AI ✨] ← Click here
    ↓
Modal Opens with Textarea
    ↓
User types: "Login with valid credentials and navigate to dashboard"
    ↓
Click "Generate" button
    ↓
AI generates steps
    ↓
Preview shown with confidence score
    ↓
Click "Append Steps" to add to test case
```

---

## Feature Overview

### What It Does
- Users describe test steps in plain English
- AI generates complete, structured test steps
- Each step includes: page, element, action, xpath, values
- Steps are previewed before appending
- Confidence score shows quality (0-100%)
- Warnings alert to potential issues

### Where It Lives
- **Backend Service:** `new_backend/ai/ai_authoring_service.py`
- **Backend API:** `new_backend/ai/routes.py` → `POST /api/ai/generate-steps-from-text`
- **Frontend Component:** `src/components/TestStepsGrid.tsx` → `AIGenerationModal`
- **Integration:** TestStepsGrid component

---

## Architecture Overview

### 1. Backend Service Function
```python
def generate_steps_from_natural_language(
    prompt: str,                    # "Login with valid credentials..."
    project_context: dict,          # Pages & page objects from project
    selected_model: str | None = None
) -> dict[str, Any]:
    """
    Returns:
    {
        "steps": [
            {
                "step_no": 1,
                "test_step_description": "Navigate to login page",
                "page": "Login Page",
                "element_name": "username_field",
                "action_type": "CLICK_AND_TYPE",
                "xpath": "//input[@id='username']",
                "values": "test_user@example.com"
            },
            ...
        ],
        "model_used": "gpt-4",
        "confidence_score": 0.87,
        "warnings": ["Some elements were inferred"]
    }
    """
```

### 2. Backend API Endpoint
```
POST /api/ai/generate-steps-from-text

Request:
{
  "prompt": "Login with valid credentials and navigate to dashboard",
  "project_id": 1,
  "module_id": 2,
  "selected_model": "gpt-4" (optional)
}

Response (200):
{
  "success": true,
  "steps": [...],
  "model_used": "gpt-4",
  "confidence_score": 0.87,
  "warnings": []
}

Response (400/500):
{
  "error": "Invalid project or module"
}
```

### 3. Frontend Modal Component
```typescript
<AIGenerationModal
  isOpen={isAIModalOpen}
  onClose={() => setIsAIModalOpen(false)}
  onAppendSteps={handleAppendAISteps}
  selectedProject={selectedProject}
  selectedModule={selectedModule}
/>
```

**Modal States:**
1. **Input State** - User enters prompt
2. **Loading State** - Spinner while generating
3. **Error State** - Shows error message
4. **Preview State** - Shows generated steps with confidence score

---

## User Interface

### Button Location
```
┌─────────────────────────────────────────────────────┐
│ Test Case: "Login and Navigate to Dashboard"        │
├─────────────────────────────────────────────────────┤
│                                                      │
│ [+ Add Step] [Generate with AI ✨] [Reusable Design]│
│              ↑ NEW BUTTON                           │
│                                                      │
├─────────────────────────────────────────────────────┤
│ Step # │ Description │ Page │ Element │ Action      │
├────────┼─────────────┼──────┼─────────┼─────────────┤
│ 1      │ Navigate... │ ...  │ ...     │ ...         │
│ 2      │ Enter...    │ ...  │ ...     │ ...         │
└─────────────────────────────────────────────────────┘
```

### Modal Dialog
```
┌──────────────────────────────────────────────────────┐
│ Generate Test Steps from Natural Language            │
├──────────────────────────────────────────────────────┤
│                                                       │
│ Describe what you want to test:                      │
│ ┌────────────────────────────────────────────────┐   │
│ │ Login with valid credentials and navigate to  │   │
│ │ the dashboard                                  │   │
│ │                                                │   │
│ │ ← USER TYPES HERE                             │   │
│ │                                                │   │
│ └────────────────────────────────────────────────┘   │
│                                                       │
│ Character count: 52 / 2000                           │
│                                                       │
│ Model: [GPT-4 ▼]                                     │
│                                                       │
│ [Clear] [Cancel] [Generate]                          │
│                                                       │
└──────────────────────────────────────────────────────┘
```

### Preview After Generation
```
┌──────────────────────────────────────────────────────┐
│ Generated Test Steps Preview                         │
├──────────────────────────────────────────────────────┤
│                                                       │
│ ✅ Steps Generated Successfully                      │
│                                                       │
│ Confidence Score: ████████░ 87%                      │
│                                                       │
│ ⚠️ Warnings:                                          │
│    • "dashboard_button" was inferred                 │
│                                                       │
│ Generated Steps:                                      │
│ ┌────────────────────────────────────────────────┐   │
│ │ 1. Navigate to login page                      │   │
│ │    Page: Login Page                            │   │
│ │    Element: login_page_url                     │   │
│ │    Action: NAVIGATE_TO_URL                     │   │
│ │    XPath: //div[@id='login-container']         │   │
│ │    Value: https://app.example.com/login        │   │
│ │                                                │   │
│ │ 2. Enter username                              │   │
│ │    Page: Login Page                            │   │
│ │    Element: username_field                     │   │
│ │    Action: CLICK_AND_TYPE                      │   │
│ │    XPath: //input[@id='username']              │   │
│ │    Value: test_user@example.com                │   │
│ │                                                │   │
│ │ ... (more steps)                               │   │
│ └────────────────────────────────────────────────┘   │
│                                                       │
│ [Discard] [Append Steps]                             │
│                                                       │
└──────────────────────────────────────────────────────┘
```

---

## Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│ 1. User clicks "Generate with AI ✨" button                 │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 2. Modal opens with textarea                                │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. User types natural language prompt                       │
│    "Login with valid credentials and navigate to dashboard" │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 4. User clicks "Generate" button                            │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 5. POST /api/ai/generate-steps-from-text                    │
│    {                                                         │
│      "prompt": "Login with valid credentials...",           │
│      "project_id": 1,                                       │
│      "module_id": 2,                                        │
│      "selected_model": "gpt-4"                              │
│    }                                                         │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 6. Backend Route Handler                                    │
│    • Validate user authentication                           │
│    • Validate project/module ownership                      │
│    • Query pages from database                              │
│    • Query page objects from database                       │
│    • Build project_context dict                             │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 7. Call generate_steps_from_natural_language()              │
│    • Create system prompt with action types                 │
│    • Create user prompt with project context                │
│    • Call OpenAI API                                        │
│    • Parse JSON response                                    │
│    • Validate action types                                  │
│    • Calculate confidence score                             │
│    • Collect warnings                                       │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 8. Return response with generated steps                     │
│    {                                                         │
│      "success": true,                                       │
│      "steps": [...],                                        │
│      "confidence_score": 0.87,                              │
│      "warnings": [...]                                      │
│    }                                                         │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 9. Modal shows preview with confidence score & warnings     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 10. User clicks "Append Steps"                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 11. Steps added to testSteps array                          │
│     • Renumber step_no                                      │
│     • Generate unique IDs                                   │
│     • Call onTestStepsChange()                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ 12. TestStepsGrid updates with new steps                    │
│     • Modal closes                                          │
│     • Success toast shown                                   │
│     • Grid displays all steps                               │
└─────────────────────────────────────────────────────────────┘
```

---

## Key Features

### ✅ Complete Test Step Generation
- Generates 2-8 atomic, testable steps
- Includes all required fields:
  - `step_no` - Sequential step number
  - `test_step_description` - Human-readable description
  - `page` - Associated page name
  - `element_name` - UI element identifier
  - `action_type` - One of 30+ supported actions
  - `xpath` - XPath selector
  - `values` - Test data/input values

### ✅ Project Context Integration
- Queries project's existing pages
- Queries project's existing page objects
- Uses project context to generate accurate steps
- Falls back to inference if element not found

### ✅ Confidence Scoring
- Returns confidence score (0.0-1.0)
- Displayed as percentage (0-100%)
- Visual progress bar in preview
- Helps users assess quality

### ✅ Warning System
- Alerts when elements are inferred
- Alerts when assumptions are made
- Helps users review generated steps
- Prevents blind acceptance

### ✅ Error Handling
- Validates user authentication
- Validates project/module ownership
- Handles OpenAI timeouts
- Handles JSON parsing errors
- User-friendly error messages

### ✅ Model Selection
- Optional model selector dropdown
- Defaults to configured model
- Allows GPT-4, GPT-3.5-turbo, etc.
- Passed to backend for flexibility

### ✅ Input Validation
- Max 2000 characters
- Character counter in modal
- Prevents empty submissions
- Validates project/module

---

## Configuration

### Environment Variables (Already Configured)
- `OPENAI_API_KEY` - OpenAI API key
- `OPENAI_MODEL` - Default model (e.g., gpt-4)

### Constants
- **Max prompt length:** 2000 characters
- **Max steps per generation:** 8
- **Confidence threshold:** 0.5 (warn if below)
- **API timeout:** 30 seconds
- **Modal max height:** 96 (overflow-y-auto)

### Supported Action Types (30+)
```
OPEN_BROWSER, CLICK, DOUBLE_CLICK, RIGHT_CLICK, MOUSE_OVER,
CLICK_AND_SELECT, CLICK_AND_TYPE, CLEAR_AND_TYPE, RADIO_BUTTON,
DRAG_AND_DROP, SELECT_COUNT, INCREMENT, DECREMENT, HANDLE_CHECKBOX,
SWITCH_TO_NEW_WINDOW, SWITCH_TO_WINDOW_BY_INDEX, SWITCH_TO_WINDOW_BY_URL,
SWITCH_TO_IFRAME, CLOSE_EXTRA_WINDOWS, NAVIGATE_TO_URL, REFRESH_PAGE,
GO_BACK, GO_FORWARD, TYPE, SELECT, WAIT, SMART_WAIT, PRESS_KEY, ASSERTION
```

---

## Implementation Checklist

### Backend (Python)
- [ ] Add `generate_steps_from_natural_language()` to `ai_authoring_service.py`
  - [ ] Create system prompt with action types
  - [ ] Create user prompt with project context
  - [ ] Call `create_chat_completion()`
  - [ ] Parse JSON response
  - [ ] Validate action types
  - [ ] Calculate confidence score
  - [ ] Collect warnings
  - [ ] Return structured response

- [ ] Add `POST /api/ai/generate-steps-from-text` endpoint to `routes.py`
  - [ ] Authenticate user
  - [ ] Validate project/module ownership
  - [ ] Query pages from database
  - [ ] Query page objects from database
  - [ ] Build project_context dict
  - [ ] Call service function
  - [ ] Return response

### Frontend (React/TypeScript)
- [ ] Create `AIGenerationModal` component
  - [ ] Input state with textarea
  - [ ] Loading state with spinner
  - [ ] Error state with message
  - [ ] Preview state with steps
  - [ ] Confidence score display
  - [ ] Warnings display
  - [ ] Character counter
  - [ ] Model selector

- [ ] Add "Generate with AI" button to `TestStepsGrid`
  - [ ] Button styling and icon
  - [ ] Click handler to open modal
  - [ ] Modal state management

- [ ] Integrate modal with TestStepsGrid
  - [ ] Pass props to modal
  - [ ] Handle append steps callback
  - [ ] Renumber steps
  - [ ] Update testSteps array
  - [ ] Show success toast

### Testing
- [ ] Unit tests for `generate_steps_from_natural_language()`
- [ ] Integration tests for API endpoint
- [ ] E2E tests for modal workflow
- [ ] Test with various prompts
- [ ] Test error scenarios

### Documentation
- [ ] Update API documentation
- [ ] Add usage examples
- [ ] Document configuration
- [ ] Add troubleshooting guide

---

## Success Criteria

✅ Users can generate test steps from natural language  
✅ Generated steps include all required fields  
✅ Steps are properly formatted and appendable  
✅ Confidence scores assess quality  
✅ Warnings alert to potential issues  
✅ Error handling is graceful  
✅ Performance is acceptable (< 10 seconds)  
✅ Modal UX is intuitive  
✅ Steps integrate seamlessly with test case  

---

## Files to Create/Modify

### Create
- None (all functionality added to existing files)

### Modify
1. **`new_backend/ai/ai_authoring_service.py`**
   - Add `generate_steps_from_natural_language()` function

2. **`new_backend/ai/routes.py`**
   - Add `POST /api/ai/generate-steps-from-text` endpoint

3. **`src/components/TestStepsGrid.tsx`**
   - Add `AIGenerationModal` component
   - Add "Generate with AI" button
   - Add modal state management
   - Add append steps handler

---

## Next Steps

1. **Review Design** - Approve the design document
2. **Implement Backend Service** - Add `generate_steps_from_natural_language()`
3. **Implement Backend API** - Add endpoint to `routes.py`
4. **Implement Frontend Modal** - Create `AIGenerationModal` component
5. **Integrate Components** - Connect modal to TestStepsGrid
6. **Add Error Handling** - Comprehensive error handling
7. **Test** - Unit, integration, and E2E tests
8. **Deploy** - Release to production

---

## References

- **Design Document:** `P1B_AI_NATURAL_LANGUAGE_AUTHORING_DESIGN.md`
- **UI Flow Diagram:** `P1B_UI_FLOW_DIAGRAM.md`
- **Backend Service:** `new_backend/ai/ai_authoring_service.py`
- **Backend Routes:** `new_backend/ai/routes.py`
- **Frontend Component:** `src/components/TestStepsGrid.tsx`
