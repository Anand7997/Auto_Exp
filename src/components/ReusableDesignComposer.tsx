import React, { useEffect, useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useToast } from '@/hooks/use-toast';
import { AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, ChevronDown, Clock, Database, Eye, FileSpreadsheet, GitMerge, Layers3, Plus, RefreshCw, Save, Sparkles, Trash2, Upload, Zap } from 'lucide-react';
import {
  AssetVersionRecord,
  CompiledDesignStep,
  DatasetPreviewResult,
  DesignDatasetSummary,
  ExcelFileSummary,
  ExcelSheetSummary,
  ImpactSyncResult,
  ReusableBusinessModuleSummary,
  StaleLocator,
  TestcaseCompositionItem,
  VersionDiffResult,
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

const normalizeDatasetKey = (value: string, fallback: string): string => {
  const normalized = value
    .trim()
    .replace(/\.\d+$/, '')
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/[^a-zA-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .toLowerCase();

  return normalized || fallback;
};

const formatFileSize = (bytes?: number): string => {
  const size = Number(bytes || 0);
  if (!size) {
    return '0 KB';
  }
  const units = ['Bytes', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(size) / Math.log(1024)), units.length - 1);
  return `${(size / Math.pow(1024, index)).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
};

const excelParseToDatasetRows = (
  headers: string[],
  values: Array<Record<string, string>>,
  totalRows: number,
  fieldKeys: string[] = [],
): Record<string, string>[] => {
  const rowKeys = new Set<string>();
  values.forEach((column) => {
    Object.keys(column || {}).forEach((key) => rowKeys.add(key));
  });

  const orderedRowKeys = Array.from(rowKeys).sort((left, right) => {
    const leftNumber = Number(left.replace(/\D/g, '')) || 0;
    const rightNumber = Number(right.replace(/\D/g, '')) || 0;
    return leftNumber - rightNumber;
  });

  const datasetRows: Record<string, string>[] = [];

  const sourceFieldKeys = fieldKeys.length > 0
    ? fieldKeys
    : orderedRowKeys.map((stepKey, index) => stepKey || `step_${index + 1}`);
  const usedKeys = new Set<string>();
  const normalizedFieldKeys = sourceFieldKeys.map((fieldKey, index) => {
    const baseKey = normalizeDatasetKey(fieldKey, `step_${index + 1}`);
    let key = baseKey;
    let suffix = 2;
    while (usedKeys.has(key)) {
      key = `${baseKey}_${suffix}`;
      suffix += 1;
    }
    usedKeys.add(key);
    return key;
  });

  values.forEach((column) => {
    const row: Record<string, string> = {};
    normalizedFieldKeys.forEach((fieldKey, fieldIndex) => {
      const stepKey = orderedRowKeys[fieldIndex] || `step_${fieldIndex + 1}`;
      row[fieldKey] = column?.[stepKey] ?? '';
    });

    if (Object.values(row).some((value) => String(value).trim() !== '')) {
      datasetRows.push(row);
    }
  });

  return datasetRows;
};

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

  // --- Phase 2: Governance state ---
  const [governancePanel, setGovernancePanel] = useState<'impact' | 'stale' | 'history' | null>(null);
  const [impactAsset, setImpactAsset] = useState<{ type: string; id: number } | null>(null);
  const [impactTestcases, setImpactTestcases] = useState<Array<{ id: number; name: string; testcase_id: string; project_name: string; module_name: string }>>([]);
  const [loadingImpact, setLoadingImpact] = useState(false);
  const [syncingImpact, setSyncingImpact] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<ImpactSyncResult | null>(null);
  const [staleLocators, setStaleLocators] = useState<StaleLocator[]>([]);
  const [loadingStale, setLoadingStale] = useState(false);
  const [versionHistoryAsset, setVersionHistoryAsset] = useState<{ type: string; id: number; name: string } | null>(null);
  const [versionHistory, setVersionHistory] = useState<AssetVersionRecord[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [versionDiff, setVersionDiff] = useState<VersionDiffResult | null>(null);
  const [diffFromVersion, setDiffFromVersion] = useState<number | null>(null);
  const [diffToVersion, setDiffToVersion] = useState<number | null>(null);
  const [restoringVersion, setRestoringVersion] = useState(false);
  const [datasetPreview, setDatasetPreview] = useState<DatasetPreviewResult | null>(null);
  const [previewingDatasetId, setPreviewingDatasetId] = useState<number | null>(null);
  const [transitioningModuleId, setTransitioningModuleId] = useState<number | null>(null);

  const [promoteName, setPromoteName] = useState('');
  const [promoteDescription, setPromoteDescription] = useState('');
  const [parameterizeValues, setParameterizeValues] = useState(true);
  const [createSeedDataset, setCreateSeedDataset] = useState(true);

  const [datasetName, setDatasetName] = useState('');
  const [datasetDescription, setDatasetDescription] = useState('');
  const [datasetJson, setDatasetJson] = useState('[\n  {\n    "example_value": "replace me"\n  }\n]');
  const [datasetSource, setDatasetSource] = useState<'json' | 'excel'>('json');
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
  const [excelFiles, setExcelFiles] = useState<ExcelFileSummary[]>([]);
  const [excelSheets, setExcelSheets] = useState<ExcelSheetSummary[]>([]);
  const [selectedExcelFileId, setSelectedExcelFileId] = useState<number | null>(null);
  const [selectedExcelSheetName, setSelectedExcelSheetName] = useState('');
  const [excelPreviewRows, setExcelPreviewRows] = useState<Record<string, string>[]>([]);
  const [excelPreviewHeaders, setExcelPreviewHeaders] = useState<string[]>([]);
  const [loadingExcelFiles, setLoadingExcelFiles] = useState(false);
  const [loadingExcelSheets, setLoadingExcelSheets] = useState(false);
  const [uploadingExcel, setUploadingExcel] = useState(false);
  const [parsingExcel, setParsingExcel] = useState(false);
  const [excelInputKey, setExcelInputKey] = useState(0);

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

  const selectedExcelFile = useMemo(
    () => excelFiles.find((file) => file.id === selectedExcelFileId) ?? null,
    [excelFiles, selectedExcelFileId],
  );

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

  const loadExcelFiles = async () => {
    setLoadingExcelFiles(true);
    try {
      const files = await reusableDesignService.listExcelFiles();
      setExcelFiles(files);
      if (!selectedExcelFileId && files.length > 0) {
        setSelectedExcelFileId(files[0].id);
      }
    } catch (error) {
      toast({
        title: 'Excel Library',
        description: error instanceof Error ? error.message : 'Failed to load Excel files',
        variant: 'destructive',
      });
    } finally {
      setLoadingExcelFiles(false);
    }
  };

  useEffect(() => {
    if (open && datasetSource === 'excel') {
      void loadExcelFiles();
    }
  }, [open, datasetSource]);

  useEffect(() => {
    if (!selectedExcelFileId || datasetSource !== 'excel') {
      setExcelSheets([]);
      setSelectedExcelSheetName('');
      return;
    }

    const loadSheets = async () => {
      setLoadingExcelSheets(true);
      setExcelPreviewRows([]);
      setExcelPreviewHeaders([]);
      try {
        const sheets = await reusableDesignService.listExcelSheets(selectedExcelFileId);
        setExcelSheets(sheets);
        setSelectedExcelSheetName((current) => {
          if (current && sheets.some((sheet) => sheet.name === current)) {
            return current;
          }
          return sheets[0]?.name || '';
        });
      } catch (error) {
        toast({
          title: 'Excel Sheets',
          description: error instanceof Error ? error.message : 'Failed to load Excel sheets',
          variant: 'destructive',
        });
      } finally {
        setLoadingExcelSheets(false);
      }
    };

    void loadSheets();
  }, [selectedExcelFileId, datasetSource]);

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

  const handleExcelUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }

    const extension = file.name.split('.').pop()?.toLowerCase();
    if (!['xlsx', 'xls'].includes(extension || '')) {
      toast({
        title: 'Excel Upload',
        description: 'Upload an .xlsx or .xls file',
        variant: 'destructive',
      });
      setExcelInputKey((current) => current + 1);
      return;
    }

    setUploadingExcel(true);
    try {
      const uploaded = await reusableDesignService.uploadExcelFile(file);
      await loadExcelFiles();
      setSelectedExcelFileId(uploaded.id);
      setDatasetSource('excel');
      setDatasetName((current) => current || `${file.name.replace(/\.[^.]+$/, '')} Dataset`);
      setDatasetDescription((current) => current || `Imported from ${file.name}`);
      toast({
        title: 'Excel Uploaded',
        description: `${file.name} is ready for sheet selection`,
      });
    } catch (error) {
      toast({
        title: 'Excel Upload',
        description: error instanceof Error ? error.message : 'Failed to upload Excel file',
        variant: 'destructive',
      });
    } finally {
      setUploadingExcel(false);
      setExcelInputKey((current) => current + 1);
    }
  };

  const handlePreviewExcelSheet = async () => {
    if (!selectedExcelFileId || !selectedExcelSheetName) {
      toast({
        title: 'Excel Sheet',
        description: 'Select a workbook and sheet first',
        variant: 'destructive',
      });
      return;
    }

    setParsingExcel(true);
    try {
      const parsed = await reusableDesignService.parseExcelFile(selectedExcelFileId, selectedExcelSheetName);
      const rows = excelParseToDatasetRows(
        parsed.headers || [],
        parsed.values || [],
        parsed.total_rows || 0,
        datasetFieldKeys,
      );
      const headers = Object.keys(rows[0] || {});

      if (!rows.length || !headers.length) {
        throw new Error('No usable rows found in the selected sheet');
      }

      setExcelPreviewRows(rows);
      setExcelPreviewHeaders(headers);
      setDatasetJson(JSON.stringify(rows, null, 2));
      setDatasetName((current) => current || `${parsed.sheet_name || selectedExcelSheetName} Dataset`);
      setDatasetDescription((current) => {
        if (current) {
          return current;
        }
        return `Imported from ${parsed.file_name || selectedExcelFile?.original_name || 'Excel'} / ${parsed.sheet_name || selectedExcelSheetName}`;
      });
      toast({
        title: 'Sheet Converted',
        description: `${rows.length} dataset${rows.length !== 1 ? 's' : ''} are now staged in JSON`,
      });
    } catch (error) {
      toast({
        title: 'Excel Preview',
        description: error instanceof Error ? error.message : 'Failed to parse selected sheet',
        variant: 'destructive',
      });
    } finally {
      setParsingExcel(false);
    }
  };

  const handleImportExcelPreview = () => {
    if (!excelPreviewRows.length) {
      void handlePreviewExcelSheet();
      return;
    }

    setDatasetJson(JSON.stringify(excelPreviewRows, null, 2));
    setDatasetSource('json');
    toast({
      title: 'Dataset Ready',
      description: 'Excel rows are now in the reusable dataset editor',
    });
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
    if (nextModule.status === 'deprecated') {
      toast({
        title: 'Module Deprecated',
        description: `"${nextModule.module_name}" is deprecated and cannot be added to new compositions.`,
        variant: 'destructive',
      });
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

  const handlePreviewDataset = async (dataset: DesignDatasetSummary) => {
    setPreviewingDatasetId(dataset.id);
    try {
      const preview = await reusableDesignService.previewDatasetExecution(dataset.id, 0);
      setDatasetPreview(preview);
    } catch (error) {
      toast({
        title: 'Dataset Preview',
        description: error instanceof Error ? error.message : 'Failed to preview dataset',
        variant: 'destructive',
      });
    } finally {
      setPreviewingDatasetId(null);
    }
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

  // --- Phase 2: Governance handlers ---

  const handleTransitionModuleStatus = async (moduleId: number, newStatus: string) => {
    setTransitioningModuleId(moduleId);
    try {
      await reusableDesignService.transitionModuleStatus(moduleId, newStatus);
      await loadDesignData();
      toast({ title: 'Module Status Updated', description: `Module transitioned to "${newStatus}"` });
    } catch (error) {
      toast({
        title: 'Status Transition',
        description: error instanceof Error ? error.message : 'Failed to transition module status',
        variant: 'destructive',
      });
    } finally {
      setTransitioningModuleId(null);
    }
  };

  const handleLoadImpact = async (assetType: string, assetId: number) => {
    setImpactAsset({ type: assetType, id: assetId });
    setLoadingImpact(true);
    setImpactTestcases([]);
    setLastSyncResult(null);
    try {
      const result = await reusableDesignService.getImpact({
        asset_type: assetType as 'business_module' | 'dataset' | 'governed_object',
        asset_id: assetId,
      });
      setImpactTestcases(result.impacted_testcases || []);
    } catch (error) {
      toast({
        title: 'Impact Analysis',
        description: error instanceof Error ? error.message : 'Failed to load impact data',
        variant: 'destructive',
      });
    } finally {
      setLoadingImpact(false);
    }
  };

  const handleSyncImpact = async (assetType: string, assetId: number, testcaseIds?: number[]) => {
    setSyncingImpact(true);
    try {
      const result = await reusableDesignService.applyImpactSync(assetType, assetId, testcaseIds);
      setLastSyncResult(result);
      await loadDesignData();
      toast({
        title: 'Impact Sync Complete',
        description: `${result.synced_count} test(s) recompiled from reusable modules`,
      });
    } catch (error) {
      toast({
        title: 'Impact Sync',
        description: error instanceof Error ? error.message : 'Failed to sync impacted tests',
        variant: 'destructive',
      });
    } finally {
      setSyncingImpact(false);
    }
  };

  const handleLoadStaleLocators = async () => {
    setLoadingStale(true);
    setStaleLocators([]);
    try {
      const stale = await reusableDesignService.getStaleLocators();
      setStaleLocators(stale);
      if (!stale.length) {
        toast({ title: 'Stale Locators', description: 'No stale locators found.' });
      }
    } catch (error) {
      toast({
        title: 'Stale Locators',
        description: error instanceof Error ? error.message : 'Failed to scan locators',
        variant: 'destructive',
      });
    } finally {
      setLoadingStale(false);
    }
  };

  const handleLoadVersionHistory = async (assetType: string, assetId: number, assetName: string) => {
    setVersionHistoryAsset({ type: assetType, id: assetId, name: assetName });
    setLoadingVersions(true);
    setVersionHistory([]);
    setVersionDiff(null);
    setDiffFromVersion(null);
    setDiffToVersion(null);
    try {
      const versions = await reusableDesignService.getVersionHistory(assetType, assetId);
      setVersionHistory(versions);
    } catch (error) {
      toast({
        title: 'Version History',
        description: error instanceof Error ? error.message : 'Failed to load version history',
        variant: 'destructive',
      });
    } finally {
      setLoadingVersions(false);
    }
  };

  const handleGetVersionDiff = async (fromVersion: number, toVersion: number) => {
    if (!versionHistoryAsset) return;
    try {
      const diff = await reusableDesignService.getVersionDiff(
        versionHistoryAsset.type,
        versionHistoryAsset.id,
        fromVersion,
        toVersion,
      );
      setVersionDiff(diff);
    } catch (error) {
      toast({
        title: 'Version Diff',
        description: error instanceof Error ? error.message : 'Failed to compute version diff',
        variant: 'destructive',
      });
    }
  };

  const handleRestoreVersion = async (targetVersion: number) => {
    if (!versionHistoryAsset) return;
    const confirmed = window.confirm(
      `Restore "${versionHistoryAsset.name}" to version ${targetVersion}? The current state will be saved as a new version.`,
    );
    if (!confirmed) return;
    setRestoringVersion(true);
    try {
      await reusableDesignService.restoreVersion(
        versionHistoryAsset.type,
        versionHistoryAsset.id,
        targetVersion,
      );
      await loadDesignData();
      await handleLoadVersionHistory(versionHistoryAsset.type, versionHistoryAsset.id, versionHistoryAsset.name);
      toast({ title: 'Version Restored', description: `Restored to version ${targetVersion}` });
    } catch (error) {
      toast({
        title: 'Version Restore',
        description: error instanceof Error ? error.message : 'Failed to restore version',
        variant: 'destructive',
      });
    } finally {
      setRestoringVersion(false);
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
                        <details className="mt-2">
                          <summary className="cursor-pointer select-none text-xs text-gray-500 hover:text-gray-700">
                            Environment overrides
                            {item.binding_json?.overrides && Object.keys(item.binding_json.overrides).length > 0
                              ? ` (${Object.keys(item.binding_json.overrides).length} active)`
                              : ' (optional)'}
                          </summary>
                          <Textarea
                            className="mt-2 min-h-[80px] font-mono text-xs"
                            placeholder={'{"url": "https://staging.example.com"}'}
                            defaultValue={JSON.stringify(item.binding_json?.overrides || {}, null, 2)}
                            onBlur={(event) => {
                              try {
                                const overrides = JSON.parse(event.target.value);
                                if (typeof overrides === 'object' && !Array.isArray(overrides)) {
                                  updateItem(index, {
                                    binding_json: { ...(item.binding_json || {}), overrides },
                                  });
                                }
                              } catch {
                                // ignore JSON parse errors while typing
                              }
                            }}
                          />
                        </details>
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
                                  <TableHead>Status</TableHead>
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
                                    <TableCell>
                                      <Badge
                                        variant="secondary"
                                        className={
                                          module.status === 'active'
                                            ? 'bg-green-100 text-green-800'
                                            : module.status === 'deprecated'
                                              ? 'bg-red-100 text-red-700'
                                              : 'bg-gray-100 text-gray-700'
                                        }
                                      >
                                        {module.status || 'draft'}
                                      </Badge>
                                    </TableCell>
                                    <TableCell>{module.source_testcase_name || 'Unknown source'}</TableCell>
                                    <TableCell>v{module.current_version}</TableCell>
                                    <TableCell>{module.step_count}</TableCell>
                                    <TableCell>{module.impacted_testcase_count} tests</TableCell>
                                    <TableCell>{module.default_dataset_name || 'None'}</TableCell>
                                    <TableCell className="text-right">
                                      <div className="flex justify-end gap-1 flex-wrap">
                                        <Button
                                          size="sm"
                                          variant="outline"
                                          disabled={module.status === 'deprecated'}
                                          title={module.status === 'deprecated' ? 'Deprecated modules cannot be added to new compositions' : 'Use this module'}
                                          onClick={() => handleAddManagedModuleToComposition(module.id)}
                                        >
                                          Use
                                        </Button>
                                        <Button size="sm" variant="outline" onClick={() => handleEditModule(module)}>
                                          Edit
                                        </Button>
                                        {module.status === 'draft' || module.status === 'rejected' || module.status === 'deprecated' ? (
                                          <Button
                                            size="sm"
                                            variant="outline"
                                            className="border-blue-200 text-blue-700 hover:bg-blue-50"
                                            disabled={transitioningModuleId === module.id}
                                            onClick={() => void handleTransitionModuleStatus(module.id, 'review_requested')}
                                          >
                                            Review
                                          </Button>
                                        ) : null}
                                        {module.status !== 'active' ? (
                                          <Button
                                            size="sm"
                                            variant="outline"
                                            className="border-green-200 text-green-700 hover:bg-green-50"
                                            disabled={transitioningModuleId === module.id}
                                            onClick={() => void handleTransitionModuleStatus(module.id, 'active')}
                                          >
                                            Activate
                                          </Button>
                                        ) : null}
                                        {module.status === 'review_requested' ? (
                                          <Button
                                            size="sm"
                                            variant="outline"
                                            className="border-red-200 text-red-700 hover:bg-red-50"
                                            disabled={transitioningModuleId === module.id}
                                            onClick={() => void handleTransitionModuleStatus(module.id, 'rejected')}
                                          >
                                            Reject
                                          </Button>
                                        ) : null}
                                        {module.status !== 'deprecated' ? (
                                          <Button
                                            size="sm"
                                            variant="outline"
                                            className="border-amber-200 text-amber-700 hover:bg-amber-50"
                                            disabled={transitioningModuleId === module.id}
                                            onClick={() => void handleTransitionModuleStatus(module.id, 'deprecated')}
                                          >
                                            Deprecate
                                          </Button>
                                        ) : null}
                                        <Button
                                          size="sm"
                                          variant="outline"
                                          className="border-blue-200 text-blue-600 hover:bg-blue-50"
                                          title="Version history"
                                          onClick={() => {
                                            setGovernancePanel('history');
                                            void handleLoadVersionHistory('business_module', module.id, module.module_name);
                                          }}
                                        >
                                          <Clock className="h-3 w-3" />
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
                                        <Button
                                          size="sm"
                                          variant="outline"
                                          disabled={previewingDatasetId === dataset.id}
                                          onClick={() => void handlePreviewDataset(dataset)}
                                        >
                                          Preview
                                        </Button>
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

                        {datasetPreview ? (
                          <div className="rounded-lg border border-emerald-100 bg-emerald-50 p-3">
                            <div className="mb-2 flex items-center justify-between gap-2">
                              <div>
                                <p className="font-medium text-emerald-950">{datasetPreview.dataset_name}</p>
                                <p className="text-xs text-emerald-700">
                                  {datasetPreview.total_rows} row(s), showing row {datasetPreview.selected_row_index + 1}
                                </p>
                              </div>
                              <Badge variant="secondary">{datasetPreview.field_names.length} fields</Badge>
                            </div>
                            <pre className="max-h-40 overflow-auto rounded border border-emerald-100 bg-white p-2 text-xs text-gray-800">
                              {JSON.stringify(datasetPreview.resolved_record, null, 2)}
                            </pre>
                          </div>
                        ) : null}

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
                  <CardTitle className="flex items-center gap-2 text-lg text-gray-900">
                    <Database className="h-5 w-5 text-blue-600" />
                    Dataset Studio
                  </CardTitle>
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

                  <div className="grid grid-cols-2 overflow-hidden rounded-lg border border-gray-200 bg-gray-50 p-1">
                    <button
                      type="button"
                      className={`flex items-center justify-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                        datasetSource === 'json' ? 'bg-white text-blue-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'
                      }`}
                      onClick={() => setDatasetSource('json')}
                    >
                      <Sparkles className="h-4 w-4" />
                      JSON
                    </button>
                    <button
                      type="button"
                      className={`flex items-center justify-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                        datasetSource === 'excel' ? 'bg-white text-emerald-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'
                      }`}
                      onClick={() => setDatasetSource('excel')}
                    >
                      <FileSpreadsheet className="h-4 w-4" />
                      Excel
                    </button>
                  </div>

                  {datasetSource === 'excel' ? (
                    <div className="space-y-3 rounded-lg border border-emerald-200 bg-gradient-to-br from-emerald-50 to-cyan-50 p-3">
                      <div className="relative">
                        <Input
                          key={excelInputKey}
                          id="reusable-excel-upload"
                          type="file"
                          accept=".xlsx,.xls"
                          className="hidden"
                          onChange={handleExcelUpload}
                          disabled={uploadingExcel}
                        />
                        <label
                          htmlFor="reusable-excel-upload"
                          className="flex min-h-24 cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-emerald-300 bg-white/70 px-4 py-5 text-center transition-colors hover:border-emerald-500 hover:bg-white"
                        >
                          {uploadingExcel ? (
                            <>
                              <RefreshCw className="mb-2 h-6 w-6 animate-spin text-emerald-600" />
                              <span className="text-sm font-medium text-emerald-900">Uploading workbook...</span>
                            </>
                          ) : (
                            <>
                              <Upload className="mb-2 h-6 w-6 text-emerald-600" />
                              <span className="text-sm font-medium text-emerald-950">Upload Excel workbook</span>
                              <span className="mt-1 text-xs text-emerald-700">Then choose the exact sheet to convert into reusable JSON</span>
                            </>
                          )}
                        </label>
                      </div>

                      <div className="grid gap-3">
                        <div>
                          <div className="mb-1 flex items-center justify-between">
                            <label className="text-xs font-medium uppercase tracking-wide text-emerald-900">Workbook</label>
                            <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => void loadExcelFiles()}>
                              <RefreshCw className={`mr-1 h-3 w-3 ${loadingExcelFiles ? 'animate-spin' : ''}`} />
                              Refresh
                            </Button>
                          </div>
                          <select
                            className="w-full rounded-md border border-emerald-200 bg-white px-3 py-2 text-sm text-gray-900"
                            value={selectedExcelFileId ?? ''}
                            onChange={(event) => setSelectedExcelFileId(event.target.value ? Number(event.target.value) : null)}
                            disabled={loadingExcelFiles || excelFiles.length === 0}
                          >
                            <option value="">{loadingExcelFiles ? 'Loading workbooks...' : 'Select workbook'}</option>
                            {excelFiles.map((file) => (
                              <option key={file.id} value={file.id}>
                                {file.original_name} ({formatFileSize(file.file_size)})
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label className="mb-1 block text-xs font-medium uppercase tracking-wide text-emerald-900">
                            Sheet
                          </label>
                          <select
                            className="w-full rounded-md border border-emerald-200 bg-white px-3 py-2 text-sm text-gray-900"
                            value={selectedExcelSheetName}
                            onChange={(event) => {
                              setSelectedExcelSheetName(event.target.value);
                              setExcelPreviewRows([]);
                              setExcelPreviewHeaders([]);
                            }}
                            disabled={!selectedExcelFileId || loadingExcelSheets || excelSheets.length === 0}
                          >
                            <option value="">{loadingExcelSheets ? 'Reading sheets...' : 'Select sheet'}</option>
                            {excelSheets.map((sheet) => (
                              <option key={sheet.name} value={sheet.name}>
                                {sheet.name} ({sheet.row_count} rows)
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>

                      {excelSheets.length > 0 ? (
                        <div className="flex flex-wrap gap-2">
                          {excelSheets.map((sheet) => (
                            <button
                              key={sheet.name}
                              type="button"
                              className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                                selectedExcelSheetName === sheet.name
                                  ? 'border-emerald-500 bg-emerald-600 text-white'
                                  : 'border-emerald-200 bg-white/80 text-emerald-800 hover:border-emerald-400'
                              }`}
                              onClick={() => {
                                setSelectedExcelSheetName(sheet.name);
                                setExcelPreviewRows([]);
                                setExcelPreviewHeaders([]);
                              }}
                            >
                              {sheet.name} - {sheet.row_count}
                            </button>
                          ))}
                        </div>
                      ) : null}

                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          className="bg-emerald-600 text-white hover:bg-emerald-700"
                          onClick={handlePreviewExcelSheet}
                          disabled={!selectedExcelFileId || !selectedExcelSheetName || parsingExcel}
                        >
                          {parsingExcel ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <FileSpreadsheet className="mr-2 h-4 w-4" />}
                          Preview Sheet
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={handleImportExcelPreview}
                          disabled={parsingExcel || (!excelPreviewRows.length && (!selectedExcelFileId || !selectedExcelSheetName))}
                        >
                          <CheckCircle2 className="mr-2 h-4 w-4" />
                          Use As JSON Dataset
                        </Button>
                      </div>

                      {excelPreviewRows.length > 0 ? (
                        <div className="overflow-hidden rounded-lg border border-emerald-200 bg-white">
                          <div className="flex items-center justify-between border-b border-emerald-100 px-3 py-2">
                            <span className="text-xs font-semibold text-emerald-950">
                              Preview - {excelPreviewRows.length} dataset{excelPreviewRows.length !== 1 ? 's' : ''} - {excelPreviewHeaders.length} field{excelPreviewHeaders.length !== 1 ? 's' : ''}
                            </span>
                            <Badge variant="secondary">{selectedExcelSheetName}</Badge>
                          </div>
                          <div className="max-h-52 overflow-auto">
                            <Table>
                              <TableHeader>
                                <TableRow>
                                  {excelPreviewHeaders.slice(0, 5).map((header) => (
                                    <TableHead key={header} className="whitespace-nowrap text-xs">
                                      {header}
                                    </TableHead>
                                  ))}
                                </TableRow>
                              </TableHeader>
                              <TableBody>
                                {excelPreviewRows.slice(0, 5).map((row, rowIndex) => (
                                  <TableRow key={`excel-preview-${rowIndex}`}>
                                    {excelPreviewHeaders.slice(0, 5).map((header) => (
                                      <TableCell key={header} className="max-w-32 truncate text-xs">
                                        {row[header] || '-'}
                                      </TableCell>
                                    ))}
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-xs text-slate-600">
                        Paste JSON or import an Excel sheet. Each object becomes one reusable execution row.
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
                          {step.business_module_name} - {step.page || 'No page'} - {step.element_name || 'No object'}
                        </p>
                      </div>
                      <Badge variant="secondary">{step.action_type}</Badge>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* --- Phase 2: Governance & Impact panel --- */}
          <Card className="border-gray-200">
            <CardHeader>
              <div className="flex items-center justify-between flex-wrap gap-2">
                <CardTitle className="flex items-center gap-2 text-lg text-gray-900">
                  <GitMerge className="h-5 w-5 text-purple-600" />
                  Governance &amp; Impact
                </CardTitle>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant={governancePanel === 'impact' ? 'default' : 'outline'}
                    onClick={() => setGovernancePanel(p => (p === 'impact' ? null : 'impact'))}
                  >
                    <Zap className="mr-1 h-3 w-3" />
                    Impact
                  </Button>
                  <Button
                    size="sm"
                    variant={governancePanel === 'stale' ? 'default' : 'outline'}
                    onClick={() => setGovernancePanel(p => (p === 'stale' ? null : 'stale'))}
                  >
                    <AlertTriangle className="mr-1 h-3 w-3" />
                    Stale Locators
                  </Button>
                  <Button
                    size="sm"
                    variant={governancePanel === 'history' ? 'default' : 'outline'}
                    onClick={() => setGovernancePanel(p => (p === 'history' ? null : 'history'))}
                  >
                    <Clock className="mr-1 h-3 w-3" />
                    Version History
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {governancePanel === null ? (
                <p className="text-sm text-gray-500">
                  Select a panel above to analyse impact, scan stale locators, or browse version history.
                </p>
              ) : null}

              {/* Impact Analysis */}
              {governancePanel === 'impact' ? (
                <div className="space-y-3">
                  <p className="text-xs text-gray-500">Click a module or dataset to see which test cases use it.</p>
                  <div className="flex flex-wrap gap-2">
                    {businessModules.map(module => (
                      <Button
                        key={module.id}
                        size="sm"
                        variant={impactAsset?.id === module.id && impactAsset.type === 'business_module' ? 'default' : 'outline'}
                        onClick={() => void handleLoadImpact('business_module', module.id)}
                      >
                        {module.module_name}
                      </Button>
                    ))}
                    {datasets.map(dataset => (
                      <Button
                        key={dataset.id}
                        size="sm"
                        variant={impactAsset?.id === dataset.id && impactAsset.type === 'dataset' ? 'default' : 'outline'}
                        onClick={() => void handleLoadImpact('dataset', dataset.id)}
                      >
                        <Database className="mr-1 h-3 w-3" />
                        {dataset.dataset_name}
                      </Button>
                    ))}
                  </div>
                  {loadingImpact ? <p className="text-sm text-gray-500">Analysing impact...</p> : null}
                  {!loadingImpact && impactTestcases.length > 0 ? (
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-medium text-gray-900">{impactTestcases.length} impacted test(s)</p>
                        <Button
                          size="sm"
                          onClick={() => impactAsset && void handleSyncImpact(impactAsset.type, impactAsset.id)}
                          disabled={syncingImpact}
                        >
                          <Zap className="mr-1 h-3 w-3" />
                          {syncingImpact ? 'Syncing...' : 'Sync All'}
                        </Button>
                      </div>
                      <div className="max-h-48 space-y-1 overflow-y-auto">
                        {impactTestcases.map(tc => (
                          <div key={tc.id} className="flex items-center justify-between rounded border border-gray-100 p-2 text-sm">
                            <div>
                              <span className="font-medium text-gray-900">{tc.name}</span>
                              <span className="ml-2 text-xs text-gray-500">
                                {tc.project_name} / {tc.module_name}
                              </span>
                            </div>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={syncingImpact}
                              onClick={() => impactAsset && void handleSyncImpact(impactAsset.type, impactAsset.id, [tc.id])}
                            >
                              Sync
                            </Button>
                          </div>
                        ))}
                      </div>
                      {lastSyncResult ? (
                        <p className="text-xs text-green-700">
                          Last sync: {lastSyncResult.synced_count} test(s) recompiled
                        </p>
                      ) : null}
                    </div>
                  ) : !loadingImpact && impactAsset ? (
                    <p className="text-sm text-gray-500">No impacted test cases found.</p>
                  ) : null}
                </div>
              ) : null}

              {/* Stale Locators */}
              {governancePanel === 'stale' ? (
                <div className="space-y-3">
                  <Button size="sm" onClick={() => void handleLoadStaleLocators()} disabled={loadingStale}>
                    <AlertTriangle className="mr-1 h-3 w-3" />
                    {loadingStale ? 'Scanning...' : 'Scan Stale Locators'}
                  </Button>
                  {staleLocators.length > 0 ? (
                    <div className="max-h-64 overflow-y-auto rounded border border-amber-200">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Page / Object</TableHead>
                            <TableHead>Last Updated</TableHead>
                            <TableHead>Days Stale</TableHead>
                            <TableHead>Used In</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {staleLocators.map(loc => (
                            <TableRow key={loc.id}>
                              <TableCell>
                                <p className="font-medium text-gray-900">{loc.object_name}</p>
                                <p className="text-xs text-gray-500">{loc.page_name}</p>
                              </TableCell>
                              <TableCell className="text-xs">{loc.updated_at || 'N/A'}</TableCell>
                              <TableCell>
                                <Badge variant="secondary" className="text-amber-700">
                                  {loc.days_since_update}d
                                </Badge>
                              </TableCell>
                              <TableCell>{loc.module_usage_count} module(s)</TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  ) : !loadingStale ? (
                    <p className="text-sm text-gray-500">No stale locators found. Click Scan to check.</p>
                  ) : null}
                </div>
              ) : null}

              {/* Version History */}
              {governancePanel === 'history' ? (
                <div className="space-y-3">
                  <p className="text-xs text-gray-500">Click a module or dataset to view its version history.</p>
                  <div className="flex flex-wrap gap-2">
                    {businessModules.map(module => (
                      <Button
                        key={module.id}
                        size="sm"
                        variant={
                          versionHistoryAsset?.id === module.id && versionHistoryAsset.type === 'business_module'
                            ? 'default'
                            : 'outline'
                        }
                        onClick={() => void handleLoadVersionHistory('business_module', module.id, module.module_name)}
                      >
                        <Clock className="mr-1 h-3 w-3" />
                        {module.module_name}
                      </Button>
                    ))}
                    {datasets.map(dataset => (
                      <Button
                        key={dataset.id}
                        size="sm"
                        variant={
                          versionHistoryAsset?.id === dataset.id && versionHistoryAsset.type === 'dataset'
                            ? 'default'
                            : 'outline'
                        }
                        onClick={() => void handleLoadVersionHistory('dataset', dataset.id, dataset.dataset_name)}
                      >
                        <Database className="mr-1 h-3 w-3" />
                        {dataset.dataset_name}
                      </Button>
                    ))}
                  </div>
                  {loadingVersions ? <p className="text-sm text-gray-500">Loading history...</p> : null}
                  {!loadingVersions && versionHistory.length > 0 ? (
                    <div className="space-y-3">
                      <p className="text-sm font-medium text-gray-900">
                        &quot;{versionHistoryAsset?.name}&quot; — {versionHistory.length} version(s)
                      </p>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="text-gray-500">Compare:</span>
                        <select
                          className="rounded border border-gray-200 px-2 py-1"
                          value={diffFromVersion ?? ''}
                          onChange={e => setDiffFromVersion(e.target.value ? Number(e.target.value) : null)}
                        >
                          <option value="">From v</option>
                          {versionHistory.map(v => (
                            <option key={v.id} value={v.version_number}>
                              v{v.version_number} ({v.change_type})
                            </option>
                          ))}
                        </select>
                        <select
                          className="rounded border border-gray-200 px-2 py-1"
                          value={diffToVersion ?? ''}
                          onChange={e => setDiffToVersion(e.target.value ? Number(e.target.value) : null)}
                        >
                          <option value="">To v</option>
                          {versionHistory.map(v => (
                            <option key={v.id} value={v.version_number}>
                              v{v.version_number} ({v.change_type})
                            </option>
                          ))}
                        </select>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={!diffFromVersion || !diffToVersion}
                          onClick={() => {
                            if (diffFromVersion && diffToVersion) {
                              void handleGetVersionDiff(diffFromVersion, diffToVersion);
                            }
                          }}
                        >
                          <Eye className="mr-1 h-3 w-3" />
                          Diff
                        </Button>
                      </div>
                      {versionDiff ? (
                        <div className="space-y-1 rounded border border-blue-100 bg-blue-50 p-3 text-xs">
                          <p className="font-medium text-blue-900">
                            v{versionDiff.from_version} → v{versionDiff.to_version} —{' '}
                            {versionDiff.diff.has_changes ? 'has changes' : 'no differences'}
                          </p>
                          {Object.keys(versionDiff.diff.changed).length > 0 ? (
                            <div>
                              <p className="font-semibold text-blue-700">Changed:</p>
                              {Object.entries(versionDiff.diff.changed).map(([key, change]) => (
                                <p key={key} className="ml-2 text-blue-800">
                                  {key}: {JSON.stringify(change.old)} → {JSON.stringify(change.new)}
                                </p>
                              ))}
                            </div>
                          ) : null}
                          {Object.keys(versionDiff.diff.added).length > 0 ? (
                            <p className="font-semibold text-green-700">
                              Added: {Object.keys(versionDiff.diff.added).join(', ')}
                            </p>
                          ) : null}
                          {Object.keys(versionDiff.diff.removed).length > 0 ? (
                            <p className="font-semibold text-red-700">
                              Removed: {Object.keys(versionDiff.diff.removed).join(', ')}
                            </p>
                          ) : null}
                        </div>
                      ) : null}
                      <div className="max-h-48 space-y-1 overflow-y-auto">
                        {versionHistory.map(v => (
                          <div key={v.id} className="flex items-center justify-between rounded border border-gray-100 p-2">
                            <div>
                              <span className="text-sm font-medium">v{v.version_number}</span>
                              <Badge variant="secondary" className="ml-2 text-xs">
                                {v.change_type}
                              </Badge>
                              <span className="ml-2 text-xs text-gray-500">
                                {v.created_by || 'unknown'} · {v.created_at || ''}
                              </span>
                            </div>
                            {versionHistoryAsset && ['business_module', 'dataset'].includes(versionHistoryAsset.type) ? (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={restoringVersion}
                                onClick={() => void handleRestoreVersion(v.version_number)}
                              >
                                Restore
                              </Button>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : !loadingVersions && versionHistoryAsset ? (
                    <p className="text-sm text-gray-500">No version history found.</p>
                  ) : null}
                </div>
              ) : null}
            </CardContent>
          </Card>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default ReusableDesignComposer;
