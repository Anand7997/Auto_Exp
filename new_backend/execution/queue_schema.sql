-- SQL Server durable execution queue schema for QFast Phase 3.

IF OBJECT_ID('dbo.execution_jobs', 'U') IS NULL
CREATE TABLE dbo.execution_jobs (
    job_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_execution_jobs PRIMARY KEY DEFAULT NEWID(),
    testcase_id NVARCHAR(255) NOT NULL,
    suite_name NVARCHAR(255) NULL,
    executor_type NVARCHAR(50) NOT NULL,
    environment_profile NVARCHAR(100) NOT NULL CONSTRAINT DF_execution_jobs_environment DEFAULT 'default',
    parameters_json NVARCHAR(MAX) NULL,
    status NVARCHAR(32) NOT NULL CONSTRAINT DF_execution_jobs_status DEFAULT 'queued',
    priority INT NOT NULL CONSTRAINT DF_execution_jobs_priority DEFAULT 5,
    created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_jobs_created DEFAULT SYSUTCDATETIME(),
    scheduled_at DATETIME2(3) NULL,
    started_at DATETIME2(3) NULL,
    completed_at DATETIME2(3) NULL,
    leased_until DATETIME2(3) NULL,
    retry_count INT NOT NULL CONSTRAINT DF_execution_jobs_retry_count DEFAULT 0,
    max_retries INT NOT NULL CONSTRAINT DF_execution_jobs_max_retries DEFAULT 3,
    assigned_agent_id UNIQUEIDENTIFIER NULL,
    submitted_by NVARCHAR(255) NULL,
    last_error NVARCHAR(MAX) NULL,
    updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_jobs_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_execution_jobs_executor CHECK (executor_type IN ('selenium', 'playwright', 'cypress', 'extreme')),
    CONSTRAINT CK_execution_jobs_status CHECK (status IN ('queued', 'retry_pending', 'dispatched', 'running', 'completed', 'failed', 'cancelled'))
);

IF OBJECT_ID('dbo.execution_agents', 'U') IS NULL
CREATE TABLE dbo.execution_agents (
    agent_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_execution_agents PRIMARY KEY DEFAULT NEWID(),
    hostname NVARCHAR(255) NOT NULL,
    ip_address NVARCHAR(64) NULL,
    capabilities_json NVARCHAR(MAX) NULL,
    last_heartbeat DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_heartbeat DEFAULT SYSUTCDATETIME(),
    status NVARCHAR(32) NOT NULL CONSTRAINT DF_execution_agents_status DEFAULT 'idle',
    current_job_id UNIQUEIDENTIFIER NULL,
    created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_created DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_agents_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_execution_agents_status CHECK (status IN ('idle', 'busy', 'offline'))
);

IF OBJECT_ID('dbo.execution_lab_runs', 'U') IS NULL
CREATE TABLE dbo.execution_lab_runs (
    run_id NVARCHAR(100) NOT NULL CONSTRAINT PK_execution_lab_runs PRIMARY KEY,
    status NVARCHAR(50) NOT NULL,
    submitted_by NVARCHAR(255) NULL,
    agent_pool NVARCHAR(100) NULL,
    environment_profile NVARCHAR(100) NULL,
    priority NVARCHAR(50) NULL,
    submitted_at DATETIME2(3) NULL,
    queued_at DATETIME2(3) NULL,
    started_at DATETIME2(3) NULL,
    completed_at DATETIME2(3) NULL,
    scheduled_at DATETIME2(3) NULL,
    next_retry_at DATETIME2(3) NULL,
    attempts INT NOT NULL CONSTRAINT DF_execution_lab_runs_attempts DEFAULT 0,
    max_attempts INT NOT NULL CONSTRAINT DF_execution_lab_runs_max_attempts DEFAULT 1,
    external_execution_id NVARCHAR(255) NULL,
    snapshot_json NVARCHAR(MAX) NOT NULL,
    created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_lab_runs_created DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_lab_runs_updated DEFAULT SYSUTCDATETIME()
);

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_execution_jobs_claim'
      AND object_id = OBJECT_ID('dbo.execution_jobs')
)
CREATE INDEX IX_execution_jobs_claim
ON dbo.execution_jobs(status, scheduled_at, leased_until, priority, created_at);

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_execution_agents_heartbeat'
      AND object_id = OBJECT_ID('dbo.execution_agents')
)
CREATE INDEX IX_execution_agents_heartbeat
ON dbo.execution_agents(status, last_heartbeat);

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_execution_lab_runs_status'
      AND object_id = OBJECT_ID('dbo.execution_lab_runs')
)
CREATE INDEX IX_execution_lab_runs_status
ON dbo.execution_lab_runs(status, updated_at);
