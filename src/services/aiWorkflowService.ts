/**
 * AI Workflow Generation – Frontend service layer
 * ─────────────────────────────────────────────────
 * Uses plain fetch() + buildApiUrl() so the global authFetch interceptor
 * automatically injects the Authorization header (same pattern as
 * ProjectDashboard, ModulesDashboard, TestCaseDashboard).
 */

import { buildApiUrl } from '@/config/api';

// ─── Types ────────────────────────────────────────────────────────────

export interface Project {
  id: number;
  name: string;
  project_name?: string;
  description?: string;
  status?: string;
  created_date?: string;
}

export interface Module {
  id: number;
  project_id?: number;
  module_name: string;
  description?: string;
  created_at?: string;
}

export interface TestCase {
  id: number;
  tc_id?: string;
  testcase_id?: string;
  module_id?: number;
  project_id?: number;
  name?: string;
  test_case_name?: string;
  description?: string;
  priority?: string;
  status?: string;
  created_at?: string;
}

export interface GeneratedTestStep {
  step_no: number;
  test_step_description: string;
  page: string;
  element_name: string;
  action_type: string;
  expected_result?: string;
  assertion_type?: string;
  secondary_action?: string;
  secondary_value?: string;
  xpath: string;
  values: string;
  confidence?: number;
  positional_hint?: string;
}

export interface AIGenerationResult {
  steps: GeneratedTestStep[];
  model_used: string;
  confidence_score: number;
  warnings: string[];
  test_cases_generated?: number;
}

export interface BRDGeneratedTestCase {
  id: number;
  testcase_id: string;
  name: string;
  description?: string;
  priority?: string;
  steps_count: number;
  requirement_refs?: string[];
  source_brd_ids?: number[];
}

export interface BRDTestCaseGenerationResult {
  success: boolean;
  message: string;
  generated_testcases: BRDGeneratedTestCase[];
  brd_files_processed: number;
  generation_mode: 'ai' | 'direct';
  model_used?: string | null;
  generation_summary?: unknown;
  traceability_links_created?: number;
}

export interface BRDFile {
  id: number;
  filename: string;
  file_name?: string;
  original_name?: string;
  file_type: string;
  uploaded_at?: string;
  upload_mode?: string;
  type?: string;
  file_size?: number;
  status?: string;
  project_id?: number;
}

export interface WorkflowStage {
  id: string;
  label: string;
  status: 'pending' | 'in-progress' | 'complete' | 'error';
  detail?: string;
}

export interface WorkflowTemplateSummary {
  id: string;
  name: string;
  description: string;
  category: string;
  parameters: string[];
}

export interface WorkflowExecutionRecord {
  id: string;
  workflow_id: string;
  workflow_name: string;
  status: string;
  node_results: Record<string, unknown>;
  input_data: Record<string, unknown>;
  output_data?: unknown;
  started_at?: string;
  completed_at?: string;
  total_duration_ms?: number;
  total_tokens_used?: number;
  total_cost_usd?: number;
  error?: string | null;
  triggered_by?: string;
  execution_context?: Record<string, unknown>;
  checkpoints?: Array<Record<string, unknown>>;
}

export interface WorkflowRoutingDecision {
  provider: string;
  model: string;
  temperature: number;
  max_tokens: number;
  prompt_strategy: string;
  domain: string;
  complexity: string;
  confidence: number;
  reasoning: string;
  estimated_cost: number;
  estimated_latency_ms: number;
}

// ─── Helper: safe JSON response ──────────────────────────────────────

async function jsonOrThrow<T = any>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(body.error || `API error ${res.status}`);
  }
  return res.json();
}

function extractList<T>(data: unknown, ...keys: string[]): T[] {
  if (Array.isArray(data)) return data as T[];
  if (!data || typeof data !== 'object') return [];

  for (const key of keys) {
    const value = (data as Record<string, unknown>)[key];
    if (Array.isArray(value)) {
      return value as T[];
    }
  }

  return [];
}

function normalizeBrdFile(raw: any): BRDFile {
  const preferredName = String(
    raw?.file_name || raw?.filename || raw?.name || raw?.original_name || ''
  ).trim();
  const originalName = String(
    raw?.original_name || raw?.filename || raw?.file_name || raw?.name || ''
  ).trim();
  const parsedProjectId = Number(raw?.project_id);
  const parsedFileSize = Number(raw?.file_size);
  const uploadMode = String(raw?.upload_mode || raw?.type || 'brd-generation').trim() || 'brd-generation';
  const fallbackLabel = Number.isFinite(Number(raw?.id)) ? `File ${raw.id}` : 'Uploaded Document';

  return {
    id: Number(raw?.id) || 0,
    filename: preferredName || originalName || fallbackLabel,
    file_name: preferredName || originalName || fallbackLabel,
    original_name: originalName || preferredName || fallbackLabel,
    file_type: String(raw?.file_type || 'document').trim() || 'document',
    uploaded_at: raw?.uploaded_at ? String(raw.uploaded_at) : '',
    upload_mode: uploadMode,
    type: String(raw?.type || uploadMode).trim() || uploadMode,
    file_size: Number.isFinite(parsedFileSize) ? parsedFileSize : undefined,
    status: raw?.status ? String(raw.status) : undefined,
    project_id: Number.isFinite(parsedProjectId) ? parsedProjectId : undefined,
  };
}

// ─── Project APIs ─────────────────────────────────────────────────────

export async function fetchProjects(): Promise<Project[]> {
  const res = await fetch(buildApiUrl('/api/projects'));
  if (!res.ok) return [];
  const data = await res.json();
  return extractList<Project>(data, 'projects');
}

export async function createProject(name: string, description?: string): Promise<Project> {
  const res = await fetch(buildApiUrl('/api/projects'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, description: description || '', status: 'Active' }),
  });
  return jsonOrThrow(res);
}

// ─── Module APIs ──────────────────────────────────────────────────────

export async function fetchModules(projectId: number): Promise<Module[]> {
  const res = await fetch(buildApiUrl(`/api/modules?project_id=${projectId}`));
  if (!res.ok) return [];
  const data = await res.json();
  return extractList<Module>(data, 'modules');
}

export async function createModule(
  projectId: number,
  moduleName: string,
  description?: string
): Promise<Module> {
  const res = await fetch(buildApiUrl('/api/modules'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: moduleName, project_id: projectId, description: description || '' }),
  });
  return jsonOrThrow(res);
}

// ─── Test Case APIs ───────────────────────────────────────────────────

export async function fetchTestCases(moduleId: number): Promise<TestCase[]> {
  const res = await fetch(buildApiUrl(`/api/testcases?suite_type=general&module_id=${moduleId}`));
  if (!res.ok) return [];
  const data = await res.json();
  return extractList<TestCase>(data, 'test_cases', 'testcases');
}

export async function createTestCase(
  moduleId: number,
  projectId: number,
  testCaseName: string,
  description?: string,
  priority?: string,
  projectName?: string,
  moduleName?: string
): Promise<TestCase> {
  const res = await fetch(buildApiUrl('/api/testcases'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      suite_type: 'general',
      module_id: moduleId,
      project_name: projectName || 'DefaultProj',
      module_name: moduleName || 'DefaultMod',
      name: testCaseName,
      description: description || '',
      priority: priority || 'Medium',
      status: 'Active',
    }),
  });
  return jsonOrThrow(res);
}

// ─── AI Generation APIs ──────────────────────────────────────────────

/** Generate test steps from natural language description */
export async function generateStepsFromText(payload: {
  prompt: string;
  project_id?: number;
  module_id?: number;
  tc_id?: string;
  selected_model?: string;
}): Promise<AIGenerationResult> {
  const res = await fetch(buildApiUrl('/api/ai/generate-steps-from-text'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

/** Generate test cases and steps from BRD/implementation file */
export async function generateFromFile(payload: {
  file_id: number;
  project_id?: number;
  module_id?: number;
  tc_id?: string;
  generation_type: 'test_cases' | 'test_steps' | 'both';
  selected_model?: string;
}): Promise<AIGenerationResult> {
  const res = await fetch(buildApiUrl('/api/ai/generate-from-file'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

/** Generate test cases and their test steps directly from BRD files */
export async function generateTestCasesFromBRD(payload: {
  brd_files: Array<{
    id: number;
    name?: string;
    upload_mode?: string;
    type?: string;
  }>;
  project_id: number;
  module_id: number;
  upload_mode?: string;
  generation_mode?: 'ai' | 'direct';
  selected_model?: string;
}): Promise<BRDTestCaseGenerationResult> {
  const res = await fetch(buildApiUrl('/api/generate-testcases-from-brd'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

/** Save generated test steps to a test case */
export async function saveGeneratedSteps(payload: {
  tc_id: string;
  steps: GeneratedTestStep[];
}): Promise<{ success: boolean; saved_count: number }> {
  const res = await fetch(buildApiUrl('/api/ai/save-generated-steps'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

// ─── BRD / File APIs ─────────────────────────────────────────────────

export async function fetchBRDFiles(projectId?: number, uploadMode?: string): Promise<BRDFile[]> {
  const params = new URLSearchParams();
  if (typeof projectId === 'number') {
    params.set('project_id', String(projectId));
  }
  if (uploadMode) {
    params.set('upload_mode', uploadMode);
  }

  const query = params.toString();
  const res = await fetch(buildApiUrl(`/api/brd/files${query ? `?${query}` : ''}`));
  if (!res.ok) return [];
  const data = await res.json();
  return extractList<Record<string, unknown>>(data, 'files')
    .map((file) => normalizeBrdFile(file))
    .filter((file) => file.id > 0);
}

// ─── Workflow Stage Defaults ─────────────────────────────────────────

export async function fetchWorkflowTemplates(): Promise<WorkflowTemplateSummary[]> {
  const res = await fetch(buildApiUrl('/api/workflows/templates'));
  const data = await jsonOrThrow<{ templates?: WorkflowTemplateSummary[] }>(res);
  return data.templates || [];
}

export async function executeWorkflowTemplate(payload: {
  template_id: string;
  template_params?: Record<string, unknown>;
  input_data?: Record<string, unknown>;
  triggered_by?: string;
}): Promise<{ success: boolean; execution: WorkflowExecutionRecord }> {
  const res = await fetch(buildApiUrl('/api/workflows/execute-template'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

export async function executeWorkflow(payload: {
  workflow: Record<string, unknown>;
  input_data?: Record<string, unknown>;
  triggered_by?: string;
}): Promise<{ success: boolean; execution: WorkflowExecutionRecord }> {
  const res = await fetch(buildApiUrl('/api/workflows/execute'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

export async function validateWorkflowDefinition(payload: {
  workflow: Record<string, unknown>;
}): Promise<{ valid: boolean; errors: string[]; node_count: number; edge_count: number }> {
  const res = await fetch(buildApiUrl('/api/workflows/validate'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow(res);
}

export async function routeWorkflowTask(payload: {
  task_description: string;
  constraints?: Record<string, unknown>;
}): Promise<WorkflowRoutingDecision> {
  const res = await fetch(buildApiUrl('/api/workflows/route'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await jsonOrThrow<{ routing: WorkflowRoutingDecision }>(res);
  return data.routing;
}

export async function fetchWorkflowDashboard(): Promise<Record<string, unknown>> {
  const res = await fetch(buildApiUrl('/api/workflows/dashboard'));
  return jsonOrThrow(res);
}

export async function fetchWorkflowOptimization(): Promise<Record<string, unknown>> {
  const res = await fetch(buildApiUrl('/api/workflows/optimization'));
  return jsonOrThrow(res);
}

export function getDefaultWorkflowStages(): WorkflowStage[] {
  return [
    { id: 'project', label: 'Project Creation', status: 'pending' },
    { id: 'connect-module', label: 'Connecting to Module', status: 'pending' },
    { id: 'module', label: 'Module Creation', status: 'pending' },
    { id: 'connect-testcase', label: 'Connecting to Test Cases', status: 'pending' },
    { id: 'testcase', label: 'Test Case Generation', status: 'pending' },
    { id: 'generation', label: 'AI Step Analysis', status: 'pending' },
    { id: 'persistence', label: 'Step Persistence', status: 'pending' },
  ];
}

export default {
  fetchProjects,
  createProject,
  fetchModules,
  createModule,
  fetchTestCases,
  createTestCase,
  generateStepsFromText,
  generateFromFile,
  generateTestCasesFromBRD,
  saveGeneratedSteps,
  fetchBRDFiles,
  fetchWorkflowTemplates,
  executeWorkflowTemplate,
  executeWorkflow,
  validateWorkflowDefinition,
  routeWorkflowTask,
  fetchWorkflowDashboard,
  fetchWorkflowOptimization,
  getDefaultWorkflowStages,
};
