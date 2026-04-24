-- Migration: Create HealingLog table for AI Runtime Self-Healing audit trail
-- Purpose: Track all XPath healing attempts and their outcomes during test execution

IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES 
    WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'HealingLog'
)
BEGIN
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
    
    -- Create index for faster queries
    CREATE INDEX IX_HealingLog_testcase_id ON [dbo].[HealingLog](testcase_id);
    CREATE INDEX IX_HealingLog_healed_at ON [dbo].[HealingLog](healed_at);
    
    PRINT 'HealingLog table created successfully';
END
ELSE
BEGIN
    PRINT 'HealingLog table already exists';
END
