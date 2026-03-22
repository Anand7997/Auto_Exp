import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { buildApiUrl } from '@/config/api';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { FolderKanban, Layers3, RefreshCw, ShieldCheck, TestTube2 } from 'lucide-react';

type AssetType = 'project' | 'module' | 'testcase';

interface AssignableUser {
  id: number;
  username: string;
  email: string;
  role?: string | null;
}

interface InventorySummary {
  projects: number;
  modules: number;
  testcases: number;
}

interface LegacyProject {
  id: number;
  name: string;
  description?: string | null;
  created_date?: string | null;
  unassigned_module_count: number;
  unassigned_testcase_count: number;
}

interface LegacyModule {
  id: number;
  module_name: string;
  description?: string | null;
  created_at?: string | null;
  project_id?: number | null;
  project_name?: string | null;
  requires_project_assignment: boolean;
  unassigned_testcase_count: number;
}

interface LegacyTestcase {
  id: number;
  testcase_id?: string | null;
  name: string;
  description?: string | null;
  suite_type?: string | null;
  created_date?: string | null;
  project_id?: number | null;
  project_name?: string | null;
  module_id?: number | null;
  module_name?: string | null;
  requires_project_assignment: boolean;
  requires_module_assignment: boolean;
}

interface OwnershipInventory {
  users: AssignableUser[];
  summary: InventorySummary;
  projects: LegacyProject[];
  modules: LegacyModule[];
  testcases: LegacyTestcase[];
}

const SELECT_PROJECT_FILTER = '__select_project__';
const SELECT_MODULE_FILTER = '__select_module__';
const ALL_FILTER = '__all__';
const UNLINKED_FILTER = '__unlinked__';

const formatDate = (value?: string | null): string => {
  if (!value) {
    return 'Unknown date';
  }

  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
};

const formatAssignmentMessage = (result: {
  assigned_to: string;
  projects_assigned: number;
  modules_assigned: number;
  test_suites_assigned: number;
  testcases_assigned: number;
}): string => {
  const parts = [
    `${result.projects_assigned} project${result.projects_assigned === 1 ? '' : 's'}`,
    `${result.modules_assigned} module${result.modules_assigned === 1 ? '' : 's'}`,
    `${result.test_suites_assigned} suite${result.test_suites_assigned === 1 ? '' : 's'}`,
    `${result.testcases_assigned} test case${result.testcases_assigned === 1 ? '' : 's'}`,
  ];
  return `Ownership assigned to ${result.assigned_to}. Updated ${parts.join(', ')}.`;
};

const OwnershipAssignmentPanel: React.FC = () => {
  const [inventory, setInventory] = useState<OwnershipInventory | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [assigningType, setAssigningType] = useState<AssetType | null>(null);
  const [selectedUserEmail, setSelectedUserEmail] = useState('');
  const [selectedProjectFilter, setSelectedProjectFilter] = useState(SELECT_PROJECT_FILTER);
  const [selectedModuleFilter, setSelectedModuleFilter] = useState(SELECT_MODULE_FILTER);
  const [selectedProjects, setSelectedProjects] = useState<number[]>([]);
  const [selectedModules, setSelectedModules] = useState<number[]>([]);
  const [selectedTestcases, setSelectedTestcases] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadInventory = useCallback(async (showSpinner = true) => {
    try {
      if (showSpinner) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
      setError(null);

      const response = await fetch(buildApiUrl('/api/admin/ownership/unassigned'));
      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.error || 'Failed to load legacy ownership data');
      }

      setInventory(result);
      setSelectedUserEmail((current) => {
        if (current || !Array.isArray(result.users) || result.users.length === 0) {
          return current;
        }
        return result.users[0].email;
      });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load legacy ownership data');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadInventory();
  }, [loadInventory]);

  const summary = inventory?.summary ?? { projects: 0, modules: 0, testcases: 0 };
  const projects = inventory?.projects ?? [];
  const modules = inventory?.modules ?? [];
  const testcases = inventory?.testcases ?? [];

  const modulesById = useMemo(() => new Map(modules.map((module) => [module.id, module])), [modules]);

  const getEffectiveProjectId = useCallback(
    (testcase: LegacyTestcase) => {
      if (testcase.project_id != null) {
        return testcase.project_id;
      }
      if (testcase.module_id != null) {
        return modulesById.get(testcase.module_id)?.project_id ?? null;
      }
      return null;
    },
    [modulesById]
  );

  const getEffectiveProjectName = useCallback(
    (testcase: LegacyTestcase) => {
      if (testcase.project_name) {
        return testcase.project_name;
      }
      if (testcase.module_id != null) {
        return modulesById.get(testcase.module_id)?.project_name ?? null;
      }
      return null;
    },
    [modulesById]
  );

  const matchesProjectFilter = useCallback((projectId: number | null | undefined, filterValue: string) => {
    if (filterValue === SELECT_PROJECT_FILTER) {
      return false;
    }
    if (filterValue === ALL_FILTER) {
      return true;
    }
    if (filterValue === UNLINKED_FILTER) {
      return projectId == null;
    }
    return String(projectId) === filterValue;
  }, []);

  const projectFilterOptions = useMemo(() => {
    const optionMap = new Map<string, string>();

    projects.forEach((project) => {
      optionMap.set(String(project.id), project.name);
    });

    modules.forEach((module) => {
      if (module.project_id != null) {
        optionMap.set(String(module.project_id), module.project_name || `Project ${module.project_id}`);
      }
    });

    testcases.forEach((testcase) => {
      const effectiveProjectId = getEffectiveProjectId(testcase);
      if (effectiveProjectId != null) {
        optionMap.set(
          String(effectiveProjectId),
          getEffectiveProjectName(testcase) || `Project ${effectiveProjectId}`
        );
      }
    });

    const hasUnlinkedAssets =
      modules.some((module) => module.project_id == null) ||
      testcases.some((testcase) => getEffectiveProjectId(testcase) == null);

    const sortedOptions = Array.from(optionMap.entries())
      .map(([value, label]) => ({ value, label }))
      .sort((left, right) => left.label.localeCompare(right.label));

    return [
      { value: SELECT_PROJECT_FILTER, label: 'Select project' },
      { value: ALL_FILTER, label: 'All projects' },
      ...sortedOptions,
      ...(hasUnlinkedAssets ? [{ value: UNLINKED_FILTER, label: 'Without project' }] : []),
    ];
  }, [getEffectiveProjectId, getEffectiveProjectName, modules, projects, testcases]);

  const hasProjectFilter = selectedProjectFilter !== SELECT_PROJECT_FILTER;

  const filteredProjects = useMemo(() => {
    if (selectedProjectFilter === SELECT_PROJECT_FILTER) {
      return [];
    }
    if (selectedProjectFilter === ALL_FILTER) {
      return projects;
    }
    if (selectedProjectFilter === UNLINKED_FILTER) {
      return [];
    }
    return projects.filter((project) => String(project.id) === selectedProjectFilter);
  }, [projects, selectedProjectFilter]);

  const filteredModules = useMemo(() => {
    if (!hasProjectFilter) {
      return [];
    }
    return modules.filter((module) => matchesProjectFilter(module.project_id, selectedProjectFilter));
  }, [hasProjectFilter, matchesProjectFilter, modules, selectedProjectFilter]);

  const moduleFilterOptions = useMemo(() => {
    const hasUnlinkedTestcases = testcases.some((testcase) => {
      if (!hasProjectFilter || testcase.module_id != null) {
        return false;
      }
      return matchesProjectFilter(getEffectiveProjectId(testcase), selectedProjectFilter);
    });

    return [
      { value: SELECT_MODULE_FILTER, label: 'Select module' },
      { value: ALL_FILTER, label: 'All modules' },
      ...filteredModules.map((module) => ({
        value: String(module.id),
        label: module.project_name ? `${module.module_name} (${module.project_name})` : module.module_name,
      })),
      ...(hasUnlinkedTestcases ? [{ value: UNLINKED_FILTER, label: 'Without module' }] : []),
    ];
  }, [filteredModules, getEffectiveProjectId, hasProjectFilter, matchesProjectFilter, selectedProjectFilter, testcases]);

  const filteredTestcases = useMemo(() => {
    if (!hasProjectFilter) {
      return [];
    }

    const projectScopedTestcases = testcases.filter((testcase) =>
      matchesProjectFilter(getEffectiveProjectId(testcase), selectedProjectFilter)
    );

    if (selectedModuleFilter === SELECT_MODULE_FILTER) {
      return [];
    }

    if (selectedModuleFilter === ALL_FILTER) {
      return projectScopedTestcases;
    }

    if (selectedModuleFilter === UNLINKED_FILTER) {
      return projectScopedTestcases.filter((testcase) => testcase.module_id == null);
    }

    return projectScopedTestcases.filter((testcase) => String(testcase.module_id) === selectedModuleFilter);
  }, [
    getEffectiveProjectId,
    hasProjectFilter,
    matchesProjectFilter,
    selectedModuleFilter,
    selectedProjectFilter,
    testcases,
  ]);

  useEffect(() => {
    setSelectedModuleFilter(SELECT_MODULE_FILTER);
  }, [selectedProjectFilter]);

  useEffect(() => {
    setSelectedProjects((current) => current.filter((id) => filteredProjects.some((project) => project.id === id)));
  }, [filteredProjects]);

  useEffect(() => {
    setSelectedModules((current) => current.filter((id) => filteredModules.some((module) => module.id === id)));
  }, [filteredModules]);

  useEffect(() => {
    setSelectedTestcases((current) => current.filter((id) => filteredTestcases.some((testcase) => testcase.id === id)));
  }, [filteredTestcases]);

  useEffect(() => {
    const validProjectFilters = new Set(projectFilterOptions.map((option) => option.value));
    if (!validProjectFilters.has(selectedProjectFilter)) {
      setSelectedProjectFilter(SELECT_PROJECT_FILTER);
    }
  }, [projectFilterOptions, selectedProjectFilter]);

  const selectedCounts = useMemo(
    () => ({
      project: selectedProjects.length,
      module: selectedModules.length,
      testcase: selectedTestcases.length,
    }),
    [selectedProjects.length, selectedModules.length, selectedTestcases.length]
  );

  const getSelectedIds = (assetType: AssetType): number[] => {
    if (assetType === 'project') {
      return selectedProjects;
    }
    if (assetType === 'module') {
      return selectedModules;
    }
    return selectedTestcases;
  };

  const toggleSelection = (assetType: AssetType, assetId: number) => {
    if (assetType === 'project') {
      setSelectedProjects((current) =>
        current.includes(assetId) ? current.filter((id) => id !== assetId) : [...current, assetId]
      );
      return;
    }
    if (assetType === 'module') {
      setSelectedModules((current) =>
        current.includes(assetId) ? current.filter((id) => id !== assetId) : [...current, assetId]
      );
      return;
    }
    setSelectedTestcases((current) =>
      current.includes(assetId) ? current.filter((id) => id !== assetId) : [...current, assetId]
    );
  };

  const toggleAll = (assetType: AssetType, ids: number[]) => {
    const uniqueIds = Array.from(new Set(ids));
    const currentSelection = getSelectedIds(assetType);
    const setter =
      assetType === 'project'
        ? setSelectedProjects
        : assetType === 'module'
          ? setSelectedModules
          : setSelectedTestcases;

    const everySelected = uniqueIds.length > 0 && uniqueIds.every((id) => currentSelection.includes(id));
    setter(everySelected ? [] : uniqueIds);
  };

  const assignSelected = async (assetType: AssetType) => {
    const assetIds = getSelectedIds(assetType);

    if (!selectedUserEmail) {
      setError('Choose the user who should own the legacy assets.');
      return;
    }
    if (assetIds.length === 0) {
      setError('Select at least one row before assigning ownership.');
      return;
    }

    try {
      setAssigningType(assetType);
      setError(null);
      setFeedback(null);

      const response = await fetch(buildApiUrl('/api/admin/ownership/assign'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          asset_type: assetType,
          asset_ids: assetIds,
          user_email: selectedUserEmail,
        }),
      });

      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || 'Failed to assign ownership');
      }

      if (assetType === 'project') {
        setSelectedProjects([]);
      } else if (assetType === 'module') {
        setSelectedModules([]);
      } else {
        setSelectedTestcases([]);
      }

      setFeedback(formatAssignmentMessage(result));
      await loadInventory(false);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to assign ownership');
    } finally {
      setAssigningType(null);
    }
  };

  const renderSectionHeader = (
    title: string,
    assetType: AssetType,
    count: number,
    ids: number[],
    colorClass: string
  ) => {
    const currentSelection = getSelectedIds(assetType);
    const everySelected = ids.length > 0 && ids.every((id) => currentSelection.includes(id));

    return (
      <div className="flex flex-col gap-3 border-b border-gray-200 pb-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h3 className="text-lg font-semibold text-gray-900">{title}</h3>
          <p className="text-sm text-gray-600">
            {count} legacy {count === 1 ? 'record' : 'records'} waiting for ownership.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => toggleAll(assetType, ids)} disabled={count === 0}>
            {everySelected ? 'Clear All' : 'Select All'}
          </Button>
          <Button
            size="sm"
            className={colorClass}
            disabled={assigningType !== null || selectedCounts[assetType] === 0 || !selectedUserEmail}
            onClick={() => void assignSelected(assetType)}
          >
            {assigningType === assetType ? 'Assigning...' : `Assign Selected (${selectedCounts[assetType]})`}
          </Button>
        </div>
      </div>
    );
  };

  if (loading) {
    return (
      <div className="flex min-h-[320px] items-center justify-center">
        <div className="text-center">
          <RefreshCw className="mx-auto mb-3 h-8 w-8 animate-spin text-blue-600" />
          <p className="text-sm text-gray-600">Loading legacy ownership data...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 rounded-lg border border-blue-200 bg-blue-50 p-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Assigning Tests</h2>
          <p className="mt-1 text-sm text-gray-700">
            Re-home old projects, modules, and test cases that existed before ownership was enforced.
          </p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <select
            value={selectedUserEmail}
            onChange={(event) => setSelectedUserEmail(event.target.value)}
            className="min-w-[260px] rounded-md border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900"
          >
            <option value="">Select owner</option>
            {(inventory?.users ?? []).map((user) => (
              <option key={user.id} value={user.email}>
                {user.username} ({user.email})
              </option>
            ))}
          </select>
          <Button variant="outline" onClick={() => void loadInventory(false)} disabled={refreshing || assigningType !== null}>
            {refreshing ? 'Refreshing...' : 'Refresh'}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      ) : null}
      {feedback ? (
        <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-700">{feedback}</div>
      ) : null}

      <Card className="border-slate-200">
        <CardContent className="grid gap-4 p-6 md:grid-cols-2">
          <div className="space-y-2">
            <label htmlFor="ownership-project-filter" className="text-sm font-medium text-gray-700">
              Project Filter
            </label>
            <select
              id="ownership-project-filter"
              value={selectedProjectFilter}
              onChange={(event) => setSelectedProjectFilter(event.target.value)}
              className="w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900"
            >
              {projectFilterOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="text-xs text-gray-500">
              Choose a project first. Modules and test cases will load only for that project.
            </p>
          </div>
          <div className="space-y-2">
            <label htmlFor="ownership-module-filter" className="text-sm font-medium text-gray-700">
              Module Filter
            </label>
            <select
              id="ownership-module-filter"
              value={selectedModuleFilter}
              onChange={(event) => setSelectedModuleFilter(event.target.value)}
              disabled={!hasProjectFilter}
              className="w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 disabled:cursor-not-allowed disabled:bg-gray-100 disabled:text-gray-500"
            >
              {moduleFilterOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="text-xs text-gray-500">
              After picking a project, choose a module to load its test cases. You can switch to All modules if you want the full project scope.
            </p>
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card className="border-blue-100">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <FolderKanban className="h-5 w-5 text-blue-600" />
              Projects
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-bold text-gray-900">{summary.projects}</p>
            <p className="text-sm text-gray-600">Unowned legacy projects</p>
          </CardContent>
        </Card>
        <Card className="border-amber-100">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Layers3 className="h-5 w-5 text-amber-600" />
              Modules
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-bold text-gray-900">{summary.modules}</p>
            <p className="text-sm text-gray-600">Unowned legacy modules</p>
          </CardContent>
        </Card>
        <Card className="border-emerald-100">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <TestTube2 className="h-5 w-5 text-emerald-600" />
              Test Cases
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-bold text-gray-900">{summary.testcases}</p>
            <p className="text-sm text-gray-600">Unowned legacy test cases</p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="space-y-4 p-6">
          {renderSectionHeader(
            'Projects',
            'project',
            filteredProjects.length,
            filteredProjects.map((project) => project.id),
            'bg-blue-600 text-white hover:bg-blue-700'
          )}
          {!hasProjectFilter ? (
            <p className="text-sm text-gray-600">Select a project from the filter above to load its project record.</p>
          ) : filteredProjects.length === 0 ? (
            <p className="text-sm text-gray-600">
              {selectedProjectFilter === UNLINKED_FILTER
                ? 'There are no project records without a linked project.'
                : 'No legacy projects match the current project filter.'}
            </p>
          ) : (
            <div className="space-y-3">
              {filteredProjects.map((project) => (
                <label
                  key={project.id}
                  className="flex cursor-pointer items-start gap-3 rounded-lg border border-gray-200 p-4 transition-colors hover:border-blue-300 hover:bg-blue-50/40"
                >
                  <input
                    type="checkbox"
                    checked={selectedProjects.includes(project.id)}
                    onChange={() => toggleSelection('project', project.id)}
                    className="mt-1 h-4 w-4 rounded border-gray-300"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-gray-900">{project.name}</p>
                      <span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-700">
                        {project.unassigned_module_count} module{project.unassigned_module_count === 1 ? '' : 's'}
                      </span>
                      <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-700">
                        {project.unassigned_testcase_count} test case{project.unassigned_testcase_count === 1 ? '' : 's'}
                      </span>
                    </div>
                    {project.description ? <p className="mt-1 text-sm text-gray-600">{project.description}</p> : null}
                    <p className="mt-2 text-xs text-gray-500">Created: {formatDate(project.created_date)}</p>
                  </div>
                </label>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-4 p-6">
          {renderSectionHeader(
            'Modules',
            'module',
            filteredModules.length,
            filteredModules.map((module) => module.id),
            'bg-amber-600 text-white hover:bg-amber-700'
          )}
          {!hasProjectFilter ? (
            <p className="text-sm text-gray-600">Select a project from the filter above to load its modules.</p>
          ) : filteredModules.length === 0 ? (
            <p className="text-sm text-gray-600">No legacy modules are waiting for ownership for the selected project.</p>
          ) : (
            <div className="space-y-3">
              {filteredModules.map((module) => (
                <label
                  key={module.id}
                  className="flex cursor-pointer items-start gap-3 rounded-lg border border-gray-200 p-4 transition-colors hover:border-amber-300 hover:bg-amber-50/40"
                >
                  <input
                    type="checkbox"
                    checked={selectedModules.includes(module.id)}
                    onChange={() => toggleSelection('module', module.id)}
                    className="mt-1 h-4 w-4 rounded border-gray-300"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-gray-900">{module.module_name}</p>
                      {module.project_name ? (
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                          {module.project_name}
                        </span>
                      ) : null}
                      <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-700">
                        {module.unassigned_testcase_count} test case{module.unassigned_testcase_count === 1 ? '' : 's'}
                      </span>
                      {module.requires_project_assignment ? (
                        <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium text-orange-700">
                          Parent project will be assigned too
                        </span>
                      ) : null}
                    </div>
                    {module.description ? <p className="mt-1 text-sm text-gray-600">{module.description}</p> : null}
                    <p className="mt-2 text-xs text-gray-500">Created: {formatDate(module.created_at)}</p>
                  </div>
                </label>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-4 p-6">
          {renderSectionHeader(
            'Test Cases',
            'testcase',
            filteredTestcases.length,
            filteredTestcases.map((testcase) => testcase.id),
            'bg-emerald-600 text-white hover:bg-emerald-700'
          )}
          {!hasProjectFilter ? (
            <p className="text-sm text-gray-600">Select a project from the filter above to load its test cases.</p>
          ) : selectedModuleFilter === SELECT_MODULE_FILTER ? (
            <p className="text-sm text-gray-600">Select a module from the filter above to load its test cases.</p>
          ) : filteredTestcases.length === 0 ? (
            <p className="text-sm text-gray-600">
              No legacy test cases are waiting for ownership for the selected project and module filter.
            </p>
          ) : (
            <div className="space-y-3">
              {filteredTestcases.map((testcase) => (
                <label
                  key={testcase.id}
                  className="flex cursor-pointer items-start gap-3 rounded-lg border border-gray-200 p-4 transition-colors hover:border-emerald-300 hover:bg-emerald-50/40"
                >
                  <input
                    type="checkbox"
                    checked={selectedTestcases.includes(testcase.id)}
                    onChange={() => toggleSelection('testcase', testcase.id)}
                    className="mt-1 h-4 w-4 rounded border-gray-300"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-gray-900">{testcase.name}</p>
                      {testcase.testcase_id ? (
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                          {testcase.testcase_id}
                        </span>
                      ) : null}
                      {testcase.suite_type ? (
                        <span className="rounded-full bg-violet-100 px-2 py-0.5 text-xs font-medium text-violet-700">
                          {testcase.suite_type}
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-1 text-sm text-gray-600">
                      Project: {testcase.project_name || 'Unlinked'} | Module: {testcase.module_name || 'Unlinked'}
                    </p>
                    {testcase.description ? <p className="mt-1 text-sm text-gray-600">{testcase.description}</p> : null}
                    <div className="mt-2 flex flex-wrap gap-2">
                      {testcase.requires_project_assignment ? (
                        <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium text-orange-700">
                          Parent project will be assigned too
                        </span>
                      ) : null}
                      {testcase.requires_module_assignment ? (
                        <span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-700">
                          Parent module will be assigned too
                        </span>
                      ) : null}
                      {!testcase.requires_project_assignment && !testcase.requires_module_assignment ? (
                        <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-700">
                          Ready for direct assignment
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-2 text-xs text-gray-500">Created: {formatDate(testcase.created_date)}</p>
                  </div>
                </label>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 text-slate-600" />
          <div>
            <p className="font-medium text-slate-900">How this migration works</p>
            <p className="mt-1">
              Assigning a module or a test case also fills in any missing parent ownership so the selected assets stay usable
              inside the user&apos;s workspace after migration.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};

export default OwnershipAssignmentPanel;
