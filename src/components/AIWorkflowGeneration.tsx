import React, { useCallback, useEffect, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import io from 'socket.io-client';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { motion } from '@/components/ui/motion';
import { useToast } from '@/hooks/use-toast';
import { buildApiUrl } from '@/config/api';
import {
  ArrowLeft,
  ArrowRight,
  Brain,
  Cpu,
  Database,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  Filter,
  Link2,
  Loader2,
  MoreHorizontal,
  Search,
  ServerCog,
  Sparkles,
  Table2,
  TestTube,
  Upload,
  Variable,
  Workflow,
  X,
} from 'lucide-react';
import {
  type AIGenerationResult,
  type BRDFile,
  type Module,
  type Project,
  type TestCase,
  type WorkflowStage,
  createModule,
  createProject,
  createTestCase,
  fetchBRDFiles,
  fetchModules,
  fetchProjects,
  fetchTestCases,
  generateFromFile,
  generateStepsFromText,
  generateTestCasesFromBRD,
  getDefaultWorkflowStages,
  saveGeneratedSteps,
} from '@/services/aiWorkflowService';
import { ConfigurationPanel } from '@/components/ai-workflow/ConfigurationPanel';
import { OrchestrationCanvas, type WorkflowCanvasNodeId } from '@/components/ai-workflow/OrchestrationCanvas';
import { PreviewModal } from '@/components/ai-workflow/WorkflowModals';

type GenerationMode = 'manual' | 'file';

interface AIWorkflowGenerationProps {
  onBack?: () => void;
}

interface ExcelValueFile {
  id: number;
  file_name?: string;
  original_name?: string;
  uploaded_at?: string;
  file_size?: number;
}

interface MappedExcelValues {
  found: boolean;
  excelFileId: number | null;
  excelSheetName: string;
  availableSheets: string[];
  dataSets: number;
}

const OPENAI_MODEL_OPTIONS = [
  { value: 'gpt-5.4', label: 'GPT-5.4' },
  { value: 'gpt-5.4-mini', label: 'GPT-5.4 Mini' },
  { value: 'gpt-5.2', label: 'GPT-5.2' },
  { value: 'gpt-5.2-codex', label: 'GPT-5.2 Codex' },
  { value: 'gpt-5.3-codex', label: 'GPT-5.3 Codex' },
  { value: 'gpt-5.1-codex-max', label: 'GPT-5.1 Codex Max' },
  { value: 'gpt-4.1', label: 'GPT-4.1' },
  { value: 'gpt-4.1-mini', label: 'GPT-4.1 Mini' },
];

const DRAG_COMPONENTS: Array<{
  id: WorkflowCanvasNodeId;
  label: string;
  helper: string;
  icon: React.ComponentType<{ className?: string }>;
  tone: string;
}> = [
  {
    id: 'project',
    label: 'Project',
    helper: 'Workspace for generated assets',
    icon: Database,
    tone: 'bg-blue-50 text-blue-700 border-blue-100',
  },
  {
    id: 'module',
    label: 'Module',
    helper: 'Feature area for testcase output',
    icon: TestTube,
    tone: 'bg-sky-50 text-sky-700 border-sky-100',
  },
  {
    id: 'testcase',
    label: 'Testcase',
    helper: 'Target case to run or enrich',
    icon: FileText,
    tone: 'bg-amber-50 text-amber-700 border-amber-100',
  },
  {
    id: 'values',
    label: 'Run values',
    helper: 'Inputs needed to run the testcase',
    icon: Variable,
    tone: 'bg-violet-50 text-violet-700 border-violet-100',
  },
  {
    id: 'executor',
    label: 'Executor',
    helper: 'Attach Selenium or Playwright runner',
    icon: ServerCog,
    tone: 'bg-slate-100 text-slate-700 border-slate-200',
  },
  {
    id: 'brd',
    label: 'BRD file',
    helper: 'Document source for testcase generation',
    icon: Upload,
    tone: 'bg-emerald-50 text-emerald-700 border-emerald-100',
  },
  {
    id: 'model',
    label: 'AI model',
    helper: 'Connect model to testcase',
    icon: Brain,
    tone: 'bg-rose-50 text-rose-700 border-rose-100',
  },
  {
    id: 'generation',
    label: 'Generate',
    helper: 'Run the AI workflow',
    icon: Cpu,
    tone: 'bg-indigo-50 text-indigo-700 border-indigo-100',
  },
  {
    id: 'persistence',
    label: 'Save output',
    helper: 'Persist generated testcases and steps',
    icon: Sparkles,
    tone: 'bg-emerald-50 text-emerald-700 border-emerald-100',
  },
];

function DraggableWorkflowCard({
  component,
}: {
  component: (typeof DRAG_COMPONENTS)[number];
}) {
  const Icon = component.icon;

  return (
    <div
      draggable
      onDragStart={(event) => {
        event.dataTransfer.setData('application/x-ai-workflow-node', JSON.stringify({ id: component.id }));
        event.dataTransfer.effectAllowed = 'copy';
      }}
      className="flex cursor-grab items-center gap-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-sm transition-all hover:-translate-y-0.5 hover:border-blue-200 hover:shadow-md active:cursor-grabbing"
    >
      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${component.tone}`}>
        <Icon className="h-4 w-4" />
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold text-slate-900">{component.label}</p>
        <p className="line-clamp-1 text-xs text-slate-500">{component.helper}</p>
      </div>
    </div>
  );
}

const AIWorkflowGeneration: React.FC<AIWorkflowGenerationProps> = ({ onBack }) => {
  const { toast } = useToast();

  const [stages, setStages] = useState<WorkflowStage[]>(getDefaultWorkflowStages());
  const [pendingCheckpoint, setPendingCheckpoint] = useState<any>(null);
  const [projectName, setProjectName] = useState('');
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projLoading, setProjLoading] = useState(false);
  const [projCreating, setProjCreating] = useState(false);

  const [moduleName, setModuleName] = useState('');
  const [selectedModule, setSelectedModule] = useState<Module | null>(null);
  const [modules, setModules] = useState<Module[]>([]);
  const [modLoading, setModLoading] = useState(false);
  const [modCreating, setModCreating] = useState(false);

  const [tcName, setTcName] = useState('');
  const [selectedTC, setSelectedTC] = useState<TestCase | null>(null);
  const [testCases, setTestCases] = useState<TestCase[]>([]);
  const [tcLoading, setTcLoading] = useState(false);
  const [tcCreating, setTcCreating] = useState(false);

  const [genMode, setGenMode] = useState<GenerationMode>('manual');
  const [nlPrompt, setNlPrompt] = useState('');
  const [selectedBrdFiles, setSelectedBrdFiles] = useState<BRDFile[]>([]);
  const [brdFiles, setBrdFiles] = useState<BRDFile[]>([]);
  const [brdLoading, setBrdLoading] = useState(false);
  const [showFilePanel, setShowFilePanel] = useState(false);
  const [brdSearchTerm, setBrdSearchTerm] = useState('');
  const [brdFilterUploadMode, setBrdFilterUploadMode] = useState<string>('all');
  const [brdFilterType, setBrdFilterType] = useState<string>('all');
  const [selectedAiModel, setSelectedAiModel] = useState<string>('gpt-5.4');
  const [isBatchModelSelectionOpen, setIsBatchModelSelectionOpen] = useState(false);
  const [isCanvasModelPickerOpen, setIsCanvasModelPickerOpen] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [genResult, setGenResult] = useState<AIGenerationResult | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedCount, setSavedCount] = useState<number | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [canvasView, setCanvasView] = useState<'graph' | 'table'>('graph');
  const [canvasSearchQuery, setCanvasSearchQuery] = useState('');
  const [canvasPicker, setCanvasPicker] = useState<'project' | 'module' | 'testcase' | null>(null);
  const [canvasPickerSearch, setCanvasPickerSearch] = useState('');
  const [isValuesDialogOpen, setIsValuesDialogOpen] = useState(false);
  const [excelValueFiles, setExcelValueFiles] = useState<ExcelValueFile[]>([]);
  const [mappedExcelValues, setMappedExcelValues] = useState<MappedExcelValues>({
    found: false,
    excelFileId: null,
    excelSheetName: '',
    availableSheets: [],
    dataSets: 0,
  });
  const [excelValuesLoading, setExcelValuesLoading] = useState(false);
  const [excelValuesError, setExcelValuesError] = useState<string | null>(null);
  const [selectedExcelValueFileId, setSelectedExcelValueFileId] = useState<number | null>(null);
  const [excelValueSheets, setExcelValueSheets] = useState<string[]>([]);
  const [selectedExcelValueSheet, setSelectedExcelValueSheet] = useState('');
  const [excelSheetsLoading, setExcelSheetsLoading] = useState(false);
  const [excelValueMapping, setExcelValueMapping] = useState(false);

  const updStage = useCallback((id: string, update: Partial<WorkflowStage>) => {
    setStages((previous) => previous.map((stage) => (stage.id === id ? { ...stage, ...update } : stage)));
  }, []);

  const projDisplayName = (project: Project) => project.name || project.project_name || '';
  const modDisplayName = (module: Module) => module.module_name || '';
  const tcDisplayName = (testCase: TestCase) => testCase.name || testCase.test_case_name || '';
  const tcId = (testCase: TestCase) => testCase.testcase_id || testCase.tc_id || String(testCase.id || '');
  const primarySelectedBrd = selectedBrdFiles[0] ?? null;
  const getUploadModeLabel = (mode?: string) =>
    mode === 'direct-implementation' ? 'Direct Test Implementation' : 'BRD Test Generation [AI]';

  const resetGenerationState = () => {
    setGenResult(null);
    setShowPreview(false);
    setSavedCount(null);
    setSaveError(null);
  };

  useEffect(() => {
    void loadProjects();
  }, []);

  // Real-time workflow node updates + human-in-the-loop checkpoint notifications
  useEffect(() => {
    const socket = io(buildApiUrl(''), { transports: ['polling'] });

    socket.on('workflow_node_update', (data: { node_id?: string; status?: string }) => {
      if (data.node_id && data.status) {
        const statusMap: Record<string, WorkflowStage['status']> = {
          running: 'active',
          completed: 'complete',
          failed: 'error',
          pending: 'pending',
        };
        const mapped = statusMap[data.status] ?? (data.status as WorkflowStage['status']);
        setStages(prev => prev.map(s => s.id === data.node_id ? { ...s, status: mapped } : s));
      }
    });

    socket.on('checkpoint_pending', (checkpoint: any) => {
      setPendingCheckpoint(checkpoint);
    });

    return () => { socket.disconnect(); };
  }, []);

  useEffect(() => {
    if (!selectedProject) return;
    void loadModules(selectedProject.id);
    updStage('project', { status: 'complete', detail: projDisplayName(selectedProject) });
    updStage('connect-module', { status: 'complete' });
    updStage('module', { status: 'in-progress' });
  }, [selectedProject, updStage]);

  useEffect(() => {
    if (!selectedModule) return;
    void loadTestCases(selectedModule.id);
    updStage('module', { status: 'complete', detail: modDisplayName(selectedModule) });
    updStage('connect-testcase', { status: 'complete' });
    updStage('testcase', { status: 'in-progress' });
  }, [selectedModule, updStage]);

  useEffect(() => {
    if (!selectedTC) return;
    updStage('testcase', { status: 'complete', detail: tcDisplayName(selectedTC) });
    updStage('generation', { status: 'pending', detail: 'Ready to generate AI steps' });
    updStage('persistence', { status: 'pending', detail: undefined });
  }, [selectedTC, updStage]);

  useEffect(() => {
    if (selectedTC && selectedBrdFiles.length > 1) {
      setSelectedBrdFiles([selectedBrdFiles[0]]);
    }
  }, [selectedTC, selectedBrdFiles]);

  const loadProjects = async () => {
    setProjLoading(true);
    try {
      const data = await fetchProjects();
      setProjects(Array.isArray(data) ? data : []);
    } catch {
      setProjects([]);
    } finally {
      setProjLoading(false);
    }
  };

  const loadModules = async (projectId: number) => {
    setModLoading(true);
    try {
      const data = await fetchModules(projectId);
      setModules(Array.isArray(data) ? data : []);
    } catch {
      setModules([]);
    } finally {
      setModLoading(false);
    }
  };

  const loadTestCases = async (moduleId: number) => {
    setTcLoading(true);
    try {
      const data = await fetchTestCases(moduleId);
      setTestCases(Array.isArray(data) ? data : []);
    } catch {
      setTestCases([]);
    } finally {
      setTcLoading(false);
    }
  };

  const loadBrdFiles = async () => {
    setBrdLoading(true);
    try {
      const data = await fetchBRDFiles();
      setBrdFiles(Array.isArray(data) ? data : []);
    } catch {
      setBrdFiles([]);
    } finally {
      setBrdLoading(false);
    }
  };

  const handleBrdFileSelect = (file: BRDFile) => {
    setGenMode('file');
    setSelectedBrdFiles((previous) => {
      const isSelected = previous.some((item) => item.id === file.id);
      if (isSelected) {
        return previous.filter((item) => item.id !== file.id);
      }

      const nextMode = file.upload_mode || file.type || 'brd-generation';
      const existingModes = Array.from(new Set(previous.map((item) => item.upload_mode || item.type || 'brd-generation')));
      if (existingModes.length > 0 && !existingModes.includes(nextMode)) {
        toast({
          title: 'Mixed document flows are not allowed',
          description: 'Select BRD Test Generation [AI] or Direct Test Implementation documents in one run, not both.',
          variant: 'destructive',
        });
        return previous;
      }

      if (selectedTC) {
        return [file];
      }

      return [...previous, file];
    });
  };

  const handleClearSelectedBrdFiles = () => {
    setSelectedBrdFiles([]);
  };

  const handleBrdDownload = async (fileId: number, fileName: string) => {
    try {
      const file = brdFiles.find((item) => item.id === fileId) || selectedBrdFiles.find((item) => item.id === fileId);
      const uploadMode = file?.upload_mode || file?.type;
      const query = uploadMode ? `?upload_mode=${encodeURIComponent(uploadMode)}` : '';
      const response = await fetch(buildApiUrl(`/api/brd/download/${fileId}${query}`));

      if (!response.ok) {
        throw new Error('Download failed');
      }

      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = fileName;
      document.body.appendChild(link);
      link.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(link);
    } catch (error) {
      toast({
        title: 'Download failed',
        description: error instanceof Error ? error.message : 'Unable to download the selected document.',
        variant: 'destructive',
      });
    }
  };

  const handleCreateProject = async () => {
    if (!projectName.trim()) return;
    setProjCreating(true);
    updStage('project', { status: 'in-progress' });
    try {
      const project = await createProject(projectName.trim());
      setSelectedProject(project);
      setProjectName(projDisplayName(project));
      toast({ title: 'Project Created', description: `"${projDisplayName(project)}" created successfully.` });
      void loadProjects();
    } catch (error: any) {
      toast({ title: 'Error', description: error.message || 'Failed to create project', variant: 'destructive' });
      updStage('project', { status: 'error', detail: error.message });
    } finally {
      setProjCreating(false);
    }
  };

  const handleSelectProject = (project: Project) => {
    setSelectedProject(project);
    setProjectName(projDisplayName(project));
    setSelectedModule(null);
    setModuleName('');
    setSelectedTC(null);
    setTcName('');
    setSelectedBrdFiles([]);
    setModules([]);
    setTestCases([]);
    resetGenerationState();
    updStage('module', { status: 'pending', detail: undefined });
    updStage('connect-testcase', { status: 'pending' });
    updStage('testcase', { status: 'pending', detail: undefined });
    updStage('generation', { status: 'pending', detail: undefined });
    updStage('persistence', { status: 'pending', detail: undefined });
  };

  const handleClearProject = () => {
    setSelectedProject(null);
    setProjectName('');
    setSelectedModule(null);
    setModuleName('');
    setSelectedTC(null);
    setTcName('');
    setSelectedBrdFiles([]);
    setModules([]);
    setTestCases([]);
    resetGenerationState();
    setStages(getDefaultWorkflowStages());
  };

  const handleCreateModule = async () => {
    if (!moduleName.trim() || !selectedProject) return;
    setModCreating(true);
    updStage('module', { status: 'in-progress' });
    try {
      const module = await createModule(selectedProject.id, moduleName.trim());
      setSelectedModule(module);
      setModuleName(modDisplayName(module));
      toast({ title: 'Module Created', description: `"${modDisplayName(module)}" created successfully.` });
      void loadModules(selectedProject.id);
    } catch (error: any) {
      toast({ title: 'Error', description: error.message || 'Failed to create module', variant: 'destructive' });
      updStage('module', { status: 'error', detail: error.message });
    } finally {
      setModCreating(false);
    }
  };

  const handleSelectModule = (module: Module) => {
    setSelectedModule(module);
    setModuleName(modDisplayName(module));
    setSelectedTC(null);
    setTcName('');
    setSelectedBrdFiles([]);
    setTestCases([]);
    resetGenerationState();
    updStage('testcase', { status: 'pending', detail: undefined });
    updStage('generation', { status: 'pending', detail: undefined });
    updStage('persistence', { status: 'pending', detail: undefined });
  };

  const handleClearModule = () => {
    setSelectedModule(null);
    setModuleName('');
    setSelectedTC(null);
    setTcName('');
    setSelectedBrdFiles([]);
    setTestCases([]);
    resetGenerationState();
    updStage('module', { status: 'in-progress', detail: undefined });
    updStage('connect-testcase', { status: 'pending' });
    updStage('testcase', { status: 'pending', detail: undefined });
    updStage('generation', { status: 'pending', detail: undefined });
    updStage('persistence', { status: 'pending', detail: undefined });
  };

  const handleCreateTC = async () => {
    if (!tcName.trim() || !selectedModule || !selectedProject) return;
    setTcCreating(true);
    updStage('testcase', { status: 'in-progress' });
    try {
      const testCase = await createTestCase(
        selectedModule.id,
        selectedProject.id,
        tcName.trim(),
        '',
        'Medium',
        projDisplayName(selectedProject),
        modDisplayName(selectedModule),
      );
      const createdName = tcDisplayName(testCase) || tcName.trim();
      setSelectedTC(testCase);
      setTcName(createdName);
      resetGenerationState();
      toast({ title: 'Test Case Created', description: `"${createdName}" created successfully.` });
      void loadTestCases(selectedModule.id);
    } catch (error: any) {
      toast({ title: 'Error', description: error.message || 'Failed to create test case', variant: 'destructive' });
      updStage('testcase', { status: 'error', detail: error.message });
    } finally {
      setTcCreating(false);
    }
  };

  const handleSelectTC = (testCase: TestCase) => {
    setSelectedTC(testCase);
    setTcName(tcDisplayName(testCase));
    setSelectedBrdFiles((previous) => (previous.length > 0 ? [previous[0]] : previous));
    resetGenerationState();
  };

  const handleClearTC = () => {
    setSelectedTC(null);
    setTcName('');
    resetGenerationState();
    updStage('testcase', { status: 'in-progress', detail: undefined });
    updStage('generation', { status: 'pending', detail: undefined });
    updStage('persistence', { status: 'pending', detail: undefined });
  };

  const filteredBrdFiles = brdFiles.filter((file) => {
    const searchTerm = brdSearchTerm.trim().toLowerCase();
    const displayName = (file.filename || file.file_name || '').toLowerCase();
    const originalName = (file.original_name || '').toLowerCase();
    const matchesSearch = !searchTerm || displayName.includes(searchTerm) || originalName.includes(searchTerm);
    const matchesUploadMode =
      brdFilterUploadMode === 'all' || (file.upload_mode || file.type || 'brd-generation') === brdFilterUploadMode;
    const matchesType = brdFilterType === 'all' || file.file_type === brdFilterType;
    return matchesSearch && matchesUploadMode && matchesType;
  });

  const filteredCanvasProjects = projects.filter((project) =>
    `${project.name || project.project_name || ''} ${project.description || ''}`
      .toLowerCase()
      .includes(canvasPickerSearch.trim().toLowerCase()),
  );

  const filteredCanvasModules = modules.filter((module) =>
    `${module.module_name || ''} ${module.description || ''}`
      .toLowerCase()
      .includes(canvasPickerSearch.trim().toLowerCase()),
  );

  const filteredCanvasTestCases = testCases.filter((testCase) =>
    `${testCase.name || testCase.test_case_name || ''} ${testCase.testcase_id || testCase.tc_id || ''}`
      .toLowerCase()
      .includes(canvasPickerSearch.trim().toLowerCase()),
  );

  const persistGeneratedSteps = async (result: AIGenerationResult, testCase: TestCase) => {
    const identifier = tcId(testCase);
    if (!identifier) {
      const error = 'Unable to resolve the selected test case identifier for saving.';
      setSaveError(error);
      updStage('persistence', { status: 'error', detail: error });
      return;
    }

    setSaving(true);
    setSaveError(null);
    updStage('persistence', { status: 'in-progress', detail: 'Persisting enriched test steps' });
    try {
      const response = await saveGeneratedSteps({ tc_id: identifier, steps: result.steps });
      setSavedCount(response.saved_count);
      setSaveError(null);
      updStage('persistence', { status: 'complete', detail: `${response.saved_count} steps saved` });
      toast({
        title: 'Steps Saved',
        description: `${response.saved_count} test steps saved to "${tcDisplayName(testCase)}".`,
      });
    } catch (error: any) {
      const message = error.message || 'Failed to save generated steps';
      setSavedCount(null);
      setSaveError(message);
      updStage('persistence', { status: 'error', detail: message });
      toast({ title: 'Save Failed', description: message, variant: 'destructive' });
    } finally {
      setSaving(false);
    }
  };

  const executeBatchFileGeneration = async ({
    selectedUploadMode,
    generationMode,
  }: {
    selectedUploadMode: string;
    generationMode: 'ai' | 'direct';
  }) => {
    if (!selectedProject || !selectedModule || selectedBrdFiles.length === 0) {
      throw new Error('Project, module, and requirement documents are required for AI test case generation.');
    }

    updStage('testcase', { status: 'in-progress', detail: 'Generating test cases from uploaded BRD' });
    updStage('generation', {
      status: 'in-progress',
      detail: `Analyzing ${selectedBrdFiles.length} selected requirement document${selectedBrdFiles.length === 1 ? '' : 's'} for test case and step generation`,
    });
    updStage('persistence', { status: 'in-progress', detail: 'Persisting generated test cases and test steps' });

    const batchResult = await generateTestCasesFromBRD({
      brd_files: selectedBrdFiles.map((file) => ({
        id: file.id,
        name: file.filename,
        upload_mode: file.upload_mode || file.type || 'brd-generation',
        type: file.type || file.upload_mode || 'brd-generation',
      })),
      project_id: selectedProject.id,
      module_id: selectedModule.id,
      upload_mode: selectedUploadMode,
      generation_mode: generationMode,
      selected_model: generationMode === 'ai' ? selectedAiModel : undefined,
    });

    const createdCases = Array.isArray(batchResult.generated_testcases) ? batchResult.generated_testcases : [];
    const totalSteps = createdCases.reduce((sum, testCase) => sum + Number(testCase.steps_count || 0), 0);
    const refreshedCases = await fetchTestCases(selectedModule.id);
    setTestCases(Array.isArray(refreshedCases) ? refreshedCases : []);
    resetGenerationState();
    updStage('testcase', {
      status: 'complete',
      detail: `${createdCases.length} test case${createdCases.length === 1 ? '' : 's'} created`,
    });
    updStage('generation', {
      status: 'complete',
      detail: `${totalSteps} steps generated across ${createdCases.length} test case${createdCases.length === 1 ? '' : 's'}`,
    });
    updStage('persistence', {
      status: 'complete',
      detail: `Saved ${createdCases.length} test case${createdCases.length === 1 ? '' : 's'} and ${totalSteps} steps`,
    });
    toast({
      title: 'BRD Generation Complete',
      description:
        generationMode === 'ai'
          ? `${createdCases.length} test case${createdCases.length === 1 ? '' : 's'} and ${totalSteps} test steps were generated using ${batchResult.model_used || selectedAiModel}.`
          : `${createdCases.length} test case${createdCases.length === 1 ? '' : 's'} and ${totalSteps} test steps were imported from ${selectedBrdFiles.length} selected document${selectedBrdFiles.length === 1 ? '' : 's'}.`,
    });
  };

  const handleGenerate = async () => {
    if (!selectedModule) {
      toast({ title: 'Error', description: 'Please select a module first', variant: 'destructive' });
      return;
    }

    const isBatchFileGeneration = genMode === 'file' && !selectedTC;

    if (genMode === 'manual' && !selectedTC) {
      toast({
        title: 'Test Case Required',
        description: 'Create or select a test case before generating steps from natural language.',
        variant: 'destructive',
      });
      return;
    }

    if (genMode === 'manual' && !nlPrompt.trim()) {
      toast({ title: 'Error', description: 'Please enter a description', variant: 'destructive' });
      return;
    }

    if (genMode === 'file' && selectedBrdFiles.length === 0) {
      toast({ title: 'Error', description: 'Please select at least one requirement document', variant: 'destructive' });
      return;
    }

    setGenerating(true);
    setSavedCount(null);
    setSaveError(null);

    try {
      if (isBatchFileGeneration) {
        const selectedModes = Array.from(
          new Set(selectedBrdFiles.map((file) => file.upload_mode || file.type || 'brd-generation').filter(Boolean)),
        );
        if (selectedModes.length > 1) {
          throw new Error('Please select files from only one flow at a time.');
        }

        const selectedUploadMode = selectedModes[0] || 'brd-generation';
        const generationMode = selectedUploadMode === 'direct-implementation' ? 'direct' : 'ai';
        if (generationMode === 'ai' && !isBatchModelSelectionOpen) {
          setIsBatchModelSelectionOpen(true);
          return;
        }

        await executeBatchFileGeneration({ selectedUploadMode, generationMode });
        return;
      }

      updStage('generation', {
        status: 'in-progress',
        detail: genMode === 'manual' ? 'Analyzing natural language prompt' : 'Analyzing selected requirement file',
      });
      updStage('persistence', { status: 'pending', detail: undefined });

      let result: AIGenerationResult;
      if (genMode === 'manual') {
        result = await generateStepsFromText({
          prompt: nlPrompt,
          project_id: selectedProject?.id,
          module_id: selectedModule?.id,
          tc_id: selectedTC ? tcId(selectedTC) : undefined,
          selected_model: selectedAiModel,
        });
      } else {
        if (!primarySelectedBrd) {
          throw new Error('Please select a requirement document.');
        }

        result = await generateFromFile({
          file_id: primarySelectedBrd.id,
          project_id: selectedProject?.id,
          module_id: selectedModule?.id,
          tc_id: selectedTC ? tcId(selectedTC) : undefined,
          generation_type: 'both',
          selected_model: selectedAiModel,
        });
      }

      setGenResult(result);
      setShowPreview(true);
      updStage('generation', { status: 'complete', detail: `${result.steps.length} steps generated` });
      toast({
        title: 'Generation Complete',
        description: `${result.steps.length} test steps generated with ${Math.round(result.confidence_score * 100)}% confidence.`,
      });

      if (selectedTC) {
        await persistGeneratedSteps(result, selectedTC);
      }
    } catch (error: any) {
      updStage('generation', { status: 'error', detail: error.message || 'AI generation failed' });
      toast({ title: 'Generation Failed', description: error.message || 'AI generation failed', variant: 'destructive' });
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveSteps = async () => {
    if (!genResult || !selectedTC) return;
    await persistGeneratedSteps(genResult, selectedTC);
  };

  const handleOpenFilePanel = () => {
    setGenMode('file');
    setBrdSearchTerm('');
    setBrdFilterUploadMode('all');
    setBrdFilterType('all');
    void loadBrdFiles();
    setShowFilePanel(true);
  };

  const loadExcelValueOptions = async () => {
    setExcelValuesLoading(true);
    setExcelValuesError(null);
    try {
      const filesResponse = await fetch(buildApiUrl('/api/excel-files'));
      if (!filesResponse.ok) {
        throw new Error('Failed to load uploaded Excel files');
      }
      const filesPayload = await filesResponse.json();
      const files = Array.isArray(filesPayload.files) ? filesPayload.files : [];
      setExcelValueFiles(files);

      if (!selectedTC) {
        setMappedExcelValues({
          found: false,
          excelFileId: null,
          excelSheetName: '',
          availableSheets: [],
          dataSets: 0,
        });
        if (files.length > 0) {
          const firstFileId = Number(files[0].id);
          setSelectedExcelValueFileId(firstFileId);
          void loadExcelValueSheets(firstFileId);
        }
        return;
      }

      const encodedName = encodeURIComponent(tcDisplayName(selectedTC));
      const selectedTcId = selectedTC.id ? `?testcaseId=${encodeURIComponent(String(selectedTC.id))}` : '';
      const mappedResponse = await fetch(buildApiUrl(`/api/testcases/${encodedName}/mapped-excel${selectedTcId}`));

      if (!mappedResponse.ok) {
        setMappedExcelValues({
          found: false,
          excelFileId: null,
          excelSheetName: '',
          availableSheets: [],
          dataSets: 0,
        });
        return;
      }

      const mappedPayload = await mappedResponse.json();
      const availableSheets = Array.isArray(mappedPayload.availableSheets)
        ? mappedPayload.availableSheets
            .map((sheet: unknown) => String(sheet || '').trim())
            .filter((sheet: string) => sheet.length > 0)
        : [];

      setMappedExcelValues({
        found: mappedPayload.found !== false && availableSheets.length > 0,
        excelFileId: Number(mappedPayload.excelFileId || 0) || null,
        excelSheetName: String(mappedPayload.excelSheetName || mappedPayload.excel_sheet_name || '').trim(),
        availableSheets,
        dataSets: Number(mappedPayload.dataSets || 0),
      });

      const mappedFileId = Number(mappedPayload.excelFileId || 0);
      const nextFileId = mappedFileId > 0 ? mappedFileId : Number(files[0]?.id || 0);
      if (nextFileId > 0) {
        setSelectedExcelValueFileId(nextFileId);
        void loadExcelValueSheets(nextFileId, String(mappedPayload.excelSheetName || mappedPayload.excel_sheet_name || '').trim());
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Failed to load Excel values';
      setExcelValuesError(message);
      setExcelValueFiles([]);
      setMappedExcelValues({
        found: false,
        excelFileId: null,
        excelSheetName: '',
        availableSheets: [],
        dataSets: 0,
      });
      setSelectedExcelValueFileId(null);
      setExcelValueSheets([]);
      setSelectedExcelValueSheet('');
    } finally {
      setExcelValuesLoading(false);
    }
  };

  const loadExcelValueSheets = async (fileId: number, preferredSheet = '') => {
    if (!fileId) {
      setExcelValueSheets([]);
      setSelectedExcelValueSheet('');
      return;
    }

    setExcelSheetsLoading(true);
    try {
      const response = await fetch(buildApiUrl(`/api/excel-files/${fileId}/sheets`));
      if (!response.ok) {
        throw new Error('Failed to load Excel sheets');
      }
      const payload = await response.json();
      const sheets = Array.isArray(payload.sheets)
        ? payload.sheets
            .map((sheet: any) => String(sheet.sheet_name || sheet.name || sheet || '').trim())
            .filter((sheet: string) => sheet.length > 0)
        : [];
      setExcelValueSheets(sheets);
      setSelectedExcelValueSheet(preferredSheet && sheets.includes(preferredSheet) ? preferredSheet : sheets[0] || '');
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Failed to load Excel sheets';
      setExcelValuesError(message);
      setExcelValueSheets([]);
      setSelectedExcelValueSheet('');
    } finally {
      setExcelSheetsLoading(false);
    }
  };

  const handleExcelValueFileSelect = (fileId: number) => {
    setSelectedExcelValueFileId(fileId);
    void loadExcelValueSheets(fileId);
  };

  const handleMapExcelValueToTestcase = async () => {
    if (!selectedTC) {
      toast({
        title: 'Testcase required',
        description: 'Select or connect a testcase block before mapping Excel values.',
        variant: 'destructive',
      });
      return;
    }

    if (!selectedExcelValueFileId || !selectedExcelValueSheet) {
      toast({
        title: 'Excel sheet required',
        description: 'Select an uploaded Excel file and sheet/page first.',
        variant: 'destructive',
      });
      return;
    }

    setExcelValueMapping(true);
    try {
      const parseResponse = await fetch(
        buildApiUrl(`/api/excel-files/${selectedExcelValueFileId}/parse?sheet_name=${encodeURIComponent(selectedExcelValueSheet)}`),
      );
      const parsePayload = await parseResponse.json().catch(() => ({}));
      if (!parseResponse.ok) {
        throw new Error(parsePayload?.error || 'Could not parse selected Excel sheet');
      }

      const dataSets = Number(parsePayload?.data_sets || 0);
      if (!Number.isFinite(dataSets) || dataSets <= 0) {
        throw new Error('Selected sheet/page does not contain mappable values');
      }

      const encodedName = encodeURIComponent(tcDisplayName(selectedTC));
      const updateResponse = await fetch(buildApiUrl(`/api/testcases/${encodedName}/mapped-excel`), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          testcaseId: selectedTC.id,
          excelFileId: selectedExcelValueFileId,
          sheetName: selectedExcelValueSheet,
          dataSets,
        }),
      });

      if (!updateResponse.ok) {
        const errorPayload = await updateResponse.json().catch(() => ({}));
        throw new Error(errorPayload?.error || 'Failed to map Excel sheet to testcase');
      }

      setNlPrompt(`Use Excel values from sheet "${selectedExcelValueSheet}" for testcase "${tcDisplayName(selectedTC)}".`);
      updStage('testcase', { status: 'complete', detail: tcDisplayName(selectedTC) });
      toast({
        title: 'Excel Values Connected',
        description: `"${selectedExcelValueSheet}" is mapped to "${tcDisplayName(selectedTC)}" with ${dataSets} dataset${dataSets === 1 ? '' : 's'}.`,
      });
      await loadExcelValueOptions();
    } catch (error) {
      toast({
        title: 'Mapping Failed',
        description: error instanceof Error ? error.message : 'Could not map Excel values to testcase',
        variant: 'destructive',
      });
    } finally {
      setExcelValueMapping(false);
    }
  };

  const openValuesDialog = () => {
    setGenMode('manual');
    setIsValuesDialogOpen(true);
    void loadExcelValueOptions();
  };

  const openCanvasPicker = (picker: 'project' | 'module' | 'testcase') => {
    setCanvasPicker(picker);
    setCanvasPickerSearch('');
  };

  const handleCanvasBlockSelect = (nodeId: WorkflowCanvasNodeId) => {
    if (nodeId === 'project') {
      void loadProjects();
      openCanvasPicker('project');
      return;
    }

    if (nodeId === 'module') {
      if (!selectedProject) {
        toast({ title: 'Project required', description: 'Select a project before choosing a module.', variant: 'destructive' });
        return;
      }
      void loadModules(selectedProject.id);
      openCanvasPicker('module');
      return;
    }

    if (nodeId === 'testcase') {
      if (!selectedModule) {
        toast({ title: 'Module required', description: 'Select a module before choosing a testcase.', variant: 'destructive' });
        return;
      }
      void loadTestCases(selectedModule.id);
      openCanvasPicker('testcase');
      return;
    }

    if (nodeId === 'brd') {
      handleOpenFilePanel();
      return;
    }

    if (nodeId === 'values') {
      openValuesDialog();
      return;
    }

    if (nodeId === 'model') {
      setIsCanvasModelPickerOpen(true);
      return;
    }

    if (nodeId === 'generation') {
      void handleGenerate();
      return;
    }

    if (nodeId === 'persistence') {
      setShowPreview(true);
      return;
    }

    toast({ title: 'Executor selected', description: 'Connect the executor block to the testcase block.' });
  };

  const completedStageCount = stages.filter((stage) => stage.status === 'complete').length;
  const primaryActionDisabled =
    generating ||
    !selectedModule ||
    (genMode === 'manual'
      ? !selectedTC || !nlPrompt.trim()
      : selectedBrdFiles.length === 0);
  const lastSavedLabel =
    savedCount !== null
      ? `Last saved on ${new Date().toLocaleDateString('en-US', {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        })}`
      : 'Draft not saved yet';

  const formatExcelFileSize = (bytes?: number) => {
    const value = Number(bytes || 0);
    if (!value) return 'Unknown size';
    const units = ['Bytes', 'KB', 'MB', 'GB'];
    const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
    return `${Number((value / Math.pow(1024, index)).toFixed(2))} ${units[index]}`;
  };

  const formatExcelDate = (value?: string) => {
    if (!value) return 'Upload date unavailable';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
  };

  return (
    <div className="rounded-[32px] bg-[#e9e5df] p-3 sm:p-5">
      <motion.div
        className="flex min-h-[780px] flex-col overflow-hidden rounded-[30px] border border-slate-200 bg-white shadow-[0_30px_90px_rgba(15,23,42,0.16)]"
        initial={{ opacity: 0, y: 18 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: 'spring', stiffness: 120, damping: 16 }}
      >
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 px-5 py-4">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-200 bg-slate-50 shadow-sm">
              <Workflow className="h-5 w-5 text-slate-900" />
            </div>

            <div className="flex flex-wrap items-center gap-1 rounded-full bg-slate-50 p-1">
              {['Dashboards', 'Projects', 'Graph', 'Workflows'].map((tab) => {
                const active = tab === 'Workflows';
                return (
                  <button
                    key={tab}
                    type="button"
                    className={`rounded-full px-4 py-2 text-sm font-medium transition-colors ${
                      active ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                    }`}
                  >
                    {tab}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <p className="text-sm text-slate-500">{lastSavedLabel}</p>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="h-11 w-11 rounded-2xl border border-slate-200 bg-slate-50 text-slate-500 hover:bg-slate-100 hover:text-slate-700"
            >
              <MoreHorizontal className="h-4 w-4" />
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setShowPreview(true)}
              disabled={!genResult}
              className="h-11 rounded-2xl border-slate-200 px-5 text-slate-700 hover:bg-slate-50"
            >
              <Eye className="mr-2 h-4 w-4" />
              Preview
            </Button>
            <Button
              type="button"
              onClick={handleGenerate}
              disabled={primaryActionDisabled}
              className="h-11 rounded-2xl bg-blue-600 px-5 text-white shadow-[0_16px_40px_rgba(37,99,235,0.28)] hover:bg-blue-500"
            >
              {generating ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Running
                </>
              ) : (
                <>
                  <Sparkles className="mr-2 h-4 w-4" />
                  Submit
                </>
              )}
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-[#fbfaf8] px-5 py-4">
          <div className="flex items-center gap-1">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={onBack}
              disabled={!onBack}
              className="h-11 w-11 rounded-2xl text-slate-400 hover:bg-white hover:text-slate-600"
            >
              <ArrowLeft className="h-4 w-4" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              disabled
              className="h-11 w-11 rounded-2xl text-slate-300"
            >
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>

          <div className="relative min-w-[240px] flex-1">
            <Search className="absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              value={canvasSearchQuery}
              onChange={(event) => setCanvasSearchQuery(event.target.value)}
              placeholder="Search workflow nodes, stages, or selected assets"
              className="h-12 rounded-2xl border-slate-200 bg-white pl-11 text-sm shadow-sm"
            />
          </div>

          <div className="flex items-center gap-3">
            <Badge variant="outline" className="rounded-full border-slate-200 bg-white px-3 py-1 text-slate-600">
              {completedStageCount}/{stages.length} stages complete
            </Badge>
            <div className="flex items-center rounded-2xl bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => setCanvasView('graph')}
                className={`flex items-center gap-2 rounded-2xl px-4 py-2 text-sm font-medium transition-colors ${
                  canvasView === 'graph'
                    ? 'bg-white text-slate-900 shadow-sm'
                    : 'text-slate-500 hover:text-slate-700'
                }`}
              >
                <Workflow className="h-4 w-4" />
                Graph
              </button>
              <button
                type="button"
                onClick={() => setCanvasView('table')}
                className={`flex items-center gap-2 rounded-2xl px-4 py-2 text-sm font-medium transition-colors ${
                  canvasView === 'table'
                    ? 'bg-white text-slate-900 shadow-sm'
                    : 'text-slate-500 hover:text-slate-700'
                }`}
              >
                <Table2 className="h-4 w-4" />
                Table
              </button>
            </div>
          </div>
        </div>

        <div className="flex flex-1 min-h-0 flex-col lg:flex-row">
          <motion.div
            className="w-full border-b border-slate-200 bg-[#fcfbf8] lg:w-[410px] lg:border-b-0 lg:border-r"
            initial={{ opacity: 0, x: -18 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ type: 'spring', stiffness: 120, damping: 16, delay: 0.12 }}
          >
            <div className="flex h-full min-h-0 flex-col">
              <div className="border-b border-slate-200 bg-white px-5 py-4">
                <div className="flex items-start gap-3">
                  <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-900 text-white shadow-sm">
                    <Workflow className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">Workflow Sidebar</h2>
                    <p className="mt-1 text-sm text-slate-500">
                      Drag components onto the canvas, then connect the blocks.
                    </p>
                  </div>
                </div>
                <div className="mt-4 grid grid-cols-1 gap-2">
                  {DRAG_COMPONENTS.map((component) => (
                    <DraggableWorkflowCard key={component.id} component={component} />
                  ))}
                </div>
              </div>

              <div className="min-h-0 flex-1 overflow-hidden">
                <ConfigurationPanel
                  projectName={projectName}
                  setProjectName={setProjectName}
                  selectedProject={selectedProject}
                  projects={projects}
                  projLoading={projLoading}
                  onSelectProject={handleSelectProject}
                  onOpenProjectList={() => {
                    void loadProjects();
                  }}
                  onCreateProject={handleCreateProject}
                  onClearProject={handleClearProject}
                  projCreating={projCreating}
                  moduleName={moduleName}
                  setModuleName={setModuleName}
                  selectedModule={selectedModule}
                  modules={modules}
                  modLoading={modLoading}
                  onSelectModule={handleSelectModule}
                  onOpenModuleList={() => {
                    if (selectedProject) void loadModules(selectedProject.id);
                  }}
                  onCreateModule={handleCreateModule}
                  onClearModule={handleClearModule}
                  modCreating={modCreating}
                  moduleDisabled={!selectedProject}
                  tcName={tcName}
                  setTcName={setTcName}
                  selectedTC={selectedTC}
                  testCases={testCases}
                  tcLoading={tcLoading}
                  onSelectTC={handleSelectTC}
                  onOpenTCList={() => {
                    if (selectedModule) void loadTestCases(selectedModule.id);
                  }}
                  onCreateTC={handleCreateTC}
                  onClearTC={handleClearTC}
                  tcCreating={tcCreating}
                  tcDisabled={!selectedModule}
                  genMode={genMode}
                  setGenMode={setGenMode}
                  nlPrompt={nlPrompt}
                  setNlPrompt={setNlPrompt}
                  selectedBrdFiles={selectedBrdFiles}
                  onSelectFile={handleOpenFilePanel}
                  onClearSelectedFiles={handleClearSelectedBrdFiles}
                  onGenerate={handleGenerate}
                  generating={generating}
                  genDisabled={!selectedModule || (genMode === 'manual' && !selectedTC)}
                  selectedAiModel={selectedAiModel}
                  setSelectedAiModel={setSelectedAiModel}
                  openaiModels={OPENAI_MODEL_OPTIONS}
                />
              </div>
            </div>
          </motion.div>

          <motion.div
            className="min-h-0 min-w-0 flex-1 bg-[#f7f5f1]"
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ type: 'spring', stiffness: 120, damping: 16, delay: 0.2 }}
          >
            <OrchestrationCanvas
              stages={stages}
              viewMode={canvasView}
              searchQuery={canvasSearchQuery}
              selectedProject={selectedProject}
              selectedModule={selectedModule}
              selectedTC={selectedTC}
              genMode={genMode}
              nlPrompt={nlPrompt}
              selectedBrdFiles={selectedBrdFiles}
              selectedAiModel={selectedAiModel}
              generating={generating}
              genResult={genResult}
              savedCount={savedCount}
              saveError={saveError}
              onSetGenMode={setGenMode}
              onOpenFilePanel={handleOpenFilePanel}
              onGenerate={handleGenerate}
              onBlockSelect={handleCanvasBlockSelect}
            />
          </motion.div>
        </div>
      </motion.div>

      <Dialog open={canvasPicker !== null} onOpenChange={(open) => !open && setCanvasPicker(null)}>
        <DialogContent className="bg-white sm:max-w-xl">
          <DialogHeader>
            <DialogTitle className="text-gray-900">
              {canvasPicker === 'project'
                ? 'Select Project'
                : canvasPicker === 'module'
                  ? 'Select Module'
                  : 'Select Testcase'}
            </DialogTitle>
            <DialogDescription>
              This selection updates the dropped workflow block on the canvas.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={canvasPickerSearch}
                onChange={(event) => setCanvasPickerSearch(event.target.value)}
                placeholder="Search..."
                className="bg-slate-50 pl-10"
              />
            </div>

            <div className="max-h-[360px] space-y-2 overflow-y-auto">
              {canvasPicker === 'project' && projLoading ? (
                <div className="flex items-center justify-center py-8 text-sm text-slate-500">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading projects...
                </div>
              ) : canvasPicker === 'module' && modLoading ? (
                <div className="flex items-center justify-center py-8 text-sm text-slate-500">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading modules...
                </div>
              ) : canvasPicker === 'testcase' && tcLoading ? (
                <div className="flex items-center justify-center py-8 text-sm text-slate-500">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading testcases...
                </div>
              ) : canvasPicker === 'project' ? (
                filteredCanvasProjects.length === 0 ? (
                  <div className="py-8 text-center text-sm text-slate-500">No projects found.</div>
                ) : (
                  filteredCanvasProjects.map((project) => (
                    <button
                      key={project.id}
                      type="button"
                      onClick={() => {
                        handleSelectProject(project);
                        setCanvasPicker(null);
                      }}
                      className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-left transition-colors hover:bg-blue-50"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-slate-900">{projDisplayName(project)}</p>
                        <p className="truncate text-xs text-slate-500">{project.description || 'Existing project'}</p>
                      </div>
                      <Badge className="bg-blue-600 text-white hover:bg-blue-600">Select</Badge>
                    </button>
                  ))
                )
              ) : canvasPicker === 'module' ? (
                filteredCanvasModules.length === 0 ? (
                  <div className="py-8 text-center text-sm text-slate-500">No modules found.</div>
                ) : (
                  filteredCanvasModules.map((module) => (
                    <button
                      key={module.id}
                      type="button"
                      onClick={() => {
                        handleSelectModule(module);
                        setCanvasPicker(null);
                      }}
                      className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-left transition-colors hover:bg-blue-50"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-slate-900">{modDisplayName(module)}</p>
                        <p className="truncate text-xs text-slate-500">{module.description || 'Module in selected project'}</p>
                      </div>
                      <Badge className="bg-blue-600 text-white hover:bg-blue-600">Select</Badge>
                    </button>
                  ))
                )
              ) : filteredCanvasTestCases.length === 0 ? (
                <div className="py-8 text-center text-sm text-slate-500">No testcases found.</div>
              ) : (
                filteredCanvasTestCases.map((testCase) => (
                  <button
                    key={testCase.id}
                    type="button"
                    onClick={() => {
                      handleSelectTC(testCase);
                      setCanvasPicker(null);
                    }}
                    className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-left transition-colors hover:bg-blue-50"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-slate-900">{tcDisplayName(testCase)}</p>
                      <p className="truncate text-xs text-slate-500">
                        {testCase.testcase_id || testCase.tc_id || testCase.priority || 'Existing testcase'}
                      </p>
                    </div>
                    <Badge className="bg-blue-600 text-white hover:bg-blue-600">Select</Badge>
                  </button>
                ))
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={isCanvasModelPickerOpen} onOpenChange={setIsCanvasModelPickerOpen}>
        <DialogContent className="bg-white sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="text-gray-900">Select AI Model</DialogTitle>
            <DialogDescription>Choose the model connected to the testcase block.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            {OPENAI_MODEL_OPTIONS.map((model) => (
              <button
                key={model.value}
                type="button"
                onClick={() => {
                  setSelectedAiModel(model.value);
                  setIsCanvasModelPickerOpen(false);
                }}
                className={`flex w-full items-center justify-between rounded-xl border p-3 text-left transition-colors ${
                  selectedAiModel === model.value
                    ? 'border-blue-300 bg-blue-50 text-blue-900'
                    : 'border-slate-200 bg-slate-50 text-slate-800 hover:bg-blue-50'
                }`}
              >
                <span className="text-sm font-semibold">{model.label}</span>
                {selectedAiModel === model.value && <Badge className="bg-blue-600 text-white hover:bg-blue-600">Selected</Badge>}
              </button>
            ))}
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={isValuesDialogOpen} onOpenChange={setIsValuesDialogOpen}>
        <DialogContent className="bg-white sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="text-gray-900">Select Values From Excel</DialogTitle>
            <DialogDescription>
              Showing Excel values added through the Development phase Select Excel Values flow.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-5">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <p className="text-sm font-semibold text-slate-900">
                {selectedTC ? tcDisplayName(selectedTC) : 'No testcase selected'}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {selectedTC
                  ? 'Choose an uploaded Excel file and sheet/page, then map it to this testcase.'
                  : 'Select or connect a testcase block first before mapping values.'}
              </p>
            </div>

            {excelValuesLoading ? (
              <div className="flex items-center justify-center py-10 text-sm text-slate-500">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Loading Excel values...
              </div>
            ) : excelValuesError ? (
              <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
                {excelValuesError}
              </div>
            ) : (
              <>
                <section>
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-slate-900">Uploaded Excel Files</h3>
                    <Badge variant="outline" className="border-emerald-200 bg-emerald-50 text-emerald-700">
                      {excelValueFiles.length} file{excelValueFiles.length === 1 ? '' : 's'}
                    </Badge>
                  </div>

                  {excelValueFiles.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center">
                      <FileSpreadsheet className="mx-auto h-8 w-8 text-slate-300" />
                      <p className="mt-2 text-sm font-medium text-slate-700">No uploaded Excel files found</p>
                    </div>
                  ) : (
                    <div className="max-h-64 space-y-2 overflow-y-auto">
                      {excelValueFiles.map((file) => {
                        const isSelected = selectedExcelValueFileId === file.id;
                        const isMappedFile = mappedExcelValues.excelFileId === file.id;
                        const displayName = file.original_name || file.file_name || `Excel file ${file.id}`;
                        return (
                          <button
                            key={file.id}
                            type="button"
                            onClick={() => handleExcelValueFileSelect(file.id)}
                            className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left transition-colors ${
                              isSelected
                                ? 'border-blue-300 bg-blue-50'
                                : isMappedFile
                                  ? 'border-emerald-300 bg-emerald-50'
                                  : 'border-slate-200 bg-white hover:bg-slate-50'
                            }`}
                          >
                            <div className="flex min-w-0 items-center gap-3">
                              <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                                isSelected ? 'bg-blue-100 text-blue-700' : 'bg-emerald-100 text-emerald-700'
                              }`}>
                                <FileSpreadsheet className="h-5 w-5" />
                              </div>
                              <div className="min-w-0">
                                <p className="truncate text-sm font-semibold text-slate-900">{displayName}</p>
                                <p className="truncate text-xs text-slate-500">
                                  {formatExcelFileSize(file.file_size)} - {formatExcelDate(file.uploaded_at)}
                                </p>
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              {isMappedFile && <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">Mapped</Badge>}
                              {isSelected && <Badge className="bg-blue-600 text-white hover:bg-blue-600">Selected</Badge>}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </section>

                <section>
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-slate-900">Select Sheet / Page</h3>
                    <Badge variant="outline" className="border-sky-200 bg-sky-50 text-sky-700">
                      {excelValueSheets.length} sheet{excelValueSheets.length === 1 ? '' : 's'}
                    </Badge>
                  </div>

                  {!selectedExcelValueFileId ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center">
                      <FileSpreadsheet className="mx-auto h-8 w-8 text-slate-300" />
                      <p className="mt-2 text-sm font-medium text-slate-700">Select an uploaded Excel file first</p>
                    </div>
                  ) : excelSheetsLoading ? (
                    <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-8 text-sm text-slate-500">
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      Loading sheets...
                    </div>
                  ) : excelValueSheets.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center">
                      <FileSpreadsheet className="mx-auto h-8 w-8 text-slate-300" />
                      <p className="mt-2 text-sm font-medium text-slate-700">No sheets found in this Excel file</p>
                    </div>
                  ) : (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {excelValueSheets.map((sheetName) => {
                        const active = selectedExcelValueSheet === sheetName;
                        const isMappedSheet =
                          mappedExcelValues.excelFileId === selectedExcelValueFileId &&
                          mappedExcelValues.excelSheetName === sheetName;
                        return (
                          <button
                            key={sheetName}
                            type="button"
                            onClick={() => setSelectedExcelValueSheet(sheetName)}
                            className={`rounded-xl border p-3 text-left transition-colors ${
                              active
                                ? 'border-sky-300 bg-sky-50'
                                : 'border-slate-200 bg-white'
                            }`}
                          >
                            <div className="flex items-start justify-between gap-3">
                              <div className="min-w-0">
                                <p className="truncate text-sm font-semibold text-slate-900">{sheetName}</p>
                                <p className="mt-1 text-xs text-slate-500">Excel sheet/page</p>
                              </div>
                              <div className="flex shrink-0 flex-col items-end gap-1">
                                {active && <Badge className="bg-sky-600 text-white hover:bg-sky-600">Selected</Badge>}
                                {isMappedSheet && <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">Mapped</Badge>}
                              </div>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </section>

                {mappedExcelValues.found && (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
                    Current testcase mapping: <span className="font-semibold">{mappedExcelValues.excelSheetName}</span>
                    {mappedExcelValues.dataSets > 0 && (
                      <span> with {mappedExcelValues.dataSets} dataset{mappedExcelValues.dataSets === 1 ? '' : 's'}</span>
                    )}
                  </div>
                )}

                <Button
                  type="button"
                  onClick={() => {
                    void handleMapExcelValueToTestcase();
                  }}
                  disabled={!selectedTC || !selectedExcelValueFileId || !selectedExcelValueSheet || excelValueMapping}
                  className="w-full bg-blue-600 text-white hover:bg-blue-700"
                >
                  {excelValueMapping ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <Link2 className="mr-2 h-4 w-4" />
                  )}
                  Map / Connect Sheet To Testcase
                </Button>
              </>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
              <Button variant="outline" onClick={() => setIsValuesDialogOpen(false)}>
                Close
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  void loadExcelValueOptions();
                }}
                disabled={excelValuesLoading}
              >
                {excelValuesLoading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                Refresh
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <Sheet open={showFilePanel} onOpenChange={setShowFilePanel}>
        <SheetContent className="w-[400px] bg-white sm:w-[540px]">
          <SheetHeader>
            <SheetTitle className="text-gray-900">Select Requirement &amp; Feasibility Documents</SheetTitle>
            <p className="text-sm text-gray-600">
              Choose from the same documents uploaded in Requirements &amp; Feasibility Analysis.
            </p>
          </SheetHeader>

          <div className="mt-6 space-y-4">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
              <Input
                placeholder="Search uploaded documents..."
                value={brdSearchTerm}
                onChange={(event) => setBrdSearchTerm(event.target.value)}
                className="bg-gray-50 pl-10"
              />
            </div>

            <div className="flex items-center space-x-2">
              <Filter className="h-4 w-4 text-gray-400" />
              <select
                value={brdFilterUploadMode}
                onChange={(event) => setBrdFilterUploadMode(event.target.value)}
                className="flex-1 rounded-md border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-900"
              >
                <option value="all">All Types</option>
                <option value="brd-generation">BRD Test Generation [AI]</option>
                <option value="direct-implementation">Direct Test Implementation</option>
              </select>
            </div>

            <div className="flex items-center space-x-2">
              <Filter className="h-4 w-4 text-gray-400" />
              <select
                value={brdFilterType}
                onChange={(event) => setBrdFilterType(event.target.value)}
                className="flex-1 rounded-md border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-900"
              >
                <option value="all">All Formats</option>
                <option value="document">Documents (.doc, .docx)</option>
                <option value="pdf">PDF Files</option>
                <option value="excel">Excel Files</option>
              </select>
            </div>

            <div className="flex items-center justify-between rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-600">
              <span>
                Showing {filteredBrdFiles.length} of {brdFiles.length} uploaded document{brdFiles.length !== 1 ? 's' : ''}
              </span>
              {selectedBrdFiles.length > 0 && (
                <span className="font-medium text-blue-700">{selectedBrdFiles.length} selected</span>
              )}
            </div>
          </div>

          {selectedBrdFiles.length > 0 && (
            <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50 p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-blue-900">
                  {selectedBrdFiles.length} file{selectedBrdFiles.length !== 1 ? 's' : ''} selected
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={handleClearSelectedBrdFiles}
                  className="text-blue-600 hover:text-blue-800"
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}

          <div className="mt-6 max-h-[400px] space-y-3 overflow-y-auto">
            {brdLoading ? (
              <div className="flex items-center justify-center py-8 text-gray-600">
                <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                Loading uploaded documents...
              </div>
            ) : filteredBrdFiles.length === 0 ? (
              <div className="py-8 text-center">
                <FileText className="mx-auto mb-4 h-12 w-12 text-gray-400" />
                <p className="text-gray-600">
                  {brdFiles.length === 0
                    ? 'No uploaded documents are available yet'
                    : 'No uploaded documents match the current filters'}
                </p>
              </div>
            ) : (
              filteredBrdFiles.map((file) => (
                <div
                  key={file.id}
                  className={`flex cursor-pointer items-center justify-between rounded-lg border p-3 transition-all ${
                    selectedBrdFiles.some((selectedFile) => selectedFile.id === file.id)
                      ? 'border-blue-300 bg-blue-50'
                      : 'border-gray-200 bg-gray-50 hover:bg-gray-100'
                  }`}
                  onClick={() => handleBrdFileSelect(file)}
                >
                  <div className="flex flex-1 items-center space-x-3">
                    <div
                      className={`flex h-8 w-8 items-center justify-center rounded-full ${
                        file.file_type === 'document'
                          ? 'bg-blue-100 text-blue-600'
                          : file.file_type === 'pdf'
                            ? 'bg-red-100 text-red-600'
                            : 'bg-green-100 text-green-600'
                      }`}
                    >
                      <FileText className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-gray-900">{file.filename}</p>
                      {file.original_name && file.original_name !== file.filename && (
                        <p className="truncate text-sm text-gray-600">{file.original_name}</p>
                      )}
                      <div className="mt-1 flex items-center space-x-2">
                        <span className="text-xs text-gray-500">{getUploadModeLabel(file.upload_mode || file.type)}</span>
                        <span className="text-xs uppercase text-gray-500">{file.file_type}</span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center space-x-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={(event) => {
                        event.stopPropagation();
                        void handleBrdDownload(file.id, file.original_name || file.filename);
                      }}
                      className="text-gray-600 hover:text-gray-900"
                    >
                      <Download className="h-4 w-4" />
                    </Button>
                    {selectedBrdFiles.some((selectedFile) => selectedFile.id === file.id) && (
                      <div className="flex h-5 w-5 items-center justify-center rounded-full bg-blue-600">
                        <div className="h-2 w-2 rounded-full bg-white" />
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="mt-6 flex justify-end space-x-2">
            <Button variant="outline" onClick={() => setShowFilePanel(false)}>
              Cancel
            </Button>
            <Button
              disabled={selectedBrdFiles.length === 0}
              onClick={() => setShowFilePanel(false)}
              className="bg-blue-600 hover:bg-blue-700"
            >
              Use Selected Documents ({selectedBrdFiles.length})
            </Button>
          </div>
        </SheetContent>
      </Sheet>

      <Dialog open={isBatchModelSelectionOpen} onOpenChange={setIsBatchModelSelectionOpen}>
        <DialogContent className="bg-white sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="text-gray-900">Choose OpenAI Model</DialogTitle>
            <DialogDescription>
              BRD Test Generation [AI] uses the selected model only for this generation run.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium text-gray-900">Model</label>
              <select
                value={selectedAiModel}
                onChange={(event) => setSelectedAiModel(event.target.value)}
                className="w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900"
              >
                {OPENAI_MODEL_OPTIONS.map((model) => (
                  <option key={model.value} value={model.value}>
                    {model.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
              Selected files: {selectedBrdFiles.length}
            </div>
            <div className="flex justify-end space-x-2">
              <Button variant="outline" onClick={() => setIsBatchModelSelectionOpen(false)}>
                Cancel
              </Button>
              <Button
                onClick={async () => {
                  setIsBatchModelSelectionOpen(false);
                  setGenerating(true);
                  setSavedCount(null);
                  setSaveError(null);
                  try {
                    await executeBatchFileGeneration({
                      selectedUploadMode: 'brd-generation',
                      generationMode: 'ai',
                    });
                  } catch (error: any) {
                    updStage('generation', { status: 'error', detail: error.message || 'AI generation failed' });
                    toast({ title: 'Generation Failed', description: error.message || 'AI generation failed', variant: 'destructive' });
                  } finally {
                    setGenerating(false);
                  }
                }}
                className="bg-blue-600 hover:bg-blue-700"
              >
                Start Generation
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <PreviewModal
        open={showPreview}
        onClose={() => setShowPreview(false)}
        result={genResult}
        onSave={handleSaveSteps}
        saving={saving}
        savedCount={savedCount}
        saveError={saveError}
      />

      {/* Human-in-the-loop Checkpoint Dialog */}
      {pendingCheckpoint && (
        <Dialog open={!!pendingCheckpoint} onOpenChange={() => setPendingCheckpoint(null)}>
          <DialogContent className="max-w-md">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <span className="relative flex h-2.5 w-2.5">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-60" />
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-amber-500" />
                </span>
                Workflow Paused — Human Review Required
              </DialogTitle>
              <DialogDescription>
                The AI workflow has paused at a checkpoint and requires your decision before continuing.
              </DialogDescription>
            </DialogHeader>
            <div className="rounded-lg border border-border/40 bg-muted/30 p-3 text-sm space-y-1">
              <p><span className="font-medium">Checkpoint:</span> {pendingCheckpoint.checkpoint_id || 'N/A'}</p>
              {pendingCheckpoint.description && <p className="text-muted-foreground">{pendingCheckpoint.description}</p>}
            </div>
            <DialogFooter className="gap-2">
              <Button
                variant="outline"
                onClick={async () => {
                  await fetch(buildApiUrl(`/api/workflows/checkpoints/${pendingCheckpoint.checkpoint_id}/decide`), {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ decision: 'reject' }),
                  });
                  setPendingCheckpoint(null);
                  toast({ title: 'Checkpoint rejected', description: 'Workflow was stopped.' });
                }}
              >
                Reject
              </Button>
              <Button
                className="bg-primary text-primary-foreground"
                onClick={async () => {
                  await fetch(buildApiUrl(`/api/workflows/checkpoints/${pendingCheckpoint.checkpoint_id}/decide`), {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ decision: 'approve' }),
                  });
                  setPendingCheckpoint(null);
                  toast({ title: 'Checkpoint approved', description: 'Workflow is continuing.' });
                }}
              >
                Approve & Continue
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
};

export default AIWorkflowGeneration;
