import React, { useMemo } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
import { motion } from '@/components/ui/motion';
import {
  Brain,
  CheckCircle2,
  Circle,
  Database,
  FileText,
  Loader2,
  MoreHorizontal,
  PenTool,
  Play,
  Save,
  Sparkles,
  TestTube,
  Upload,
  X,
} from 'lucide-react';
import type {
  AIGenerationResult,
  BRDFile,
  Module,
  Project,
  TestCase,
  WorkflowStage,
} from '@/services/aiWorkflowService';

type GenerationMode = 'manual' | 'file';
type CanvasView = 'graph' | 'table';

interface OrchestrationCanvasProps {
  stages: WorkflowStage[];
  viewMode: CanvasView;
  searchQuery: string;
  selectedProject: Project | null;
  selectedModule: Module | null;
  selectedTC: TestCase | null;
  genMode: GenerationMode;
  nlPrompt: string;
  selectedBrdFiles: BRDFile[];
  selectedAiModel: string;
  generating: boolean;
  genResult: AIGenerationResult | null;
  savedCount: number | null;
  saveError: string | null;
  onSetGenMode: (mode: GenerationMode) => void;
  onOpenFilePanel: () => void;
  onGenerate: () => void;
}

type NodeStatus = WorkflowStage['status'];
type NodeTone = 'teal' | 'blue' | 'violet' | 'amber' | 'slate' | 'green';

interface GraphNode {
  id: string;
  title: string;
  subtitle: string;
  detail?: string;
  bodyTitle?: string;
  bodyValue?: string;
  status: NodeStatus;
  tone: NodeTone;
  x: number;
  y: number;
  w: number;
  h: number;
  icon: React.ComponentType<{ className?: string }>;
}

const toneStyles: Record<NodeTone, { tile: string; badge: string; detail: string }> = {
  teal: {
    tile: 'bg-cyan-500 text-white',
    badge: 'bg-cyan-50 text-cyan-700 border-cyan-200',
    detail: 'bg-cyan-50 text-cyan-800',
  },
  blue: {
    tile: 'bg-blue-500 text-white',
    badge: 'bg-blue-50 text-blue-700 border-blue-200',
    detail: 'bg-blue-50 text-blue-800',
  },
  violet: {
    tile: 'bg-violet-500 text-white',
    badge: 'bg-violet-50 text-violet-700 border-violet-200',
    detail: 'bg-violet-50 text-violet-800',
  },
  amber: {
    tile: 'bg-amber-500 text-white',
    badge: 'bg-amber-50 text-amber-700 border-amber-200',
    detail: 'bg-amber-50 text-amber-800',
  },
  slate: {
    tile: 'bg-slate-500 text-white',
    badge: 'bg-slate-100 text-slate-600 border-slate-200',
    detail: 'bg-slate-100 text-slate-700',
  },
  green: {
    tile: 'bg-emerald-500 text-white',
    badge: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    detail: 'bg-emerald-50 text-emerald-800',
  },
};

const statusTone: Record<NodeStatus, string> = {
  pending: 'text-slate-400',
  'in-progress': 'text-blue-600',
  complete: 'text-emerald-600',
  error: 'text-rose-600',
};

function StatusIcon({ status }: { status: NodeStatus }) {
  if (status === 'complete') {
    return <CheckCircle2 className="h-4 w-4 text-emerald-600" />;
  }
  if (status === 'in-progress') {
    return <Loader2 className="h-4 w-4 animate-spin text-blue-600" />;
  }
  if (status === 'error') {
    return <X className="h-4 w-4 text-rose-600" />;
  }
  return <Circle className="h-4 w-4 text-slate-300" />;
}

function StatusLabel({ status }: { status: NodeStatus }) {
  const label =
    status === 'in-progress'
      ? 'In progress'
      : status === 'complete'
        ? 'Complete'
        : status === 'error'
          ? 'Error'
          : 'Pending';

  return (
    <span className={`text-xs font-medium ${statusTone[status]}`}>
      {label}
    </span>
  );
}

function GraphNodeCard({
  node,
  dimmed,
}: {
  node: GraphNode;
  dimmed: boolean;
}) {
  const styles = toneStyles[node.tone];
  const Icon = node.icon;

  return (
    <motion.div
      initial={{ opacity: 0, y: 24 }}
      animate={{ opacity: dimmed ? 0.35 : 1, y: 0 }}
      transition={{ type: 'spring', stiffness: 130, damping: 16 }}
      className="absolute overflow-hidden rounded-[28px] border border-slate-200 bg-white shadow-[0_18px_40px_rgba(15,23,42,0.06)]"
      style={{ left: node.x, top: node.y, width: node.w, minHeight: node.h }}
    >
      <div className="flex items-start gap-4 p-5">
        <div className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl ${styles.tile}`}>
          <Icon className="h-6 w-6" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="truncate text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">
                {node.id === 'start' ? 'Starting Point' : 'Workflow node'}
              </p>
              <h3 className="mt-1 truncate text-[20px] font-semibold text-slate-900">{node.title}</h3>
              <p className="mt-1 truncate text-sm text-slate-500">{node.subtitle}</p>
            </div>
            <button
              type="button"
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-100 text-slate-400 transition-colors hover:bg-slate-50 hover:text-slate-600"
            >
              <MoreHorizontal className="h-4 w-4" />
            </button>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Badge variant="outline" className={`rounded-full ${styles.badge}`}>
              <StatusIcon status={node.status} />
              <span className="ml-1">{node.status === 'in-progress' ? 'Running' : node.status === 'complete' ? 'Ready' : node.status === 'error' ? 'Action needed' : 'Waiting'}</span>
            </Badge>
            {node.detail && (
              <Badge variant="outline" className="rounded-full border-slate-200 bg-slate-50 text-slate-600">
                {node.detail}
              </Badge>
            )}
          </div>
        </div>
      </div>

      {(node.bodyTitle || node.bodyValue) && (
        <div className="border-t border-slate-100 px-5 py-4">
          {node.bodyTitle && <p className="text-base font-semibold text-slate-900">{node.bodyTitle}</p>}
          {node.bodyValue && (
            <div className={`mt-2 inline-flex max-w-full items-center rounded-2xl px-3 py-2 text-sm ${styles.detail}`}>
              <span className="truncate">{node.bodyValue}</span>
            </div>
          )}
        </div>
      )}
    </motion.div>
  );
}

function ConnectorSvg() {
  return (
    <svg
      className="pointer-events-none absolute inset-0 h-full w-full"
      viewBox="0 0 1100 760"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
    >
      {[
        'M290 135H350',
        'M610 135H660',
        'M480 190V220H510V250',
        'M790 190V220H650V250',
        'M440 440V480H220V520',
        'M510 440V520',
        'M650 580H690',
      ].map((path, index) => (
        <path
          key={index}
          d={path}
          stroke="#CBD5E1"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
    </svg>
  );
}

function PlusMarker({ left, top }: { left: number; top: number }) {
  return (
    <div
      className="absolute flex h-11 w-11 items-center justify-center rounded-2xl border border-slate-200 bg-white text-slate-400 shadow-[0_10px_30px_rgba(15,23,42,0.06)]"
      style={{ left, top }}
    >
      <span className="text-xl leading-none">+</span>
    </div>
  );
}

export function OrchestrationCanvas({
  stages,
  viewMode,
  searchQuery,
  selectedProject,
  selectedModule,
  selectedTC,
  genMode,
  nlPrompt,
  selectedBrdFiles,
  selectedAiModel,
  generating,
  genResult,
  savedCount,
  saveError,
  onSetGenMode,
  onOpenFilePanel,
  onGenerate,
}: OrchestrationCanvasProps) {
  const projectName = selectedProject?.name || selectedProject?.project_name || 'Choose project';
  const moduleName = selectedModule?.module_name || 'Choose module';
  const testCaseName = selectedTC?.name || selectedTC?.test_case_name || 'Select or create a test case';
  const searchNeedle = searchQuery.trim().toLowerCase();
  const finishedCount = stages.filter((stage) => stage.status === 'complete').length;

  const getStageStatus = (id: string): NodeStatus =>
    stages.find((stage) => stage.id === id)?.status ?? 'pending';

  const manualReady = genMode === 'manual' && nlPrompt.trim().length > 0;
  const docsReady = genMode === 'file' && selectedBrdFiles.length > 0;
  const decisionStatus: NodeStatus = !selectedModule
    ? 'pending'
    : manualReady || docsReady
      ? 'complete'
      : 'in-progress';

  const decisionValue =
    genMode === 'manual'
      ? nlPrompt.trim() || 'Describe the flow in natural language.'
      : selectedBrdFiles.length > 0
        ? `${selectedBrdFiles.length} document${selectedBrdFiles.length === 1 ? '' : 's'} selected`
        : 'Pick requirement documents from the library.';

  const generationDetail =
    genResult
      ? `${genResult.steps.length} steps generated`
      : generating
        ? 'Analyzing current workflow input'
        : `Model: ${selectedAiModel}`;

  const persistenceDetail =
    saveError
      ? saveError
      : savedCount !== null
        ? `${savedCount} steps stored`
        : 'Writes generated output into QA-talyst';

  const graphNodes = useMemo<GraphNode[]>(
    () => [
      {
        id: 'start',
        title: 'Starting Point',
        subtitle: 'Open the AI workflow builder',
        detail: 'Always ready',
        bodyTitle: 'Builder context',
        bodyValue: 'Define the target workspace and choose the AI input path.',
        status: 'complete',
        tone: 'teal',
        x: 40,
        y: 80,
        w: 250,
        h: 172,
        icon: Sparkles,
      },
      {
        id: 'project',
        title: 'Project',
        subtitle: projectName,
        detail: selectedProject ? 'Workspace selected' : 'Select one',
        bodyTitle: 'Workspace target',
        bodyValue: selectedProject?.description || 'Projects anchor the generated assets and downstream modules.',
        status: getStageStatus('project'),
        tone: 'blue',
        x: 350,
        y: 80,
        w: 260,
        h: 172,
        icon: Database,
      },
      {
        id: 'module',
        title: 'Module',
        subtitle: moduleName,
        detail: selectedModule ? 'Module selected' : 'Waiting for project',
        bodyTitle: 'Execution scope',
        bodyValue: selectedModule?.description || 'Modules group the test cases and AI runs for a feature area.',
        status: getStageStatus('module'),
        tone: 'blue',
        x: 660,
        y: 80,
        w: 260,
        h: 172,
        icon: TestTube,
      },
      {
        id: 'decision',
        title: genMode === 'manual' ? 'Manual Prompt' : 'Requirement Documents',
        subtitle: genMode === 'manual' ? 'Natural-language authoring path' : 'Document-driven authoring path',
        detail: genMode === 'manual' ? 'Prompt path' : 'Document path',
        bodyTitle: genMode === 'manual' ? 'Prompt readiness' : 'Document readiness',
        bodyValue: decisionValue,
        status: decisionStatus,
        tone: 'violet',
        x: 350,
        y: 250,
        w: 320,
        h: 206,
        icon: Brain,
      },
      {
        id: 'testcase',
        title: selectedTC ? 'Test Case' : 'Target Test Case',
        subtitle: testCaseName,
        detail: selectedTC ? (selectedTC.testcase_id || selectedTC.tc_id || 'Selected') : genMode === 'file' ? 'Optional for batch mode' : 'Required',
        bodyTitle: selectedTC ? 'Generation target' : 'Batch rule',
        bodyValue: selectedTC
          ? 'Generated steps will be written back to this selected test case.'
          : genMode === 'file'
            ? 'If no test case is selected, the workflow can create new cases from the selected documents.'
            : 'Create or select a test case before generating manual AI steps.',
        status: getStageStatus('testcase'),
        tone: 'amber',
        x: 90,
        y: 520,
        w: 260,
        h: 178,
        icon: FileText,
      },
      {
        id: 'generation',
        title: 'AI Generation',
        subtitle: generating ? 'Running the orchestration pipeline' : generationDetail,
        detail: selectedAiModel,
        bodyTitle: genResult ? 'Latest result' : 'Engine selection',
        bodyValue: genResult
          ? `${Math.round(genResult.confidence_score * 100)}% confidence using ${genResult.model_used}`
          : 'The selected model is applied when the workflow is submitted.',
        status: getStageStatus('generation'),
        tone: 'blue',
        x: 390,
        y: 520,
        w: 260,
        h: 178,
        icon: Play,
      },
      {
        id: 'persistence',
        title: 'Persist Output',
        subtitle: savedCount !== null ? `${savedCount} step${savedCount === 1 ? '' : 's'} saved` : 'Awaiting generated output',
        detail: saveError ? 'Needs attention' : 'Database sync',
        bodyTitle: saveError ? 'Save error' : 'Persistence',
        bodyValue: persistenceDetail,
        status: getStageStatus('persistence'),
        tone: saveError ? 'amber' : 'green',
        x: 690,
        y: 520,
        w: 280,
        h: 178,
        icon: Save,
      },
    ],
    [
      decisionStatus,
      decisionValue,
      genMode,
      generating,
      genResult,
      getStageStatus,
      moduleName,
      persistenceDetail,
      projectName,
      saveError,
      savedCount,
      selectedAiModel,
      selectedModule,
      selectedProject,
      selectedTC,
      testCaseName,
    ],
  );

  const visibleNodes = graphNodes.filter((node) => {
    if (!searchNeedle) return true;
    const haystack = `${node.title} ${node.subtitle} ${node.detail || ''} ${node.bodyTitle || ''} ${node.bodyValue || ''}`.toLowerCase();
    return haystack.includes(searchNeedle);
  });

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-200 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-white shadow-sm">
              <Sparkles className="h-5 w-5 text-blue-600" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                {viewMode === 'graph' ? 'Workflow graph' : 'Workflow table'}
              </h2>
              <p className="text-sm text-slate-500">
                {visibleNodes.length} visible node{visibleNodes.length === 1 ? '' : 's'} in the current builder view
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="min-w-[180px]">
              <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
                <span>Workflow progress</span>
                <span>{finishedCount}/{stages.length}</span>
              </div>
              <Progress value={(finishedCount / stages.length) * 100} className="h-2 bg-slate-200" />
            </div>
            <Badge variant="outline" className="rounded-full border-slate-200 bg-white text-slate-600">
              {genMode === 'manual' ? 'Prompt path' : 'Document path'}
            </Badge>
          </div>
        </div>
      </div>

      {viewMode === 'table' ? (
        <div className="flex-1 overflow-auto p-5">
          <div className="overflow-hidden rounded-[28px] border border-slate-200 bg-white shadow-[0_14px_32px_rgba(15,23,42,0.05)]">
            <table className="w-full text-left">
              <thead className="bg-slate-50">
                <tr>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Stage</th>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Status</th>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Detail</th>
                </tr>
              </thead>
              <tbody>
                {stages
                  .filter((stage) => {
                    if (!searchNeedle) return true;
                    return `${stage.label} ${stage.detail || ''}`.toLowerCase().includes(searchNeedle);
                  })
                  .map((stage) => (
                    <tr key={stage.id} className="border-t border-slate-100">
                      <td className="px-5 py-4 text-sm font-semibold text-slate-900">{stage.label}</td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <StatusIcon status={stage.status} />
                          <StatusLabel status={stage.status} />
                        </div>
                      </td>
                      <td className="px-5 py-4 text-sm text-slate-600">
                        {stage.detail || 'Waiting for configuration'}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="relative flex-1 overflow-auto bg-[#f7f5f1]">
          <div
            className="relative min-h-full min-w-[1100px]"
            style={{
              backgroundImage: 'radial-gradient(circle at 1px 1px, rgba(148, 163, 184, 0.24) 1px, transparent 0)',
              backgroundSize: '24px 24px',
            }}
          >
            <div className="absolute left-10 top-8">
              <Badge className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500 shadow-sm hover:bg-white">
                Starting point
              </Badge>
            </div>

            <ConnectorSvg />

            {graphNodes.map((node) => {
              const dimmed =
                !!searchNeedle &&
                !`${node.title} ${node.subtitle} ${node.detail || ''} ${node.bodyTitle || ''} ${node.bodyValue || ''}`
                  .toLowerCase()
                  .includes(searchNeedle);

              return <GraphNodeCard key={node.id} node={node} dimmed={dimmed} />;
            })}

            <PlusMarker left={314} top={114} />
            <PlusMarker left={628} top={114} />
            <PlusMarker left={198} top={474} />
            <PlusMarker left={665} top={560} />

            <div className="absolute right-10 top-[300px] flex items-center">
              <button
                type="button"
                className="mr-3 flex h-14 w-14 items-center justify-center rounded-2xl border-2 border-blue-400 bg-white text-blue-600 shadow-[0_16px_40px_rgba(59,130,246,0.18)]"
              >
                <span className="text-3xl leading-none">+</span>
              </button>
              <div className="w-64 rounded-[28px] border border-slate-200 bg-white p-4 shadow-[0_24px_48px_rgba(15,23,42,0.12)]">
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={() => onSetGenMode('manual')}
                    className="flex w-full items-center gap-3 rounded-2xl border border-slate-200 px-3 py-3 text-left transition-colors hover:bg-slate-50"
                  >
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-100 text-slate-600">
                      <PenTool className="h-4 w-4" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-slate-900">Manual Prompt</p>
                      <p className="text-xs text-slate-500">Switch the workflow to prompt-driven authoring.</p>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onSetGenMode('file');
                      onOpenFilePanel();
                    }}
                    className="flex w-full items-center gap-3 rounded-2xl border border-slate-200 px-3 py-3 text-left transition-colors hover:bg-slate-50"
                  >
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-100 text-slate-600">
                      <Upload className="h-4 w-4" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-slate-900">Requirement Docs</p>
                      <p className="text-xs text-slate-500">Choose BRDs and feasibility files for AI generation.</p>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={onGenerate}
                    className="flex w-full items-center gap-3 rounded-2xl border border-blue-200 bg-blue-50 px-3 py-3 text-left transition-colors hover:bg-blue-100"
                  >
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-blue-500 text-white">
                      <Play className="h-4 w-4" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-blue-900">Run Workflow</p>
                      <p className="text-xs text-blue-700">Submit the configured graph to the AI pipeline.</p>
                    </div>
                  </button>
                </div>
              </div>
            </div>

            <div className="absolute bottom-8 left-8 flex gap-3 md:hidden">
              {graphNodes.map((node) => (
                <div key={node.id} className="rounded-2xl border border-slate-200 bg-white px-3 py-2 shadow-sm">
                  <p className="text-sm font-semibold text-slate-900">{node.title}</p>
                  <p className="text-xs text-slate-500">{node.subtitle}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
