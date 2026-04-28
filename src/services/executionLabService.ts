import { buildApiUrl } from '@/config/api';

export interface ExecutionLabRun {
  run_id: string;
  status: string;
  submitted_by: string;
  agent_pool: string;
  environment_profile: string;
  priority: string;
  submitted_at: string;
  queued_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  scheduled_at?: string | null;
  next_retry_at?: string | null;
  attempts: number;
  max_attempts: number;
  backoff_seconds?: number;
  artifact_retention_days?: number;
  artifact_expires_at?: string | null;
  auto_cleanup_artifacts?: boolean;
  test_cases_count?: number;
  summary?: Record<string, unknown>;
  error?: string | null;
  external_execution_id?: string | null;
  linked_result_ids?: string[];
  linked_testrun_ids?: string[];
  retry_of?: string | null;
  artifacts?: Array<{
    kind: string;
    name: string;
    path?: string;
    url?: string;
    pruned_at?: string;
  }>;
}

export interface AgentPoolOption {
  name: string;
  display_name: string;
  description: string;
  max_agents: number;
  active_runs: number;
  available_agents: number;
  supports_streaming: boolean;
  tags: string[];
}

export interface EnvironmentProfileOption {
  name: string;
  display_name: string;
  description: string;
  base_url?: string | null;
  variables: Record<string, unknown>;
  execution_defaults: Record<string, unknown>;
}

export interface ExecutionLabOverview {
  counts: Record<string, number>;
  agent_pools: AgentPoolOption[];
  environment_profiles: EnvironmentProfileOption[];
  recent_runs: ExecutionLabRun[];
  next_scheduled_run?: ExecutionLabRun | null;
}

export interface QueuedTestcaseRecord {
  id: number;
  queue_item_key: string;
  run_id: string;
  testcase_name: string;
  testcase_id: string;
  suite_name: string;
  project_name: string;
  module_name: string;
  executor_type: string;
  agent_pool: string;
  assigned_agent: string;
  environment_profile: string;
  scheduled_for?: string;
  queued_at?: string;
  started_at?: string;
  completed_at?: string;
  queue_status: string;
  priority: string;
  attempt_number: number;
  max_attempts: number;
  external_execution_id?: string;
  submitted_by: string;
  testrun_id: string;
  result_id: string;
  artifact_retention_days: number;
  last_error: string;
  created_at?: string;
  updated_at?: string;
}

export interface QueuedLabResponse {
  items: QueuedTestcaseRecord[];
  summary: {
    total: number;
    counts: Record<string, number>;
  };
}

export interface ImmediateExecutionBatch {
  execution_id: string;
  executor_type: string;
  test_cases_count: number;
  status: string;
  queue_item_keys: string[];
  execution_mode: 'sequential' | 'parallel';
}

export interface ExecuteQueuedImmediatelyResponse {
  success: boolean;
  execution_mode: 'sequential' | 'parallel';
  batches: ImmediateExecutionBatch[];
}

export interface DeleteQueuedTestcaseResponse {
  success: boolean;
  queue_item_key: string;
  deleted_count: number;
  run_id?: string;
  removed_from_run: boolean;
}

export interface SubmitExecutionLabRunRequest {
  test_cases: unknown[];
  selected_suites: unknown[];
  executor_type: 'selenium' | 'playwright' | 'cypress' | 'extreme';
  browser_type?: 'chromium' | 'firefox' | 'webkit';
  enable_isolation: boolean;
  enable_parallel: boolean;
  max_concurrent: number;
  enable_streaming: boolean;
  server_execution: boolean;
  total_iterations: number;
  agent_pool?: string;
  environment_profile?: string;
  scheduled_at?: string | null;
  priority?: string;
  retry_policy?: {
    max_attempts: number;
    backoff_seconds: number;
  };
  artifact_policy?: {
    retention_days: number;
    auto_cleanup: boolean;
  };
}

class ExecutionLabService {
  async getOverview(): Promise<ExecutionLabOverview> {
    const response = await fetch(buildApiUrl('/api/execution/lab/overview'));
    if (!response.ok) {
      throw new Error(`Failed to load execution lab overview (${response.status})`);
    }
    return response.json();
  }

  async submitRun(payload: SubmitExecutionLabRunRequest): Promise<ExecutionLabRun> {
    const response = await fetch(buildApiUrl('/api/execution/lab/runs'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.run) {
      throw new Error(data.error || `Failed to submit execution lab run (${response.status})`);
    }
    return data.run as ExecutionLabRun;
  }

  async getQueuedTestcases(statuses?: string[]): Promise<QueuedLabResponse> {
    const params = new URLSearchParams();
    (statuses || []).forEach((status) => params.append('status', status));
    const suffix = params.toString() ? `?${params.toString()}` : '';
    const response = await fetch(buildApiUrl(`/api/execution/lab/queued-testcases${suffix}`));
    if (!response.ok) {
      throw new Error(`Failed to load queued lab data (${response.status})`);
    }
    return response.json();
  }

  async executeQueuedImmediately(
    queueItemKeys: string[],
    executionMode: 'sequential' | 'parallel'
  ): Promise<ExecuteQueuedImmediatelyResponse> {
    const response = await fetch(buildApiUrl('/api/execution/lab/queued-testcases/execute-immediately'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        queue_item_keys: queueItemKeys,
        execution_mode: executionMode,
      }),
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || `Failed to execute queued testcases (${response.status})`);
    }

    return data as ExecuteQueuedImmediatelyResponse;
  }

  async deleteQueuedTestcase(queueItemKey: string): Promise<DeleteQueuedTestcaseResponse> {
    const response = await fetch(
      buildApiUrl(`/api/execution/lab/queued-testcases/${encodeURIComponent(queueItemKey)}`),
      {
        method: 'DELETE',
      }
    );

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || `Failed to delete queued testcase (${response.status})`);
    }

    return data as DeleteQueuedTestcaseResponse;
  }

  async findRunByReference(referenceId: string): Promise<ExecutionLabRun | null> {
    const normalizedReference = referenceId.trim();
    if (!normalizedReference) {
      return null;
    }

    const response = await fetch(
      buildApiUrl(`/api/reporting/execution-lab/by-reference/${encodeURIComponent(normalizedReference)}`)
    );

    if (response.status === 404) {
      return null;
    }

    if (!response.ok) {
      throw new Error(`Failed to load execution lab context (${response.status})`);
    }

    return response.json();
  }
}

export const executionLabService = new ExecutionLabService();
