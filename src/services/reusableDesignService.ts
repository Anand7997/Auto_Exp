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
}

export const reusableDesignService = new ReusableDesignService();
