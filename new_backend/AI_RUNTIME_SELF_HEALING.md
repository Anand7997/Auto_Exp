# P1-A: AI Runtime Self-Healing Implementation

## Overview

This document describes the implementation of **AI Runtime Self-Healing** for the QA-talyst platform. This feature enables the test execution engine to automatically heal broken XPath selectors during test execution using AI-powered analysis, rather than failing the test.

## Architecture

### Components

1. **AI Healing Service** (`new_backend/ai/service.py`)
   - `ai_heal_locator(broken_xpath, page_dom)` - Core AI healing function
   - Uses OpenAI API to analyze broken XPath and current DOM
   - Returns healed XPath or None if no suitable match found

2. **Web Healer** (`new_backend/healer.py`)
   - Enhanced `WebHealer` class with AI healing integration
   - `_try_ai_healing()` - Attempts AI-based healing after fallback selectors fail
   - `_log_healing_attempt()` - Logs all healing attempts to database for audit trail
   - Supports both Selenium and Playwright frameworks

3. **Database Audit Trail** (`new_backend/database_migrations/008_create_healing_log_table.sql`)
   - `HealingLog` table tracks all healing attempts
   - Records broken XPath, healed XPath, success status, and execution time

4. **Executor Integration**
   - `SeleniumTestExecutor` - Added `enable_ai_healing` parameter
   - `PlaywrightTestExecutor` - Added `enable_ai_healing` parameter

## How It Works

### Execution Flow

```
Test Step Execution
    ↓
Try Primary XPath
    ↓ (fails)
Try Fallback Selectors
    ↓ (all fail)
[NEW] Try AI Healing
    ↓
Get Page Source/DOM
    ↓
Call ai_heal_locator(broken_xpath, page_dom)
    ↓
AI analyzes DOM and returns healed XPath
    ↓
Try Healed XPath
    ↓
Log Result to HealingLog Table
    ↓
Continue Execution (success) or Fail (if healed XPath also fails)
```

### AI Healing Process

1. **Input Analysis**
   - Receives broken XPath that failed to locate element
   - Receives current page DOM (truncated to 8000 chars to avoid token limits)

2. **AI Processing**
   - Uses OpenAI API with specialized prompt
   - Analyzes DOM structure for similar elements
   - Considers:
     - Changed element IDs or class names
     - Changed element hierarchy
     - Alternative attributes (data-*, aria-*, etc.)
     - Text content changes

3. **Output**
   - Returns healed XPath string if match found
   - Returns None if no suitable match found
   - Gracefully handles API failures

4. **Logging**
   - All attempts logged to `HealingLog` table
   - Tracks: broken XPath, healed XPath, success status, execution time
   - Enables audit trail and performance analysis

## Database Schema

```sql
CREATE TABLE [dbo].[HealingLog] (
    id INT IDENTITY(1,1) PRIMARY KEY,
    testcase_id INT,
    step_no INT,
    broken_xpath NVARCHAR(MAX),
    healed_xpath NVARCHAR(MAX),
    healed_at DATETIME DEFAULT GETDATE(),
    success BIT DEFAULT 0,
    error_message NVARCHAR(MAX) NULL,
    ai_model NVARCHAR(100) NULL,
    execution_time_ms INT NULL
);

-- Indexes for performance
CREATE INDEX IX_HealingLog_testcase_id ON [dbo].[HealingLog](testcase_id);
CREATE INDEX IX_HealingLog_healed_at ON [dbo].[HealingLog](healed_at);
```

## API Reference

### ai_heal_locator()

```python
def ai_heal_locator(
    broken_xpath: str,
    page_dom: str,
    selected_model: str | None = None,
) -> str | None:
    """
    Use AI to heal a broken XPath selector by analyzing the DOM structure.
    
    Args:
        broken_xpath: The XPath that failed to locate an element
        page_dom: The current page DOM/HTML snippet for context
        selected_model: Optional specific model to use
    
    Returns:
        A healed XPath string if AI can find a match, None otherwise
    """
```

### WebHealer Initialization

```python
from healer import WebHealer, SeleniumHealer, PlaywrightHealer

# Selenium with AI healing enabled
healer = SeleniumHealer(
    driver=driver,
    enable_ai_healing=True,
    testcase_id=123,
    step_no=5
)

# Playwright with AI healing enabled
healer = PlaywrightHealer(
    page=page,
    enable_ai_healing=True,
    testcase_id=123,
    step_no=5
)
```

### Executor Integration

```python
from execution.executors import SeleniumTestExecutor, PlaywrightTestExecutor

# Selenium executor with AI healing
executor = SeleniumTestExecutor(
    enable_ai_healing=True,
    # ... other parameters
)

# Playwright executor with AI healing
executor = PlaywrightTestExecutor(
    enable_ai_healing=True,
    # ... other parameters
)
```

## Configuration

### Environment Variables

```bash
# OpenAI API Configuration (existing)
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4

# AI Healing can be enabled per executor instance
# No additional environment variables required
```

### Project Configuration

AI healing is controlled at the executor level:

```python
# Enable AI healing for a specific test execution
executor = SeleniumTestExecutor(enable_ai_healing=True)

# Disable AI healing (default)
executor = SeleniumTestExecutor(enable_ai_healing=False)
```

## Usage Examples

### Example 1: Basic Usage with Selenium

```python
from selenium import webdriver
from healer import SeleniumHealer

driver = webdriver.Chrome()
healer = SeleniumHealer(
    driver=driver,
    enable_ai_healing=True,
    testcase_id=42,
    step_no=3
)

try:
    # This will try primary selector, fallbacks, then AI healing
    element = healer.heal_with_fallback_selectors(
        "//button[@id='submit-btn']"
    )
    element.click()
except Exception as e:
    print(f"Element not found even with AI healing: {e}")
```

### Example 2: Playwright with AI Healing

```python
from playwright.sync_api import sync_playwright
from healer import PlaywrightHealer

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    
    healer = PlaywrightHealer(
        page=page,
        enable_ai_healing=True,
        testcase_id=42,
        step_no=3
    )
    
    page.goto("https://example.com")
    
    try:
        locator = healer.heal_with_fallback_selectors(
            "xpath=//button[@id='submit-btn']"
        )
        locator.click()
    except Exception as e:
        print(f"Element not found: {e}")
```

### Example 3: Analyzing Healing Logs

```python
from common.db import get_db_connection

conn = get_db_connection()
cursor = conn.cursor()

# Get all successful healings for a test case
cursor.execute("""
    SELECT broken_xpath, healed_xpath, execution_time_ms
    FROM HealingLog
    WHERE testcase_id = ? AND success = 1
    ORDER BY healed_at DESC
""", (testcase_id,))

for row in cursor.fetchall():
    broken, healed, time_ms = row
    print(f"Healed in {time_ms}ms: {broken} -> {healed}")

conn.close()
```

## Performance Considerations

### Token Usage
- DOM is truncated to 8000 characters to manage token usage
- Typical healing request uses ~500-1000 tokens
- Cost: ~$0.001-0.002 per healing attempt

### Execution Time
- AI healing adds 2-5 seconds per attempt
- Only triggered after all fallback selectors fail
- Logged in `execution_time_ms` field for analysis

### Database Impact
- One row per healing attempt
- Indexes on `testcase_id` and `healed_at` for fast queries
- Minimal storage overhead (~1KB per record)

## Error Handling

### Graceful Degradation
- If OpenAI API is unavailable, healing returns None
- Test fails normally (no different from non-AI healing)
- Error logged to application logs

### Invalid XPath
- If AI returns invalid XPath, it fails during element location
- Failure is logged with error message
- Test continues to fail gracefully

### DOM Analysis Failures
- If DOM is malformed or too complex, AI may return None
- Treated same as "no suitable match found"
- Test fails normally

## Monitoring and Debugging

### Logging

All healing attempts are logged with:
- Broken XPath
- Healed XPath (if found)
- Success/failure status
- Error message (if failed)
- Execution time in milliseconds

### Query Examples

```sql
-- Get healing success rate
SELECT 
    COUNT(*) as total_attempts,
    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as successful,
    CAST(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) AS DECIMAL(5,2)) as success_rate
FROM HealingLog;

-- Get slowest healing attempts
SELECT TOP 10
    testcase_id, step_no, broken_xpath, execution_time_ms
FROM HealingLog
WHERE success = 1
ORDER BY execution_time_ms DESC;

-- Get failed healing attempts
SELECT 
    testcase_id, step_no, broken_xpath, error_message, healed_at
FROM HealingLog
WHERE success = 0
ORDER BY healed_at DESC;
```

## Limitations and Future Enhancements

### Current Limitations
1. Only works with XPath selectors (not CSS selectors)
2. Requires page source to be available
3. AI may struggle with highly dynamic or complex DOMs
4. Depends on OpenAI API availability

### Future Enhancements
1. Support for CSS selectors
2. Local AI model option (reduce API dependency)
3. Machine learning model trained on project-specific patterns
4. Caching of successful healings for similar elements
5. Integration with visual AI for image-based element location
6. Support for other AI providers (Claude, Gemini, etc.)

## Troubleshooting

### AI Healing Not Working

**Problem**: Healing attempts always return None

**Solutions**:
1. Check OpenAI API key is configured
2. Verify API quota/credits
3. Check network connectivity
4. Review application logs for API errors

### Slow Healing Performance

**Problem**: Healing takes too long

**Solutions**:
1. Reduce DOM size (truncation is automatic at 8000 chars)
2. Use simpler XPath expressions
3. Consider disabling AI healing for performance-critical tests
4. Monitor API response times

### Healed XPath Still Fails

**Problem**: AI returns XPath but element still not found

**Solutions**:
1. Element may have changed significantly
2. DOM structure may be too dynamic
3. Consider using more stable selectors (data-testid, aria-label)
4. Review healed XPath in HealingLog for analysis

## Testing

### Unit Tests

```python
from ai.service import ai_heal_locator

def test_ai_heal_locator():
    broken_xpath = "//button[@id='old-id']"
    page_dom = """
    <html>
        <body>
            <button id="new-id" class="submit-btn">Submit</button>
        </body>
    </html>
    """
    
    healed = ai_heal_locator(broken_xpath, page_dom)
    assert healed is not None
    assert "new-id" in healed or "submit-btn" in healed
```

### Integration Tests

```python
from healer import SeleniumHealer
from selenium import webdriver

def test_selenium_ai_healing():
    driver = webdriver.Chrome()
    healer = SeleniumHealer(driver, enable_ai_healing=True)
    
    driver.get("https://example.com")
    
    # This should trigger AI healing if primary selector fails
    element = healer.heal_with_fallback_selectors("//button[@id='missing']")
    assert element is not None
```

## Migration Guide

### Enabling AI Healing in Existing Projects

1. **Run Database Migration**
   ```bash
   # Execute the migration script
   sqlcmd -S server -d database -i new_backend/database_migrations/008_create_healing_log_table.sql
   ```

2. **Update Executor Initialization**
   ```python
   # Before
   executor = SeleniumTestExecutor()
   
   # After
   executor = SeleniumTestExecutor(enable_ai_healing=True)
   ```

3. **Monitor Healing Logs**
   ```sql
   SELECT * FROM HealingLog ORDER BY healed_at DESC;
   ```

## Support and Feedback

For issues, questions, or feature requests related to AI Runtime Self-Healing:
1. Check the troubleshooting section above
2. Review HealingLog table for diagnostic information
3. Contact the development team with:
   - Test case ID
   - Step number
   - Broken XPath
   - Error message from logs

## References

- [OpenAI API Documentation](https://platform.openai.com/docs)
- [XPath Tutorial](https://www.w3schools.com/xml/xpath_intro.asp)
- [Selenium Documentation](https://www.selenium.dev/documentation/)
- [Playwright Documentation](https://playwright.dev/)
