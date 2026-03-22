/**
 * Shared domain types used across components and services.
 *
 * When a component defines a local interface that mirrors one of these,
 * prefer importing from here instead of re-declaring.
 */

// ── Auth / Users ──────────────────────────────────────────────────
export interface User {
  id: number;
  username: string;
  email: string;
  role?: string;
  status?: string;
  last_login?: string;
}

// ── Projects & Modules ───────────────────────────────────────────
export interface Project {
  id: number;
  name: string;
  description?: string;
  created_at?: string;
}

export interface Module {
  id: number;
  module_name: string;
  project_id: number;
  description?: string;
  created_at?: string;
}

// ── Test Steps ───────────────────────────────────────────────────
export interface TestStep {
  tc_id?: string;
  step_no: number;
  test_step_description: string;
  element_name: string;
  action_type: string;
  xpath: string;
  values?: string;
}

// ── Test Cases ───────────────────────────────────────────────────
export interface TestCase {
  id: string;
  name: string;
  project?: string;
  module?: string;
  priority?: 'high' | 'medium' | 'low';
  description?: string;
  suite_type?: string;
  has_values?: boolean;
  value_sets?: number;
}

// ── Execution / Results ──────────────────────────────────────────
export interface StepResult {
  step_no: number;
  description: string;
  element_name: string;
  action_type: string;
  xpath: string;
  status: 'PASS' | 'FAIL' | 'SKIP';
  error_message?: string;
  screenshot?: string;
}

export interface TestResult {
  id: string;
  testcase_name: string;
  status: 'PASS' | 'FAIL' | 'SKIP';
  start_time: string;
  end_time?: string;
  duration?: number;
  step_results?: StepResult[];
}

// ── Function Assignments ─────────────────────────────────────────
export interface AppFunction {
  id: string;
  name: string;
  description?: string;
}

export interface FunctionAssignment {
  id: number;
  function_name: string;
  user_email: string;
  assigned_at?: string;
}
