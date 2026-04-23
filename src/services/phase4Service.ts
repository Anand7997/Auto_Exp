/**
 * Phase 4 – Frontend service layer for:
 *  - Traceability matrix, flaky detection, failure clustering, coverage dashboard
 *  - AI BRD summarization, locator healing, failure triage, impact suggestions
 */

import { buildApiUrl } from '@/config/api';

// ─── Helpers ──────────────────────────────────────────────────────────

async function apiFetch<T = any>(path: string, options?: RequestInit): Promise<T> {
  const token = localStorage.getItem('token');
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((options?.headers as Record<string, string>) ?? {}),
  };
  const res = await fetch(buildApiUrl(path), { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(body.error || `API error ${res.status}`);
  }
  return res.json();
}

// ─── Phase 4A: Reporting & Traceability ───────────────────────────────

export async function fetchTraceabilityMatrix(projectId?: number) {
  const qs = projectId ? `?project_id=${projectId}` : '';
  return apiFetch(`/api/reporting/traceability${qs}`);
}

export async function fetchFlakyTests(window = 20, threshold = 0.25) {
  return apiFetch(`/api/reporting/flaky-tests?window=${window}&threshold=${threshold}`);
}

export async function fetchFailureClusters(limit = 500) {
  return apiFetch(`/api/reporting/failure-clusters?limit=${limit}`);
}

export async function fetchCoverageDashboard(projectId?: number) {
  const qs = projectId ? `?project_id=${projectId}` : '';
  return apiFetch(`/api/reporting/coverage-dashboard${qs}`);
}

// ─── Phase 4B: AI-Assisted Authoring ──────────────────────────────────

export async function aiSummarizeBrdToModules(payload: {
  brd_text?: string;
  brd_file_id?: number;
  project_name?: string;
  max_modules?: number;
  selected_model?: string;
}) {
  return apiFetch('/api/ai/summarize-brd-to-modules', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function aiHealLocator(payload: {
  page_name: string;
  object_name: string;
  current_xpath: string;
  page_html_snippet?: string;
  error_message?: string;
  selected_model?: string;
}) {
  return apiFetch('/api/ai/heal-locator', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function aiTriageFailure(payload: {
  testcase_name?: string;
  error_message?: string;
  execution_id?: string | number;
  step_details?: any;
  executor_type?: string;
  selected_model?: string;
}) {
  return apiFetch('/api/ai/triage-failure', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function aiSuggestImpact(payload: {
  page_name: string;
  changed_objects: Array<{
    object_name: string;
    old_xpath?: string;
    new_xpath?: string;
    affected_testcase_count?: number;
    module_usage_count?: number;
  }>;
  selected_model?: string;
}) {
  return apiFetch('/api/ai/suggest-impact', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
