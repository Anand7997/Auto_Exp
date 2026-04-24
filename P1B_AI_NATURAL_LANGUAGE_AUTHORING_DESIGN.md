# P1-B: AI Natural Language Test Authoring - Design Document

## Overview
This feature enables users to generate complete test steps from plain English descriptions. Users type natural language instructions, and the AI generates structured test steps with all required fields (page, element, action, xpath, values).

## Architecture

### 1. Backend Service Layer
**File:** `new_backend/ai/ai_authoring_service.py`

#### New Function: `generate_steps_from_natural_language()`
```python
def generate_steps_from_natural_language(
    prompt: str,
    project_context: dict,
    selected_model: str | None = None
) -> dict[str, Any]:
    """
    Generate test steps from natural language instruction.
    
    Args:
        prompt: User's plain English instruction (e.g., "Login with valid credentials")
        project_context: {
            "project_id": int,
            "project_name": str,
            "module_id": int,
            "module_name": str,
            "pages": [{"page_name": str, "browser_url": str}],
            "page_objects": [
                {
                    "page_name": str,
                    "object_name": str,
                    "xpath": str,
                    "display_name": str
                }
            ]
        }
        selected_model: Optional model override
    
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
            "model_used": str,
            "confidence_score": float (0.0-1.0),
            "warnings": [str]
        }
    """
```

**System Prompt:**
```
You are a test automation engineer with expertise in Selenium/Playwright automation.
Given a user instruction and a list of known page objects and elements from the project,
generate test steps as a JSON array.

Each step must have:
- step_no: Sequential step number
- test_step_description: Clear, human-readable description
- page: Associated page name (from project context)
- element_name: UI element identifier (from project's page objects)
- action_type: One of [OPEN_BROWSER, CLICK, DOUBLE_CLICK, RIGHT_CLICK, MOUSE_OVER, 
  CLICK_AND_SELECT, CLICK_AND_TYPE, CLEAR_AND_TYPE, RADIO_BUTTON, DRAG_AND_DROP, 
  SELECT_COUNT, INCREMENT, DECREMENT, HANDLE_CHECKBOX, SWITCH_TO_NEW_WINDOW, 
  SWITCH_TO_WINDOW_BY_INDEX, SWITCH_TO_WINDOW_BY_URL, SWITCH_TO_IFRAME, 
  CLOSE_EXTRA_WINDOWS, NAVIGATE_TO_URL, REFRESH_PAGE, GO_BACK, GO_FORWARD, 
  TYPE, SELECT, WAIT, SMART_WAIT, PRESS_KEY, ASSERTION]
- xpath: XPath selector (from project's page objects or inferred)
- values: Input value if applicable (e.g., text to type, option to select)

Rules:
1. Return valid JSON only
2. Use ONLY page names and element names from the provided project context
3. If an element is not in the project context, infer a reasonable xpath and element_name
4. Each step should be atomic and testable
5. Include 2-8 steps depending on instruction complexity
6. For assertions, use ASSERTION action type with appropriate verification
7. Include confidence_score (0.0-1.0) for the entire step sequence
8. Include warnings array for any assumptions or missing context
```

**Implementation Details:**
- Query project's page objects from database
- Build context dict with available pages and elements
- Call `create_chat_completion()` with system + user prompt
- Parse JSON response
- Validate action types against `ACTION_TYPES` constant
- Return structured steps matching `TestStep` schema

---

### 2. Backend API Route
**File:** `new_backend/ai/routes.py`

#### New Endpoint: `POST /api/ai/generate-steps-from-text`

**Request Body:**
```json
{
  "prompt": "Login with valid credentials and navigate to dashboard",
  "project_id": 1,
  "module_id": 2,
  "selected_model": "gpt-4" (optional)
}
```

**Response (Success - 200):**
```json
{
  "success": true,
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
    {
      "step_no": 2,
      "test_step_description": "Enter password",
      "page": "Login Page",
      "element_name": "password_field",
      "action_type": "CLICK_AND_TYPE",
      "xpath": "//input[@id='password']",
      "values": "password123"
    },
    {
      "step_no": 3,
      "test_step_description": "Click login button",
      "page": "Login Page",
      "element_name": "login_button",
      "action_type": "CLICK",
      "xpath": "//button[@id='login-btn']",
      "values": ""
    }
  ],
  "model_used": "gpt-4",
  "confidence_score": 0.87,
  "warnings": []
}
```

**Response (Error - 400/500):**
```json
{
  "error": "Invalid project or module",
  "details": "..."
}
```

**Implementation:**
1. Authenticate user
2. Validate project_id and module_id ownership
3. Query database for project's pages and page objects
4. Build project_context dict
5. Call `generate_steps_from_natural_language()`
6. Return structured response

---

### 3. Frontend Component
**File:** `src/components/TestStepsGrid.tsx`

#### New UI Elements:

**A. "Generate with AI" Button**
- Location: Above the test steps grid (next to "Add Step" button)
- Icon: Sparkles or Wand icon
- Styling: Primary button with AI theme

**B. AI Generation Modal**
- Title: "Generate Test Steps from Natural Language"
- Content:
  - Textarea for user prompt (placeholder: "e.g., Login with valid credentials and navigate to dashboard")
  - Character counter (max 2000 chars)
  - Model selector dropdown (optional, if multiple models available)
  - Loading state with spinner during generation
  - Error message display
- Actions:
  - "Generate" button (disabled while loading)
  - "Cancel" button
  - "Clear" button (clears textarea)

**C. Generated Steps Preview**
- Display generated steps in a read-only format before appending
- Show confidence score as a badge
- Show warnings (if any) as info alerts
- "Append Steps" button to add to current list
- "Discard" button to cancel

#### Implementation Flow:

```typescript
// 1. User clicks "Generate with AI" button
// 2. Modal opens with textarea
// 3. User enters natural language prompt
// 4. User clicks "Generate"
// 5. POST to /api/ai/generate-steps-from-text
// 6. Show loading spinner
// 7. Receive generated steps
// 8. Display preview with confidence score
// 9. User clicks "Append Steps"
// 10. Steps are added to testSteps array
// 11. onTestStepsChange() is called
// 12. Modal closes
```

#### Code Structure:

```typescript
interface AIGenerationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onAppendSteps: (steps: TestStep[]) => void;
  selectedProject?: any;
  selectedModule?: any;
}

const AIGenerationModal: React.FC<AIGenerationModalProps> = ({
  isOpen,
  onClose,
  onAppendSteps,
  selectedProject,
  selectedModule,
}) => {
  const [prompt, setPrompt] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [generatedSteps, setGeneratedSteps] = useState<TestStep[]>([]);
  const [confidenceScore, setConfidenceScore] = useState(0);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [error, setError] = useState('');
  const { toast } = useToast();

  const handleGenerate = async () => {
    // Validation
    // API call
    // Handle response
    // Display preview
  };

  const handleAppend = () => {
    // Append steps to parent
    // Close modal
    // Show success toast
  };

  return (
    <Dialog open={isOpen} onOpenChange={onClose}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Generate Test Steps from Natural Language</DialogTitle>
        </DialogHeader>
        {/* Modal content */}
      </DialogContent>
    </Dialog>
  );
};
```

---

## Data Flow Diagram

```
User Input (Natural Language)
    ↓
[TestStepsGrid Component]
    ↓
POST /api/ai/generate-steps-from-text
    ↓
[Backend Route Handler]
    ├─ Validate project/module
    ├─ Query page objects from DB
    ├─ Build project_context
    ↓
[generate_steps_from_natural_language()]
    ├─ Create system prompt
    ├─ Create user prompt with context
    ├─ Call OpenAI API
    ├─ Parse JSON response
    ├─ Validate action types
    ↓
Response with generated steps
    ↓
[Modal Preview]
    ├─ Display steps
    ├─ Show confidence score
    ├─ Show warnings
    ↓
User clicks "Append Steps"
    ↓
[TestStepsGrid]
    ├─ Add steps to testSteps array
    ├─ Call onTestStepsChange()
    ├─ Update UI
```

---

## Database Queries

### Query 1: Get Project Pages
```sql
SELECT id, page_name, browser_url
FROM Pages
WHERE project_id = ?
ORDER BY page_name
```

### Query 2: Get Page Objects
```sql
SELECT page_name, object_name, xpath, display_name
FROM PageObjects
WHERE project_id = ?
ORDER BY page_name, object_name
```

---

## Error Handling

### Validation Errors
- Empty prompt → "Please enter a description"
- Invalid project/module → "Invalid project or module"
- Missing page objects → "No page objects found in project"

### API Errors
- OpenAI timeout → "AI generation timed out. Please try again."
- Invalid JSON response → "Failed to parse AI response"
- Rate limit → "Too many requests. Please wait a moment."

### User Warnings
- Element not found in project → "Some elements were inferred (not in project context)"
- Ambiguous instruction → "Generated steps may need manual review"
- Missing values → "Some steps may need test data values"

---

## Testing Strategy

### Unit Tests
- `test_generate_steps_from_natural_language()` with various prompts
- Validate JSON parsing
- Validate action type normalization
- Test with missing project context

### Integration Tests
- Test endpoint with valid project/module
- Test endpoint with invalid project/module
- Test with different model selections
- Test error handling

### E2E Tests
- User opens modal
- User enters prompt
- User clicks Generate
- Steps are appended to grid
- Steps are saved with test case

---

## Configuration

### Environment Variables
- `OPENAI_API_KEY` - Already configured
- `OPENAI_MODEL` - Use existing BRD model or allow override

### Constants
- Max prompt length: 2000 characters
- Max steps per generation: 8
- Confidence score threshold: 0.5 (warn if below)
- Timeout: 30 seconds

---

## Future Enhancements

1. **Step Refinement**: Allow users to edit generated steps before appending
2. **Batch Generation**: Generate multiple test cases from a single prompt
3. **Context Learning**: Learn from user edits to improve future generations
4. **Template-based Generation**: Use test case templates to guide generation
5. **Multi-language Support**: Support prompts in multiple languages
6. **Screenshot Context**: Enhance generation with screenshot analysis (like vision_service)

---

## Success Criteria

✅ Users can generate test steps from natural language  
✅ Generated steps include all required fields (page, element, action, xpath, values)  
✅ Steps are properly formatted and can be appended to test cases  
✅ Confidence scores help users assess quality  
✅ Warnings alert users to potential issues  
✅ Error handling is graceful and informative  
✅ Performance is acceptable (< 10 seconds for typical prompts)  

---

## Implementation Checklist

- [ ] Add `generate_steps_from_natural_language()` to `ai_authoring_service.py`
- [ ] Add `POST /api/ai/generate-steps-from-text` endpoint to `routes.py`
- [ ] Create `AIGenerationModal` component
- [ ] Add "Generate with AI" button to `TestStepsGrid`
- [ ] Integrate modal with TestStepsGrid
- [ ] Add error handling and validation
- [ ] Test with various prompts
- [ ] Add unit tests
- [ ] Add integration tests
- [ ] Update documentation
- [ ] Deploy and monitor

