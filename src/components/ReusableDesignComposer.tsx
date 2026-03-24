import React, { useEffect, useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useToast } from '@/hooks/use-toast';
import { ArrowDown, ArrowUp, Layers3, Plus, RefreshCw, Save, Trash2 } from 'lucide-react';
import {
  CompiledDesignStep,
  DesignDatasetSummary,
  ReusableBusinessModuleSummary,
  TestcaseCompositionItem,
  reusableDesignService,
} from '@/services/reusableDesignService';

interface ReusableDesignComposerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedProject?: { id?: number; name?: string; project_name?: string } | null;
  selectedTestCase?: { id: number; name: string } | null;
  onCompositionSaved?: () => Promise<void> | void;
}

const PLACEHOLDER_PATTERN = /\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g;

const createEmptyItem = (): TestcaseCompositionItem => ({
  business_module_id: 0,
  dataset_id: null,
  binding_json: { row_index: 0, overrides: {} },
});

const extractPlaceholders = (value?: string | null): string[] => {
  if (!value) {
    return [];
  }

  const keys = new Set<string>();
  for (const match of value.matchAll(PLACEHOLDER_PATTERN)) {
    const key = (match[1] || '').trim();
    if (key) {
      keys.add(key);
    }
  }

  return Array.from(keys);
};

const getModuleDatasetKeys = (module?: ReusableBusinessModuleSummary | null): string[] => {
  if (!module?.steps?.length) {
    return [];
  }

  const keys = new Set<string>();
  module.steps.forEach((step) => {
    extractPlaceholders(step.value_template).forEach((key) => keys.add(key));
    extractPlaceholders(step.step_description).forEach((key) => keys.add(key));
  });

  return Array.from(keys);
};

const normalizePreviewRecord = (record: unknown): Record<string, string> => {
  if (!record || Array.isArray(record) || typeof record !== 'object') {
    return {};
  }

  return Object.fromEntries(
    Object.entries(record as Record<string, unknown>).map(([key, value]) => [key, value == null ? '' : String(value)]),
  );
};

const buildDatasetTemplateJson = (
  module: ReusableBusinessModuleSummary | undefined,
  datasets: DesignDatasetSummary[],
): string => {
  const keys = getModuleDatasetKeys(module);
  const defaultPreview = datasets.find((dataset) => dataset.id === module?.default_dataset_id)?.preview;

  let templateRows: Record<string, string>[] = [];

  if (Array.isArray(defaultPreview)) {
    templateRows = defaultPreview
      .map((row) => normalizePreviewRecord(row))
      .filter((row) => Object.keys(row).length > 0);
  } else if (defaultPreview && typeof defaultPreview === 'object') {
    templateRows = [normalizePreviewRecord(defaultPreview)];
  }

  if (!templateRows.length && keys.length > 0) {
    templateRows = [Object.fromEntries(keys.map((key) => [key, '']))];
  }

  if (!templateRows.length) {
    templateRows = [{ example_value: 'replace me' }];
  }

  return JSON.stringify(templateRows, null, 2);
};

const countDatasetPreviewRows = (preview: unknown): number => {
  if (Array.isArray(preview)) {
    return preview.length;
  }
  if (preview && typeof preview === 'object') {
    return Object.keys(preview as Record<string, unknown>).length > 0 ? 1 : 0;
  }
  if (preview === null || preview === undefined || preview === '') {
    return 0;
  }
  return 1;
};

const toPrettyJson = (value: unknown): string => JSON.stringify(value ?? [], null, 2);

const ReusableDesignComposer: React.FC<ReusableDesignComposerProps> = ({
  open,
  onOpenChange,
  selectedProject,
  selectedTestCase,
  onCompositionSaved,
}) => {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [businessModules, setBusinessModules] = useState<ReusableBusinessModuleSummary[]>([]);
  const [datasets, setDatasets] = useState<DesignDatasetSummary[]>([]);
  const [items, setItems] = useState<TestcaseCompositionItem[]>([]);
  const [compiledSteps, setCompiledSteps] = useState<CompiledDesignStep[]>([]);
  const [compositionId, setCompositionId] = useState<number | null>(null);

  const [promoteName, setPromoteName] = useState('');
  const [promoteDescription, setPromoteDescription] = useState('');
  const [parameterizeValues, setParameterizeValues] = useState(true);
  const [createSeedDataset, setCreateSeedDataset] = useState(true);

  const [datasetName, setDatasetName] = useState('');
  const [datasetDescription, setDatasetDescription] = useState('');
  const [datasetJson, setDatasetJson] = useState('[\n  {\n    "example_value": "replace me"\n  }\n]');
  const [datasetTemplateModuleId, setDatasetTemplateModuleId] = useState<number>(0);
  const [assetPanel, setAssetPanel] = useState<'modules' | 'datasets' | null>(null);
  const [editingModuleId, setEditingModuleId] = useState<number | null>(null);
  const [editingModuleName, setEditingModuleName] = useState('');
  const [editingModuleDescription, setEditingModuleDescription] = useState('');
  const [editingModuleDefaultDatasetId, setEditingModuleDefaultDatasetId] = useState<number | null>(null);
  const [editingDatasetId, setEditingDatasetId] = useState<number | null>(null);
  const [editingDatasetName, setEditingDatasetName] = useState('');
  const [editingDatasetDescription, setEditingDatasetDescription] = useState('');
  const [editingDatasetJson, setEditingDatasetJson] = useState('[\n  {\n    "example_value": "replace me"\n  }\n]');

  const projectId = selectedProject?.id;

  const moduleOptions = useMemo(
    () => businessModules.map((module) => ({ value: module.id, label: module.module_name })),
    [businessModules],
  );

  const selectedDatasetTemplateModule = useMemo(
    () => businessModules.find((module) => module.id === datasetTemplateModuleId) ?? null,
    [businessModules, datasetTemplateModuleId],
  );

  const datasetFieldKeys = useMemo(() => getModuleDatasetKeys(selectedDatasetTemplateModule), [selectedDatasetTemplateModule]);

  const resetModuleEditor = () => {
    setEditingModuleId(null);
    setEditingModuleName('');
    setEditingModuleDescription('');
    setEditingModuleDefaultDatasetId(null);
  };

  const resetDatasetEditor = () => {
    setEditingDatasetId(null);
    setEditingDatasetName('');
    setEditingDatasetDescription('');
    setEditingDatasetJson('[\n  {\n    "example_value": "replace me"\n  }\n]');
  };

  const handleToggleAssetPanel = (panel: 'modules' | 'datasets') => {
    setAssetPanel((current) => {
      const nextPanel = current === panel ? null : panel;
      if (nextPanel !== 'modules') {
        resetModuleEditor();
      }
      if (nextPanel !== 'datasets') {
        resetDatasetEditor();
      }
      return nextPanel;
    });
  };

  const loadDesignData = async () => {
    if (!selectedTestCase?.id) {
      return;
    }

    setLoading(true);
    try {
      const [moduleList, datasetList, composition] = await Promise.all([
        reusableDesignService.listBusinessModules(projectId, true),
        reusableDesignService.listDatasets(projectId),
        reusableDesignService.getTestcaseComposition(selectedTestCase.id),
      ]);

      setBusinessModules(moduleList);
      setDatasets(datasetList);
      setCompositionId(composition.composition?.id ?? null);
      setItems(composition.items?.length ? composition.items : []);
      setCompiledSteps(composition.compiled_steps || []);
      setPromoteName(`${selectedTestCase.name} Reusable Flow`);
      setPromoteDescription(`Reusable module promoted from ${selectedTestCase.name}`);

      const preferredModule =
        moduleList.find((module) => module.id === composition.items?.[0]?.business_module_id) ?? moduleList[0];
      if (preferredModule) {
        setDatasetTemplateModuleId(preferredModule.id);
        setDatasetJson(buildDatasetTemplateJson(preferredModule, datasetList));
      } else {
        setDatasetTemplateModuleId(0);
        setDatasetJson('[\n  {\n    "example_value": "replace me"\n  }\n]');
      }
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to load reusable design data',
        variant: 'destructive',
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && selectedTestCase?.id) {
      loadDesignData();
    }
  }, [open, selectedTestCase?.id, projectId]);

  useEffect(() => {
    if (editingModuleId && !businessModules.some((module) => module.id === editingModuleId)) {
      resetModuleEditor();
    }
  }, [businessModules, editingModuleId]);

  useEffect(() => {
    if (editingDatasetId && !datasets.some((dataset) => dataset.id === editingDatasetId)) {
      resetDatasetEditor();
    }
  }, [datasets, editingDatasetId]);

  const moveItem = (index: number, direction: -1 | 1) => {
    const nextIndex = index + direction;
    if (nextIndex < 0 || nextIndex >= items.length) {
      return;
    }
    const copy = [...items];
    [copy[index], copy[nextIndex]] = [copy[nextIndex], copy[index]];
    setItems(copy);
  };

  const updateItem = (index: number, patch: Partial<TestcaseCompositionItem>) => {
    setItems((current) =>
      current.map((item, currentIndex) => (currentIndex === index ? { ...item, ...patch } : item)),
    );
  };

  const handleDatasetTemplateModuleChange = (moduleId: number) => {
    setDatasetTemplateModuleId(moduleId);
  };

  const handleLoadDatasetTemplate = async (moduleId = datasetTemplateModuleId) => {
    if (!moduleId) {
      toast({
        title: 'Template Module',
        description: 'Select a reusable business module first',
        variant: 'destructive',
      });
      return;
    }

    try {
      let nextModule = businessModules.find((module) => module.id === moduleId);
      if (!nextModule || (!nextModule.steps?.length && !nextModule.default_dataset_id)) {
        const refreshedModules = await reusableDesignService.listBusinessModules(projectId, true);
        setBusinessModules(refreshedModules);
        nextModule = refreshedModules.find((module) => module.id === moduleId);
      }

      if (!nextModule) {
        toast({
          title: 'Template Module',
          description: 'Could not load the selected module template',
          variant: 'destructive',
        });
        return;
      }

      const templateJson = buildDatasetTemplateJson(nextModule, datasets);
      setDatasetTemplateModuleId(moduleId);
      setDatasetJson(templateJson);
      toast({
        title: 'Template Module',
        description: `Loaded dataset template from "${nextModule.module_name}"`,
      });
    } catch (error) {
      toast({
        title: 'Template Module',
        description: error instanceof Error ? error.message : 'Failed to load module template',
        variant: 'destructive',
      });
    }
  };

  const handleAddItem = () => {
    const defaultModuleId = businessModules[0]?.id ?? 0;
    const defaultDatasetId = businessModules[0]?.default_dataset_id ?? null;
    setItems((current) => [
      ...current,
      {
        ...createEmptyItem(),
        business_module_id: defaultModuleId,
        dataset_id: defaultDatasetId,
      },
    ]);
  };

  const normalizeCompositionItems = (sourceItems: TestcaseCompositionItem[]) =>
    sourceItems
      .filter((item) => item.business_module_id)
      .map((item) => ({
        business_module_id: Number(item.business_module_id),
        dataset_id: item.dataset_id ? Number(item.dataset_id) : null,
        binding_json: {
          row_index: Number(item.binding_json?.row_index ?? 0),
          overrides: item.binding_json?.overrides || {},
        },
      }));

  const persistComposition = async (
    nextItems: TestcaseCompositionItem[],
    {
      successTitle = 'Reusable Design Synced',
      successDescription,
      emptyDescription,
    }: {
      successTitle?: string;
      successDescription?: string;
      emptyDescription?: string;
    } = {},
  ) => {
    if (!selectedTestCase?.id) {
      return;
    }

    const normalizedItems = normalizeCompositionItems(nextItems);
    if (normalizedItems.length === 0 && !compositionId) {
      toast({
        title: 'Reusable Design',
        description: 'Add at least one business module before syncing',
        variant: 'destructive',
      });
      return;
    }

    setSaving(true);
    try {
      const response = await reusableDesignService.saveTestcaseComposition(selectedTestCase.id, normalizedItems);
      setCompositionId(response.composition?.id ?? compositionId);
      setItems(nextItems);
      setCompiledSteps(response.compiled_steps || []);
      toast({
        title: normalizedItems.length === 0 ? 'Composition Cleared' : successTitle,
        description:
          normalizedItems.length === 0
            ? emptyDescription || `Removed all reusable-design steps from ${selectedTestCase.name}.`
            : successDescription || `Compiled ${response.compiled_steps?.length || 0} steps back into ${selectedTestCase.name}`,
      });
      await onCompositionSaved?.();
      await loadDesignData();
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to save reusable design',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveComposition = async () => {
    await persistComposition(items);
  };

  const handleRemoveCompositionItem = async (index: number) => {
    const targetItem = items[index];
    const targetModuleName =
      targetItem.business_module_name ||
      businessModules.find((module) => module.id === targetItem.business_module_id)?.module_name ||
      'this module';
    const confirmed = window.confirm(
      `Remove "${targetModuleName}" from the composition for ${selectedTestCase?.name}? This updates only this testcase's compiled steps.`
    );
    if (!confirmed) {
      return;
    }

    const nextItems = items.filter((_, currentIndex) => currentIndex !== index);
    if (nextItems.length === 0 && !compositionId) {
      setItems(nextItems);
      setCompiledSteps([]);
      toast({
        title: 'Composition Updated',
        description: `"${targetModuleName}" was removed from the unsaved composition draft.`,
      });
      return;
    }
    await persistComposition(nextItems, {
      successDescription: `"${targetModuleName}" was removed from ${selectedTestCase?.name} and the testcase steps were resynced.`,
      emptyDescription: `Removed "${targetModuleName}" from ${selectedTestCase?.name}. There are no reusable modules left in this composition, so the composed steps were cleared.`,
    });
  };

  const handlePromoteCurrentTestcase = async () => {
    if (!selectedTestCase?.id) {
      return;
    }

    setSaving(true);
    try {
      const result = await reusableDesignService.promoteTestcaseToBusinessModule({
        testcase_id: selectedTestCase.id,
        module_name: promoteName,
        description: promoteDescription,
        parameterize_values: parameterizeValues,
        create_seed_dataset: createSeedDataset,
      });

      const newModuleId = result.business_module?.id;
      await loadDesignData();

      if (newModuleId) {
        handleDatasetTemplateModuleChange(newModuleId);
        setItems((current) => [
          ...current,
          {
            business_module_id: newModuleId,
            dataset_id: result.default_dataset?.id ?? result.business_module?.default_dataset_id ?? null,
            binding_json: { row_index: 0, overrides: {} },
          },
        ]);
      }

      toast({
        title: 'Business Module Created',
        description: `Promoted ${selectedTestCase.name} into reusable module "${result.business_module?.module_name}"`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to promote test case',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCreateDataset = async () => {
    if (!datasetName.trim()) {
      toast({
        title: 'Dataset Name',
        description: 'Enter a dataset name before creating the dataset',
        variant: 'destructive',
      });
      return;
    }

    let parsedJson: unknown;
    try {
      parsedJson = JSON.parse(datasetJson);
    } catch {
      toast({
        title: 'Dataset JSON',
        description: 'Enter valid JSON before creating the dataset',
        variant: 'destructive',
      });
      return;
    }

    if (!parsedJson || (typeof parsedJson !== 'object' && !Array.isArray(parsedJson))) {
      toast({
        title: 'Dataset JSON',
        description: 'Dataset data must be a JSON object or an array of JSON objects',
        variant: 'destructive',
      });
      return;
    }

    setSaving(true);
    try {
      const editorValue = datasetJson;
      const dataset = await reusableDesignService.createDataset({
        project_id: typeof projectId === 'number' ? projectId : null,
        dataset_name: datasetName,
        description: datasetDescription,
        data: parsedJson,
      });
      await loadDesignData();
      setDatasetName('');
      setDatasetDescription('');
      setDatasetJson(editorValue);
      toast({
        title: 'Dataset Created',
        description: `Created reusable dataset "${dataset.dataset_name}"`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to create dataset',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleAddManagedModuleToComposition = (moduleId: number) => {
    const nextModule = businessModules.find((module) => module.id === moduleId);
    if (!nextModule) {
      return;
    }

    setItems((current) => [
      ...current,
      {
        ...createEmptyItem(),
        business_module_id: nextModule.id,
        dataset_id: nextModule.default_dataset_id ?? null,
      },
    ]);

    toast({
      title: 'Module Added',
      description: `"${nextModule.module_name}" was added to the composition`,
    });
  };

  const handleEditModule = (module: ReusableBusinessModuleSummary) => {
    setAssetPanel('modules');
    setEditingModuleId(module.id);
    setEditingModuleName(module.module_name);
    setEditingModuleDescription(module.description || '');
    setEditingModuleDefaultDatasetId(module.default_dataset_id ?? null);
  };

  const handleSaveModuleEdit = async () => {
    if (!editingModuleId) {
      return;
    }

    const targetModule = businessModules.find((module) => module.id === editingModuleId);
    if (!targetModule?.steps?.length) {
      toast({
        title: 'Business Module',
        description: 'This module does not have editable step details loaded yet',
        variant: 'destructive',
      });
      return;
    }

    setSaving(true);
    try {
      const updated = await reusableDesignService.updateBusinessModule(editingModuleId, {
        project_id: targetModule.project_id ?? (typeof projectId === 'number' ? projectId : null),
        module_name: editingModuleName,
        description: editingModuleDescription,
        steps: targetModule.steps,
        status: targetModule.status,
        default_dataset_id: editingModuleDefaultDatasetId,
      });
      await loadDesignData();
      await onCompositionSaved?.();
      resetModuleEditor();
      toast({
        title: 'Business Module Updated',
        description: `Saved "${updated.module_name}"`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to update business module',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteModule = async (module: ReusableBusinessModuleSummary) => {
    const confirmed = window.confirm(
      `Delete business module "${module.module_name}" from reusable design? Reused testcase steps will be cleared from impacted testcases, but the original source testcase will be preserved.`
    );
    if (!confirmed) {
      return;
    }

    setSaving(true);
    try {
      const result = await reusableDesignService.deleteBusinessModule(module.id);
      await loadDesignData();
      await onCompositionSaved?.();
      if (editingModuleId === module.id) {
        resetModuleEditor();
      }
      toast({
        title: 'Business Module Deleted',
        description:
          result.preserved_source_testcases?.length
            ? `${result.business_module?.module_name || module.module_name} was removed. Reused testcase steps were cleared, and the original source testcase was preserved.`
            : `${result.business_module?.module_name || module.module_name} was removed and impacted testcase steps were resynced.`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to delete business module',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleEditDataset = (dataset: DesignDatasetSummary) => {
    setAssetPanel('datasets');
    setEditingDatasetId(dataset.id);
    setEditingDatasetName(dataset.dataset_name);
    setEditingDatasetDescription(dataset.description || '');
    setEditingDatasetJson(toPrettyJson(dataset.preview));
  };

  const handleSaveDatasetEdit = async () => {
    if (!editingDatasetId) {
      return;
    }
    if (!editingDatasetName.trim()) {
      toast({
        title: 'Dataset Name',
        description: 'Enter a dataset name before saving',
        variant: 'destructive',
      });
      return;
    }

    let parsedJson: unknown;
    try {
      parsedJson = JSON.parse(editingDatasetJson);
    } catch {
      toast({
        title: 'Dataset JSON',
        description: 'Enter valid JSON before saving the dataset',
        variant: 'destructive',
      });
      return;
    }

    if (!parsedJson || (typeof parsedJson !== 'object' && !Array.isArray(parsedJson))) {
      toast({
        title: 'Dataset JSON',
        description: 'Dataset data must be a JSON object or an array of JSON objects',
        variant: 'destructive',
      });
      return;
    }

    setSaving(true);
    try {
      const targetDataset = datasets.find((dataset) => dataset.id === editingDatasetId);
      const updated = await reusableDesignService.updateDataset(editingDatasetId, {
        project_id: targetDataset?.project_id ?? (typeof projectId === 'number' ? projectId : null),
        dataset_name: editingDatasetName,
        description: editingDatasetDescription,
        data: parsedJson,
      });
      await loadDesignData();
      await onCompositionSaved?.();
      resetDatasetEditor();
      toast({
        title: 'Dataset Updated',
        description: `Saved "${updated.dataset_name}"`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to update dataset',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteDataset = async (dataset: DesignDatasetSummary) => {
    const confirmed = window.confirm(
      `Delete dataset "${dataset.dataset_name}"? Any testcase compositions mapped to this dataset will be updated and their compiled steps will be resynced.`
    );
    if (!confirmed) {
      return;
    }

    setSaving(true);
    try {
      const result = await reusableDesignService.deleteDataset(dataset.id);
      await loadDesignData();
      await onCompositionSaved?.();
      if (editingDatasetId === dataset.id) {
        resetDatasetEditor();
      }
      toast({
        title: 'Dataset Deleted',
        description: `${result.dataset?.dataset_name || dataset.dataset_name} was removed. Any testcase compositions using it were updated and resynced.`,
      });
    } catch (error) {
      toast({
        title: 'Reusable Design',
        description: error instanceof Error ? error.message : 'Failed to delete dataset',
        variant: 'destructive',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-5xl max-h-[92vh] overflow-y-auto bg-white">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-gray-900">
            <Layers3 className="w-5 h-5 text-blue-600" />
            Reusable Design Composer
          </DialogTitle>
          <DialogDescription>
            Promote the current test case into reusable modules, bind datasets, and sync the compiled flow back into executable steps.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-6">
          <div className="flex items-center justify-between rounded-lg border border-blue-100 bg-blue-50 p-4">
            <div>
              <p className="text-sm text-blue-700">Current Test Case</p>
              <p className="text-lg font-semibold text-blue-950">{selectedTestCase?.name || 'No test case selected'}</p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="secondary">{businessModules.length} modules</Badge>
              <Badge variant="secondary">{datasets.length} datasets</Badge>
              <Button variant="outline" onClick={loadDesignData} disabled={loading}>
                <RefreshCw className="mr-2 h-4 w-4" />
                Refresh
              </Button>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-[1.2fr,0.8fr]">
            <div className="space-y-6">
              <Card className="border-gray-200">
                <CardHeader>
                  <CardTitle className="text-lg text-gray-900">Composition</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  {items.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-gray-300 p-6 text-center text-sm text-gray-600">
                      No business modules are bound yet. Promote this test case or add an existing reusable module.
                    </div>
                  ) : (
                    items.map((item, index) => (
                      <div key={`${item.business_module_id}-${index}`} className="rounded-lg border border-gray-200 p-4">
                        <div className="grid gap-3 md:grid-cols-[1fr,1fr,110px,auto]">
                          <div>
                            <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-gray-500">
                              Business Module
                            </label>
                            <select
                              className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900"
                              value={item.business_module_id || ''}
                              onChange={(event) => {
                                const nextModule = businessModules.find((module) => module.id === Number(event.target.value));
                                updateItem(index, {
                                  business_module_id: Number(event.target.value),
                                  dataset_id: nextModule?.default_dataset_id ?? null,
                                });
                              }}
                            >
                              <option value="">Select module</option>
                              {moduleOptions.map((option) => (
                                <option key={option.value} value={option.value}>
                                  {option.label}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div>
                            <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-gray-500">
                              Dataset
                            </label>
                            <select
                              className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900"
                              value={item.dataset_id ?? ''}
                              onChange={(event) =>
                                updateItem(index, {
                                  dataset_id: event.target.value ? Number(event.target.value) : null,
                                })
                              }
                            >
                              <option value="">Module default / none</option>
                              {datasets.map((dataset) => (
                                <option key={dataset.id} value={dataset.id}>
                                  {dataset.dataset_name}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div>
                            <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-gray-500">
                              Row Index
                            </label>
                            <Input
                              type="number"
                              min={0}
                              value={item.binding_json?.row_index ?? 0}
                              onChange={(event) =>
                                updateItem(index, {
                                  binding_json: {
                                    ...(item.binding_json || {}),
                                    row_index: Number(event.target.value || 0),
                                  },
                                })
                              }
                            />
                          </div>

                          <div className="flex items-end gap-2">
                            <Button variant="outline" size="icon" onClick={() => moveItem(index, -1)} disabled={index === 0}>
                              <ArrowUp className="h-4 w-4" />
                            </Button>
                            <Button
                              variant="outline"
                              size="icon"
                              onClick={() => moveItem(index, 1)}
                              disabled={index === items.length - 1}
                            >
                              <ArrowDown className="h-4 w-4" />
                            </Button>
                            <Button variant="outline" size="icon" onClick={() => handleRemoveCompositionItem(index)} disabled={saving}>
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </div>
                      </div>
                    ))
                  )}

                  <div className="flex flex-wrap gap-3">
                    <Button variant="outline" onClick={handleAddItem}>
                      <Plus className="mr-2 h-4 w-4" />
                      Add Module
                    </Button>
                    <Button onClick={handleSaveComposition} disabled={saving || loading}>
                      <Save className="mr-2 h-4 w-4" />
                      Sync To Executable Steps
                    </Button>
                  </div>
                </CardContent>
              </Card>

              <Card className="border-gray-200">
                <CardHeader>
                  <CardTitle className="text-lg text-gray-900">Manage Assets</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="rounded-lg border border-gray-200 p-4">
                    <div className="flex items-center justify-between gap-3">
                      <div>
                        <p className="font-medium text-gray-900">Business Modules</p>
                        <p className="text-xs text-gray-500">Open the module list below and manage it there.</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant="secondary">{businessModules.length}</Badge>
                        <Button
                          size="sm"
                          variant={assetPanel === 'modules' ? 'default' : 'outline'}
                          onClick={() => handleToggleAssetPanel('modules')}
                        >
                          {assetPanel === 'modules' ? 'Hide List' : 'Show List'}
                        </Button>
                      </div>
                    </div>
                  </div>

                  <div className="rounded-lg border border-gray-200 p-4">
                    <div className="flex items-center justify-between gap-3">
                      <div>
                        <p className="font-medium text-gray-900">Datasets</p>
                        <p className="text-xs text-gray-500">Open the dataset list below and manage it there.</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant="secondary">{datasets.length}</Badge>
                        <Button
                          size="sm"
                          variant={assetPanel === 'datasets' ? 'default' : 'outline'}
                          onClick={() => handleToggleAssetPanel('datasets')}
                        >
                          {assetPanel === 'datasets' ? 'Hide List' : 'Show List'}
                        </Button>
                      </div>
                    </div>
                  </div>

                  <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4">
                    {assetPanel === null ? (
                      <div className="text-sm text-slate-600">
                        Click `Show List` for `Business Modules` or `Datasets` to open the dropdown area here.
                      </div>
                    ) : null}

                    {assetPanel === 'modules' ? (
                      <div className="space-y-4">
                        <div className="flex items-center justify-between">
                          <div>
                            <p className="font-medium text-gray-900">Business Module List</p>
                            <p className="text-xs text-gray-500">Each module includes direct CRUD actions.</p>
                          </div>
                          <Badge variant="secondary">{businessModules.length}</Badge>
                        </div>

                        <div className="max-h-[320px] overflow-y-auto rounded-lg border border-gray-200 bg-white">
                          {businessModules.length === 0 ? (
                            <div className="p-4 text-sm text-gray-600">
                              No reusable business modules yet.
                            </div>
                          ) : (
                            <Table>
                              <TableHeader>
                                <TableRow>
                                  <TableHead>Module</TableHead>
                                  <TableHead>Source</TableHead>
                                  <TableHead>Version</TableHead>
                                  <TableHead>Steps</TableHead>
                                  <TableHead>Used In</TableHead>
                                  <TableHead>Default Dataset</TableHead>
                                  <TableHead className="text-right">Actions</TableHead>
                                </TableRow>
                              </TableHeader>
                              <TableBody>
                                {businessModules.map((module) => (
                                  <TableRow key={module.id}>
                                    <TableCell>
                                      <div className="min-w-0">
                                        <p className="font-medium text-gray-900">{module.module_name}</p>
                                        <p className="text-xs text-gray-500">{module.description || 'No description provided'}</p>
                                      </div>
                                    </TableCell>
                                    <TableCell>{module.source_testcase_name || 'Unknown source'}</TableCell>
                                    <TableCell>v{module.current_version}</TableCell>
                                    <TableCell>{module.step_count}</TableCell>
                                    <TableCell>{module.impacted_testcase_count} tests</TableCell>
                                    <TableCell>{module.default_dataset_name || 'None'}</TableCell>
                                    <TableCell className="text-right">
                                      <div className="flex justify-end gap-2">
                                        <Button size="sm" variant="outline" onClick={() => handleAddManagedModuleToComposition(module.id)}>
                                          Use
                                        </Button>
                                        <Button size="sm" variant="outline" onClick={() => handleEditModule(module)}>
                                          Edit
                                        </Button>
                                        <Button
                                          size="sm"
                                          variant="outline"
                                          className="border-red-200 text-red-600 hover:bg-red-50"
                                          onClick={() => handleDeleteModule(module)}
                                        >
                                          Delete
                                        </Button>
                                      </div>
                                    </TableCell>
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          )}
                        </div>

                        {editingModuleId ? (
                          <div className="space-y-3 rounded-lg border border-blue-100 bg-blue-50 p-4">
                            <p className="font-medium text-blue-950">Edit Business Module</p>
                            <Input value={editingModuleName} onChange={(event) => setEditingModuleName(event.target.value)} placeholder="Module name" />
                            <Textarea
                              value={editingModuleDescription}
                              onChange={(event) => setEditingModuleDescription(event.target.value)}
                              placeholder="Module description"
                              className="min-h-[96px]"
                            />
                            <div>
                              <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-gray-500">
                                Default Dataset
                              </label>
                              <select
                                className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900"
                                value={editingModuleDefaultDatasetId ?? ''}
                                onChange={(event) => setEditingModuleDefaultDatasetId(event.target.value ? Number(event.target.value) : null)}
                              >
                                <option value="">None</option>
                                {datasets.map((dataset) => (
                                  <option key={dataset.id} value={dataset.id}>
                                    {dataset.dataset_name}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <div className="flex flex-wrap gap-2">
                              <Button size="sm" onClick={handleSaveModuleEdit} disabled={saving}>
                                Save Module
                              </Button>
                              <Button size="sm" variant="outline" onClick={resetModuleEditor} disabled={saving}>
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <p className="text-xs text-gray-500">Click Edit on a module in the list to update it.</p>
                        )}
                      </div>
                    ) : null}

                    {assetPanel === 'datasets' ? (
                      <div className="space-y-4">
                        <div className="flex items-center justify-between">
                          <div>
                            <p className="font-medium text-gray-900">Dataset List</p>
                            <p className="text-xs text-gray-500">Each dataset includes direct CRUD actions.</p>
                          </div>
                          <Badge variant="secondary">{datasets.length}</Badge>
                        </div>

                        <div className="max-h-[320px] overflow-y-auto rounded-lg border border-gray-200 bg-white">
                          {datasets.length === 0 ? (
                            <div className="p-4 text-sm text-gray-600">
                              No reusable datasets yet.
                            </div>
                          ) : (
                            <Table>
                              <TableHeader>
                                <TableRow>
                                  <TableHead>Dataset</TableHead>
                                  <TableHead>Version</TableHead>
                                  <TableHead>Rows</TableHead>
                                  <TableHead>Used In</TableHead>
                                  <TableHead>Description</TableHead>
                                  <TableHead className="text-right">Actions</TableHead>
                                </TableRow>
                              </TableHeader>
                              <TableBody>
                                {datasets.map((dataset) => (
                                  <TableRow key={dataset.id}>
                                    <TableCell className="font-medium text-gray-900">{dataset.dataset_name}</TableCell>
                                    <TableCell>v{dataset.current_version}</TableCell>
                                    <TableCell>{countDatasetPreviewRows(dataset.preview)}</TableCell>
                                    <TableCell>{dataset.impacted_testcase_count} tests</TableCell>
                                    <TableCell>
                                      <span className="text-xs text-gray-600">{dataset.description || 'No description provided'}</span>
                                    </TableCell>
                                    <TableCell className="text-right">
                                      <div className="flex justify-end gap-2">
                                        <Button size="sm" variant="outline" onClick={() => handleEditDataset(dataset)}>
                                          Edit
                                        </Button>
                                        <Button
                                          size="sm"
                                          variant="outline"
                                          className="border-red-200 text-red-600 hover:bg-red-50"
                                          onClick={() => handleDeleteDataset(dataset)}
                                        >
                                          Delete
                                        </Button>
                                      </div>
                                    </TableCell>
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          )}
                        </div>

                        {editingDatasetId ? (
                          <div className="space-y-3 rounded-lg border border-amber-100 bg-amber-50 p-4">
                            <p className="font-medium text-amber-950">Edit Dataset</p>
                            <Input value={editingDatasetName} onChange={(event) => setEditingDatasetName(event.target.value)} placeholder="Dataset name" />
                            <Input
                              value={editingDatasetDescription}
                              onChange={(event) => setEditingDatasetDescription(event.target.value)}
                              placeholder="Dataset description"
                            />
                            <Textarea
                              value={editingDatasetJson}
                              onChange={(event) => setEditingDatasetJson(event.target.value)}
                              className="min-h-[200px] font-mono text-xs"
                            />
                            <div className="flex flex-wrap gap-2">
                              <Button size="sm" onClick={handleSaveDatasetEdit} disabled={saving}>
                                Save Dataset
                              </Button>
                              <Button size="sm" variant="outline" onClick={resetDatasetEditor} disabled={saving}>
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <p className="text-xs text-gray-500">Click Edit on a dataset in the list to update it.</p>
                        )}
                      </div>
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            </div>

            <div className="space-y-6">
              <Card className="border-gray-200">
                <CardHeader>
                  <CardTitle className="text-lg text-gray-900">Promote Current Raw Steps</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <Input value={promoteName} onChange={(event) => setPromoteName(event.target.value)} placeholder="Reusable module name" />
                  <Textarea
                    value={promoteDescription}
                    onChange={(event) => setPromoteDescription(event.target.value)}
                    placeholder="What this business module does"
                    className="min-h-[96px]"
                  />
                  <label className="flex items-center gap-2 text-sm text-gray-700">
                    <input type="checkbox" checked={parameterizeValues} onChange={(event) => setParameterizeValues(event.target.checked)} />
                    Parameterize populated step values
                  </label>
                  <label className="flex items-center gap-2 text-sm text-gray-700">
                    <input type="checkbox" checked={createSeedDataset} onChange={(event) => setCreateSeedDataset(event.target.checked)} />
                    Create a seed dataset from the current values
                  </label>
                  <Button className="w-full" onClick={handlePromoteCurrentTestcase} disabled={saving || !selectedTestCase?.id}>
                    Promote Test Case
                  </Button>
                </CardContent>
              </Card>

              <Card className="border-gray-200">
                <CardHeader>
                  <CardTitle className="text-lg text-gray-900">Create Dataset</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <Input value={datasetName} onChange={(event) => setDatasetName(event.target.value)} placeholder="Dataset name" />
                  <Input
                    value={datasetDescription}
                    onChange={(event) => setDatasetDescription(event.target.value)}
                    placeholder="Dataset description"
                  />
                  <div>
                    <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-gray-500">
                      Template Module
                    </label>
                    <select
                      className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900"
                      value={datasetTemplateModuleId || ''}
                      onChange={(event) => handleDatasetTemplateModuleChange(Number(event.target.value || 0))}
                    >
                      <option value="">Select module</option>
                      {moduleOptions.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-xs text-slate-600">
                        Paste one object or an array of objects. Each object becomes one dataset row for execution.
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          void handleLoadDatasetTemplate();
                        }}
                        disabled={!datasetTemplateModuleId}
                      >
                        Load Module Template
                      </Button>
                    </div>
                    {datasetFieldKeys.length > 0 ? (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {datasetFieldKeys.map((key) => (
                          <Badge key={key} variant="secondary">
                            {key}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                    <Textarea
                      value={datasetJson}
                      onChange={(event) => setDatasetJson(event.target.value)}
                      className="mt-3 min-h-[220px] font-mono text-xs"
                    />
                  </div>
                  <Button className="w-full" variant="outline" onClick={handleCreateDataset} disabled={saving}>
                    Create Dataset
                  </Button>
                </CardContent>
              </Card>
            </div>
          </div>

          <Card className="border-gray-200">
            <CardHeader>
              <CardTitle className="text-lg text-gray-900">Compiled Preview</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {compiledSteps.length === 0 ? (
                <p className="text-sm text-gray-600">No compiled steps yet. Save the composition to generate the execution-ready flow.</p>
              ) : (
                compiledSteps.slice(0, 20).map((step) => (
                  <div key={step.id} className="rounded-lg border border-gray-200 p-3">
                    <div className="flex items-center justify-between gap-3">
                      <div>
                        <p className="font-medium text-gray-900">
                          {step.step_no}. {step.test_step_description}
                        </p>
                        <p className="text-sm text-gray-600">
                          {step.business_module_name} · {step.page || 'No page'} · {step.element_name || 'No object'}
                        </p>
                      </div>
                      <Badge variant="secondary">{step.action_type}</Badge>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default ReusableDesignComposer;
