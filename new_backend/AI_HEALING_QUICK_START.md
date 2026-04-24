# AI Runtime Self-Healing - Quick Start Guide

## 5-Minute Setup

### Step 1: Run Database Migration

```bash
# SQL Server
sqlcmd -S your_server -d your_database -i new_backend/database_migrations/008_create_healing_log_table.sql

# Or execute directly in SQL Server Management Studio
-- Copy and paste the contents of 008_create_healing_log_table.sql
```

### Step 2: Enable AI Healing in Your Tests

#### For Selenium Tests

```python
from execution.executors import SeleniumTestExecutor

# Create executor with AI healing enabled
executor = SeleniumTestExecutor(
    enable_ai_healing=True,  # Enable AI healing
    enable_isolation=True,
    server_execution=False
)

# Execute your test
result = executor.execute_test_case(
    testcase_name="Login Test",
    test_steps=test_steps,
    test_metadata={
        "testcase_id": 123,
        "step_no": 5
    }
)
```

#### For Playwright Tests

```python
from execution.executors import PlaywrightTestExecutor

# Create executor with AI healing enabled
executor = PlaywrightTestExecutor(
    enable_ai_healing=True,  # Enable AI healing
    enable_isolation=True,
    server_execution=False
)

# Execute your test
result = executor.execute_test_case(
    testcase_name="Login Test",
    test_steps=test_steps,
    test_metadata={
        "testcase_id": 123,
        "step_no": 5
    }
)
```

### Step 3: Monitor Healing Results

```python
from common.db import get_db_connection

conn = get_db_connection()
cursor = conn.cursor()

# Check healing success rate
cursor.execute("""
    SELECT 
        COUNT(*) as total,
        SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as successful,
        CAST(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) AS DECIMAL(5,2)) as success_rate
    FROM HealingLog
""")

total, successful, rate = cursor.fetchone()
print(f"Healing Success Rate: {successful}/{total} ({rate}%)")

conn.close()
```

## How It Works

When a test step fails to find an element:

1. **Primary XPath** - Tries the original XPath
2. **Fallback Selectors** - Tries alternative selectors
3. **AI Healing** ← NEW! - Uses AI to analyze the DOM and find a healed XPath
4. **Continue or Fail** - If healed XPath works, test continues; otherwise fails

## Key Features

✅ **Automatic** - No manual intervention needed  
✅ **Audited** - All healing attempts logged to database  
✅ **Fast** - Only triggered when other methods fail  
✅ **Safe** - Gracefully degrades if AI unavailable  
✅ **Analyzed** - SQL queries available for performance analysis  

## Configuration

### Enable/Disable AI Healing

```python
# Enable for specific executor
executor = SeleniumTestExecutor(enable_ai_healing=True)

# Disable (default)
executor = SeleniumTestExecutor(enable_ai_healing=False)
```

### Requires OpenAI API Key

Ensure your environment has:
```bash
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4  # or your preferred model
```

## Troubleshooting

### "AI healing not working"

Check:
1. OpenAI API key is set
2. Database migration was run
3. `enable_ai_healing=True` is set on executor
4. Check application logs for API errors

### "Healing is slow"

- AI healing adds 2-5 seconds per attempt
- Only triggered after fallback selectors fail
- This is expected behavior

### "Healed XPath still fails"

- Element may have changed significantly
- Consider using more stable selectors (data-testid, aria-label)
- Review HealingLog table for what was attempted

## Viewing Healing Logs

### All Healing Attempts

```sql
SELECT * FROM HealingLog ORDER BY healed_at DESC;
```

### Successful Healings Only

```sql
SELECT broken_xpath, healed_xpath, execution_time_ms
FROM HealingLog
WHERE success = 1
ORDER BY healed_at DESC;
```

### Failed Healings

```sql
SELECT broken_xpath, error_message, healed_at
FROM HealingLog
WHERE success = 0
ORDER BY healed_at DESC;
```

### Performance Analysis

```sql
SELECT 
    AVG(execution_time_ms) as avg_time_ms,
    MAX(execution_time_ms) as max_time_ms,
    MIN(execution_time_ms) as min_time_ms
FROM HealingLog
WHERE success = 1;
```

## Next Steps

1. ✅ Run database migration
2. ✅ Enable AI healing in your executors
3. ✅ Run your tests
4. ✅ Monitor HealingLog table
5. ✅ Analyze results and optimize

## Full Documentation

For detailed information, see [`AI_RUNTIME_SELF_HEALING.md`](./AI_RUNTIME_SELF_HEALING.md)

## Support

- Check logs: `HealingLog` table
- Review errors: `error_message` column
- Analyze performance: `execution_time_ms` column
- Contact development team with test case ID and step number
