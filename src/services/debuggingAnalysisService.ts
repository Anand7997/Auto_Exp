/**
 * Frontend service layer for the unified execution debugging interface.
 */

import { buildApiUrl } from '@/config/api';

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const token = localStorage.getItem('token');
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((options?.headers as Record<string, string>) ?? {}),
  };

  const response = await fetch(buildApiUrl(path), { ...options, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ error: response.statusText }));
    throw new Error(body.error || `API error ${response.status}`);
  }

  return response.json();
}

export interface RawLogEntry {
  id: string;
  result_id: string;
  execution_id?: string;
  line_no: number;
  message: string;
  raw_message?: string;
  severity: 'info' | 'warn' | 'error' | 'debug' | string;
  stream: string;
  source: string;
  timestamp: string;
  step_no?: number | null;
  group_id?: string | null;
  group_title?: string | null;
  stack_trace?: string;
  file_path?: string | null;
  line_number?: number | null;
}

export interface RawLogSummary {
  total_lines: number;
  error_count: number;
  warning_count: number;
}

export interface ExecutionStepResult {
  tc_id?: string;
  step_no: number;
  step_number?: number;
  description?: string;
  test_step_description?: string;
  status: string;
  action_type?: string;
  action?: string;
  element_name?: string;
  page?: string;
  page_name?: string;
  xpath?: string;
  locator?: string;
  error_message?: string;
  error?: string;
  before_screenshot?: string;
  after_screenshot?: string;
  duration_ms?: number;
  execution_time?: string;
  values?: string;
  expected_result?: string;
  actual_result?: string;
  screenshot_status?: string;
}

export interface ExecutionRecord {
  id: number | string;
  testcase_name: string;
  testcase_public_id?: string;
  testcase_db_id?: number | null;
  testcase_resolved_name?: string;
  execution_id?: string;
  result_id?: string;
  status: string;
  executor_type?: string;
  start_time?: string;
  end_time?: string;
  execution_time?: string;
  duration_seconds?: number;
  total_steps?: number;
  passed_steps?: number;
  failed_steps?: number;
  error_message?: string;
  step_results: ExecutionStepResult[];
  browser?: string;
  environment?: string;
  raw_logs: RawLogEntry[];
  raw_log_summary?: RawLogSummary;
}

export interface RawDataResponse {
  success: boolean;
  executions: ExecutionRecord[];
  total: number;
}

export interface StepDetailResponse {
  success: boolean;
  step: ExecutionStepResult;
  execution: {
    id: number | string;
    execution_id?: string;
    result_id?: string;
    status?: string;
    executor_type?: string;
    testcase_name?: string;
    testcase_db_id?: number | null;
    testcase_public_id?: string;
  };
}

export interface Flaw {
  flaw_id: string;
  result_id: string;
  result_row_id?: string;
  execution_id?: string;
  testcase_name?: string;
  testcase_db_id?: number | null;
  testcase_public_id?: string;
  executor_type?: string;
  test_step_description?: string;
  step_description?: string;
  tc_id?: string;
  step_no: number;
  status: string;
  category: string;
  category_label: string;
  severity: string;
  display_severity?: 'critical' | 'warning' | 'info' | string;
  error_message: string;
  xpath: string;
  element_name: string;
  page_name: string;
  action_type: string;
  screenshot_before: string;
  screenshot_after: string;
  timestamp?: string;
  log_line_ids?: string[];
  file_path?: string | null;
  line_number?: number | null;
  stack_trace?: string;
  stack_trace_snippet?: string;
}

export interface FlawsResponse {
  success: boolean;
  flaws: Flaw[];
  diagnostics: Flaw[];
  total_flaws: number;
  category_summary: Record<string, number>;
}

export interface AffectedTarget {
  path: string;
  kind: string;
  reason: string;
}

export interface SolutionImplementationData {
  step_no?: number;
  new_xpath?: string;
  new_action_type?: string;
  new_value?: string;
  new_expected_result?: string;
  page_name?: string;
  element_name?: string;
  testcase_public_id?: string;
  testcase_name?: string;
  result_id?: string;
  action_type?: string;
}

export interface SolutionReview {
  reviewer_provider: string;
  reviewer_label?: string;
  reviewer_model?: string;
  recommended_provider?: string;
  recommendation_strength?: string;
  rationale?: string;
  agreements?: string[];
  concerns?: string[];
}

export interface SolutionComparison {
  rationale?: string;
  agreement_points?: string[];
  difference_points?: string[];
  reviews?: SolutionReview[];
  unavailable_providers?: string[];
  error_context?: Record<string, unknown>;
}

export interface Solution {
  solution_id: string;
  type: string;
  title: string;
  description: string;
  code_snippet?: string;
  original_xpath?: string;
  healed_xpath?: string;
  corrected_xpath?: string;
  confidence: number;
  confidence_label?: string;
  reasoning?: string;
  root_cause?: string;
  suggested_fix?: string;
  category?: string;
  recommendations?: string[];
  affected_files?: AffectedTarget[];
  side_effects?: string[];
  provider?: string;
  model_used?: string;
  recommended_provider?: string;
  recommendation_strength?: string;
  comparison?: SolutionComparison;
  preview_supported?: boolean;
  can_implement?: boolean;
  /** True only when the backend produced a concrete auto-applicable payload
   *  (new_xpath / new_action_type / new_value / new_expected_result).
   *  False means the solution is analysis-only and must be applied manually. */
  has_concrete_fix?: boolean;
  implementation_data?: SolutionImplementationData;
}

export interface SolutionsResponse {
  success: boolean;
  flaw_id: string | null;
  solutions: Solution[];
  total_solutions: number;
}

export interface PreviewPatch {
  operation_id: string;
  kind: string;
  path: string;
  summary: string;
  diff: string;
}

export interface PreviewFixResponse {
  success: boolean;
  preview_id?: string;
  solution_id?: string;
  testcase_db_id?: number | null;
  testcase_public_id?: string;
  testcase_name?: string;
  can_apply?: boolean;
  operation_count?: number;
  changes_summary?: string[];
  affected_files?: AffectedTarget[];
  patches?: PreviewPatch[];
  error?: string;
}

export interface ImplementRequest {
  testcase_id: string;
  solution_id: string;
  implementation_data?: SolutionImplementationData;
  preview_id?: string;
  confirm?: boolean;
}

export interface ImplementResponse {
  success: boolean;
  preview_required?: boolean;
  preview?: PreviewFixResponse;
  changes_applied?: string[];
  files_modified?: string[];
  solution_id?: string;
  preview_id?: string;
  backup_id?: string;
  applied_by?: string;
  applied_at?: string;
  testcase_db_id?: number | null;
  testcase_public_id?: string;
  error?: string;
}

export interface RevertResponse {
  success: boolean;
  backup_id?: string;
  restored_targets?: string[];
  reverted_at?: string;
  error?: string;
}

export interface RerunStepRequest {
  testcase_id: string;
  step_no: number;
  executor_type?: string;
  testcase_name?: string;
  testcase_public_id?: string;
  result_id?: string;
}

export interface RerunStepResponse {
  success: boolean;
  step_no: number;
  step_result?: ExecutionStepResult;
  rerun_result?: {
    status?: string;
    step_results?: ExecutionStepResult[];
    result_id?: string;
    testrun_id?: string;
    [key: string]: unknown;
  };
  raw_logs?: RawLogEntry[];
  diagnostics?: Flaw[];
  error?: string;
}

export interface FlawSolution {
  flaw: Flaw;
  solutions: Solution[];
}

export interface FullAnalysisResponse {
  success: boolean;
  left_panel: {
    executions: ExecutionRecord[];
    total: number;
  };
  right_panel: {
    flaws: Flaw[];
    diagnostics: Flaw[];
    total_flaws: number;
    category_summary: Record<string, number>;
  };
  bottom_terminal: {
    flaw_solutions: FlawSolution[];
    total_solutions: number;
  };
}

export async function fetchRawData(params: {
  result_id?: string;
  execution_id?: string;
  testcase_name?: string;
  limit?: number;
}): Promise<RawDataResponse> {
  const query = new URLSearchParams();
  if (params.result_id) query.set('result_id', params.result_id);
  if (params.execution_id) query.set('execution_id', params.execution_id);
  if (params.testcase_name) query.set('testcase_name', params.testcase_name);
  if (params.limit) query.set('limit', String(params.limit));

  return apiFetch(`/api/debug-analysis/raw-data${query.toString() ? `?${query.toString()}` : ''}`);
}

export async function fetchStepDetail(resultId: string, stepNo: number): Promise<StepDetailResponse> {
  return apiFetch(`/api/debug-analysis/step-detail?result_id=${encodeURIComponent(resultId)}&step_no=${stepNo}`);
}

export async function fetchFlaws(params: {
  result_id?: string;
  execution_id?: string;
  testcase_name?: string;
}): Promise<FlawsResponse> {
  const query = new URLSearchParams();
  if (params.result_id) query.set('result_id', params.result_id);
  if (params.execution_id) query.set('execution_id', params.execution_id);
  if (params.testcase_name) query.set('testcase_name', params.testcase_name);

  return apiFetch(`/api/debug-analysis/flaws${query.toString() ? `?${query.toString()}` : ''}`);
}

export async function fetchSolutions(payload: {
  flaw_id?: string;
  result_id?: string;
  step_no?: number;
  testcase_name?: string;
  testcase_public_id?: string;
  error_message?: string;
  xpath?: string;
  element_name?: string;
  page_name?: string;
  action_type?: string;
  category?: string;
  executor_type?: string;
  selected_model?: string;
}): Promise<SolutionsResponse> {
  return apiFetch('/api/debug-analysis/solutions', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function previewSolutionFix(payload: {
  testcase_id: string;
  solution_id: string;
  implementation_data: SolutionImplementationData;
}): Promise<PreviewFixResponse> {
  return apiFetch('/api/debug-analysis/preview-fix', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function implementSolution(payload: ImplementRequest): Promise<ImplementResponse> {
  return apiFetch('/api/debug-analysis/implement', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function revertSolution(backupId: string): Promise<RevertResponse> {
  return apiFetch('/api/debug-analysis/revert', {
    method: 'POST',
    body: JSON.stringify({ backup_id: backupId }),
  });
}

export async function rerunFailedStep(payload: RerunStepRequest): Promise<RerunStepResponse> {
  return apiFetch('/api/debug-analysis/rerun-step', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function fetchFullAnalysis(params: {
  result_id?: string;
  execution_id?: string;
  testcase_name?: string;
  selected_model?: string;
}): Promise<FullAnalysisResponse> {
  return apiFetch('/api/debug-analysis/full', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}
