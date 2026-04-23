import { buildApiUrl } from '@/config/api';

export interface ReusableBusinessModuleStep {
  id?: number;
  step_order: number;
  step_description: string;
  page_name?: string | null;
  object_name?: string | null;
  action_type: string;
  xpath_snapshot?: string | null;
  value_template?: string | null;
  source_object_id?: number | null;
}

export interface ReusableBusinessModuleSummary {
  id: number;
  project_id: number | null;
  module_name: string;
  description: string | null;
  status: string;
  default_dataset_id: number | null;
  default_dataset_name: string | null;
  source_testcase_id?: number | null;
  source_testcase_name?: string | null;
  current_version: number;
  step_count: number;
  impacted_testcase_count: number;
  created_at: string | null;
  updated_at: string | null;
  steps?: ReusableBusinessModuleStep[];
}

export interface DesignDatasetSummary {
  id: number;
  project_id: number | null;
  dataset_name: string;
  description: string | null;
  status: string;
  current_version: number;
  preview: unknown;
  impacted_testcase_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface TestcaseCompositionItem {
  id?: number;
  business_module_id: number;
  dataset_id?: number | null;
  binding_json?: {
    row_index?: number;
    overrides?: Record<string, string>;
  };
  business_module_name?: string;
  default_dataset_id?: number | null;
  default_dataset_name?: string | null;
  effective_dataset_id?: number | null;
  effective_dataset_name?: string | null;
  sequence_no?: number;
}

export interface CompiledDesignStep {
  id: string;
  step_no: number;
  test_step_description: string;
  page: string;
  element_name: string;
  action_type: string;
  xpath: string;
  values: string;
  business_module_id: number;
  business_module_name?: string;
  dataset_id?: number | null;
  dataset_name?: string | null;
}

export interface TestcaseReusableDesignResponse {
  testcase: {
    id: number;
    name: string;
    testcase_id: string;
    project_id: number | null;
    module_id: number | null;
    project_name: string;
    module_name: string;
  };
  composition: {
    id: number;
    testcase_id: number;
    current_version: number;
    generated_steps_count: number;
  } | null;
  items: TestcaseCompositionItem[];
  compiled_steps: CompiledDesignStep[];
}

export interface ReusableExecutionDatasetSummary {
  found: boolean;
  testcase: {
    id: number;
    name: string;
    testcase_id: string;
    project_id?: number | null;
    module_id?: number | null;
    project_name?: string;
    module_name?: string;
  };
  datasetName: string;
  datasetNames: string[];
  datasets: Array<{
    id: number;
    dataset_name: string;
    row_count: number;
  }>;
  dataSets: number;
  businessModules: string[];
  selectedRowIndex: number;
}

export interface ExcelFileSummary {
  id: number;
  file_name: string;
  original_name: string;
  uploaded_at: string;
  file_size: number;
  status?: string;
}

export interface ExcelSheetSummary {
  name: string;
  row_count: number;
}

export interface ExcelParseResponse {
  success: boolean;
  file_id: number;
  file_name: string;
  sheet_name: string;
  headers: string[];
  values: Array<Record<string, string>>;
  total_rows: number;
  data_sets: number;
  available_sheets?: string[];
}

export interface AssetVersionRecord {
  id: number;
  asset_type: string;
  asset_id: number;
  asset_name: string | null;
  version_number: number;
  change_type: string;
  snapshot: unknown;
  created_by: string | null;
  created_at: string | null;
}

export interface VersionDiffResult {
  asset_type: string;
  asset_id: number;
  from_version: number;
  to_version: number;
  from_change_type: string | null;
  to_change_type: string | null;
  from_created_by: string | null;
  to_created_by: string | null;
  from_created_at: string | null;
  to_created_at: string | null;
  diff: {
    added: Record<string, unknown>;
    removed: Record<string, unknown>;
    changed: Record<string, { old: unknown; new: unknown }>;
    unchanged: string[];
    has_changes: boolean;
  };
}

export interface StaleLocator {
  id: number;
  page_name: string;
  object_name: string;
  xpath: string;
  updated_at: string | null;
  days_since_update: number;
  module_usage_count: number;
  warning: string;
}

export interface DuplicateCheckResult {
  has_duplicates: boolean;
  duplicates: Array<{
    id: number;
    page_name: string;
    object_name: string;
    xpath: string;
    match_type: 'exact_name' | 'same_xpath';
  }>;
  warnings: string[];
}

export interface DatasetPreviewResult {
  dataset_id: number;
  dataset_name: string;
  total_rows: number;
  selected_row_index: number;
  resolved_record: Record<string, unknown>;
  all_rows: Array<Record<string, unknown>>;
  environment_overrides_applied: boolean;
  field_names: string[];
}

export interface ImpactSyncResult {
  asset_type: string;
  asset_id: number;
  total_impacted: number;
  synced_count: number;
  synced_testcases: Array<{
    testcase_id: number;
    testcase_name: string;
    generated_steps_count: number;
    table_name?: string;
  }>;
}

const ensureOk = async (response: Response) => {
  if (response.ok) {
    return response;
  }

  let message = `Request failed: ${response.status}`;
  try {
    const errorPayload = await response.json();
    message = errorPayload.error || message;
  } catch {
    // ignore json parse failures
  }
  throw new Error(message);
};

class ReusableDesignService {
  async listBusinessModules(projectId?: number, includeSteps = false): Promise<ReusableBusinessModuleSummary[]> {
    const search = new URLSearchParams();
    if (typeof projectId === 'number') {
      search.set('project_id', String(projectId));
    }
    if (includeSteps) {
      search.set('include_steps', 'true');
    }

    const suffix = search.size ? `?${search.toString()}` : '';
    const response = await fetch(buildApiUrl(`/api/reusable-design/business-modules${suffix}`));
    await ensureOk(response);
    const payload = await response.json();
    return payload.business_modules || [];
  }

  async listDatasets(projectId?: number): Promise<DesignDatasetSummary[]> {
    const suffix = typeof projectId === 'number' ? `?project_id=${projectId}` : '';
    const response = await fetch(buildApiUrl(`/api/reusable-design/datasets${suffix}`));
    await ensureOk(response);
    const payload = await response.json();
    return payload.datasets || [];
  }

  async getTestcaseComposition(testcaseId: number): Promise<TestcaseReusableDesignResponse> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/testcases/${testcaseId}/composition`));
    await ensureOk(response);
    return response.json();
  }

  async getExecutionDatasetSummary(testcaseId: number): Promise<ReusableExecutionDatasetSummary> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/testcases/${testcaseId}/execution-datasets`));
    await ensureOk(response);
    return response.json();
  }

  async saveTestcaseComposition(testcaseId: number, items: TestcaseCompositionItem[]) {
    const response = await fetch(buildApiUrl(`/api/reusable-design/testcases/${testcaseId}/composition`), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        items,
        sync_to_test_steps: true,
      }),
    });
    await ensureOk(response);
    return response.json();
  }

  async createDataset(payload: {
    project_id?: number | null;
    dataset_name: string;
    description?: string;
    data: unknown;
  }): Promise<DesignDatasetSummary> {
    const response = await fetch(buildApiUrl('/api/reusable-design/datasets'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });
    await ensureOk(response);
    return response.json();
  }

  async updateDataset(datasetId: number, payload: {
    project_id?: number | null;
    dataset_name: string;
    description?: string;
    data: unknown;
  }): Promise<DesignDatasetSummary> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/datasets/${datasetId}`), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });
    await ensureOk(response);
    return response.json();
  }

  async deleteDataset(datasetId: number) {
    const response = await fetch(buildApiUrl(`/api/reusable-design/datasets/${datasetId}`), {
      method: 'DELETE',
    });
    await ensureOk(response);
    return response.json();
  }

  async updateBusinessModule(businessModuleId: number, payload: {
    project_id?: number | null;
    module_name: string;
    description?: string;
    steps: ReusableBusinessModuleStep[];
    status?: string;
    default_dataset_id?: number | null;
  }): Promise<ReusableBusinessModuleSummary> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/business-modules/${businessModuleId}`), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });
    await ensureOk(response);
    return response.json();
  }

  async createBusinessModule(payload: {
    project_id?: number | null;
    module_name: string;
    description?: string;
    steps: ReusableBusinessModuleStep[];
    status?: string;
    default_dataset_id?: number | null;
  }): Promise<ReusableBusinessModuleSummary> {
    const response = await fetch(buildApiUrl('/api/reusable-design/business-modules'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });
    await ensureOk(response);
    return response.json();
  }

  async deleteBusinessModule(businessModuleId: number) {
    const response = await fetch(buildApiUrl(`/api/reusable-design/business-modules/${businessModuleId}`), {
      method: 'DELETE',
    });
    await ensureOk(response);
    return response.json();
  }

  async promoteTestcaseToBusinessModule(payload: {
    testcase_id: number;
    module_name: string;
    description?: string;
    parameterize_values?: boolean;
    create_seed_dataset?: boolean;
  }) {
    const response = await fetch(buildApiUrl('/api/reusable-design/business-modules/from-testcase'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });
    await ensureOk(response);
    return response.json();
  }

  async getImpact(params: {
    asset_type: 'business_module' | 'dataset' | 'governed_object';
    asset_id?: number;
    page_name?: string;
    object_name?: string;
  }) {
    const search = new URLSearchParams();
    search.set('asset_type', params.asset_type);
    if (typeof params.asset_id === 'number') {
      search.set('asset_id', String(params.asset_id));
    }
    if (params.page_name) {
      search.set('page_name', params.page_name);
    }
    if (params.object_name) {
      search.set('object_name', params.object_name);
    }

    const response = await fetch(buildApiUrl(`/api/reusable-design/impact?${search.toString()}`));
    await ensureOk(response);
    return response.json();
  }

  async listExcelFiles(): Promise<ExcelFileSummary[]> {
    const response = await fetch(buildApiUrl('/api/excel-files'));
    await ensureOk(response);
    const payload = await response.json();
    return payload.files || [];
  }

  async uploadExcelFile(file: File): Promise<ExcelFileSummary> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(buildApiUrl('/api/excel-files/upload'), {
      method: 'POST',
      body: formData,
    });
    await ensureOk(response);
    const payload = await response.json();
    return {
      id: Number(payload.file_id),
      file_name: payload.file_name,
      original_name: payload.original_name,
      file_size: Number(payload.file_size || 0),
      uploaded_at: payload.uploaded_at || new Date().toISOString(),
      status: payload.status,
    };
  }

  async listExcelSheets(fileId: number): Promise<ExcelSheetSummary[]> {
    const response = await fetch(buildApiUrl(`/api/excel-files/${fileId}/sheets`));
    await ensureOk(response);
    const payload = await response.json();
    return payload.sheets || [];
  }

  async parseExcelFile(fileId: number, sheetName?: string): Promise<ExcelParseResponse> {
    const suffix = sheetName ? `?sheet_name=${encodeURIComponent(sheetName)}` : '';
    const response = await fetch(buildApiUrl(`/api/excel-files/${fileId}/parse${suffix}`));
    await ensureOk(response);
    return response.json();
  }

  // --- Phase 2: Version history ---

  async getVersionHistory(assetType: string, assetId: number, limit = 20): Promise<AssetVersionRecord[]> {
    const search = new URLSearchParams({ asset_type: assetType, asset_id: String(assetId), limit: String(limit) });
    const response = await fetch(buildApiUrl(`/api/reusable-design/versions?${search.toString()}`));
    await ensureOk(response);
    const payload = await response.json();
    return payload.versions || [];
  }

  async getVersionDiff(
    assetType: string,
    assetId: number,
    fromVersion: number,
    toVersion: number,
  ): Promise<VersionDiffResult> {
    const search = new URLSearchParams({
      asset_type: assetType,
      asset_id: String(assetId),
      from_version: String(fromVersion),
      to_version: String(toVersion),
    });
    const response = await fetch(buildApiUrl(`/api/reusable-design/versions/diff?${search.toString()}`));
    await ensureOk(response);
    return response.json();
  }

  async restoreVersion(
    assetType: string,
    assetId: number,
    targetVersion: number,
  ): Promise<{ restored: boolean; restored_version: number; business_module?: unknown; dataset?: unknown }> {
    const response = await fetch(buildApiUrl('/api/reusable-design/versions/restore'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ asset_type: assetType, asset_id: assetId, target_version: targetVersion }),
    });
    await ensureOk(response);
    return response.json();
  }

  // --- Phase 2: Module governance ---

  async transitionModuleStatus(
    businessModuleId: number,
    newStatus: string,
  ): Promise<{ business_module_id: number; previous_status: string; new_status: string; version: number }> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/business-modules/${businessModuleId}/status`), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: newStatus }),
    });
    await ensureOk(response);
    return response.json();
  }

  // --- Phase 2: Governed object rules ---

  async checkDuplicates(pageName: string, objectName: string, xpath: string, excludeId?: number): Promise<DuplicateCheckResult> {
    const search = new URLSearchParams({ page_name: pageName, object_name: objectName, xpath });
    if (excludeId != null) search.set('exclude_id', String(excludeId));
    const response = await fetch(buildApiUrl(`/api/reusable-design/object-repository/check-duplicates?${search.toString()}`));
    await ensureOk(response);
    return response.json();
  }

  async getStaleLocators(pageName?: string, thresholdDays = 30): Promise<StaleLocator[]> {
    const search = new URLSearchParams({ threshold_days: String(thresholdDays) });
    if (pageName) search.set('page_name', pageName);
    const response = await fetch(buildApiUrl(`/api/reusable-design/object-repository/stale-locators?${search.toString()}`));
    await ensureOk(response);
    const payload = await response.json();
    return payload.stale_locators || [];
  }

  // --- Phase 2: Dataset preview with environment overrides ---

  async previewDatasetExecution(
    datasetId: number,
    rowIndex?: number,
    environmentOverrides?: Record<string, string>,
  ): Promise<DatasetPreviewResult> {
    const response = await fetch(buildApiUrl(`/api/reusable-design/datasets/${datasetId}/preview`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ row_index: rowIndex ?? 0, environment_overrides: environmentOverrides }),
    });
    await ensureOk(response);
    return response.json();
  }

  // --- Phase 2: Actionable impact sync ---

  async applyImpactSync(
    assetType: string,
    assetId: number,
    testcaseIds?: number[],
  ): Promise<ImpactSyncResult> {
    const response = await fetch(buildApiUrl('/api/reusable-design/impact/sync'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ asset_type: assetType, asset_id: assetId, testcase_ids: testcaseIds }),
    });
    await ensureOk(response);
    return response.json();
  }
}

export const reusableDesignService = new ReusableDesignService();
