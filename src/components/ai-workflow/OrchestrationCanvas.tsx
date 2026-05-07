import React, { useMemo, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
import { motion } from '@/components/ui/motion';
import {
  Brain,
  CheckCircle2,
  Circle,
  Cpu,
  Database,
  FileText,
  Link2,
  Loader2,
  Play,
  Save,
  ServerCog,
  Sparkles,
  TestTube,
  Trash2,
  Upload,
  Variable,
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
export type WorkflowCanvasNodeId =
  | 'project'
  | 'module'
  | 'testcase'
  | 'values'
  | 'executor'
  | 'brd'
  | 'model'
  | 'generation'
  | 'persistence';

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
  onBlockSelect: (nodeId: WorkflowCanvasNodeId) => void;
}

type NodeStatus = WorkflowStage['status'];
type NodeTone = 'blue' | 'violet' | 'amber' | 'slate' | 'green' | 'rose';

interface CanvasNode {
  id: WorkflowCanvasNodeId;
  title: string;
  subtitle: string;
  detail?: string;
  status: NodeStatus;
  tone: NodeTone;
  x: number;
  y: number;
  icon: React.ComponentType<{ className?: string }>;
}

interface CanvasConnection {
  from: WorkflowCanvasNodeId;
  to: WorkflowCanvasNodeId;
}

const nodePositions: Record<WorkflowCanvasNodeId, { x: number; y: number }> = {
  project: { x: 56, y: 78 },
  module: { x: 330, y: 78 },
  testcase: { x: 604, y: 78 },
  values: { x: 56, y: 330 },
  executor: { x: 330, y: 330 },
  brd: { x: 56, y: 560 },
  model: { x: 330, y: 560 },
  generation: { x: 604, y: 330 },
  persistence: { x: 604, y: 560 },
};

const defaultConnections: CanvasConnection[] = [
  { from: 'project', to: 'module' },
  { from: 'module', to: 'testcase' },
  { from: 'values', to: 'testcase' },
  { from: 'executor', to: 'testcase' },
  { from: 'brd', to: 'testcase' },
  { from: 'model', to: 'testcase' },
  { from: 'testcase', to: 'generation' },
  { from: 'generation', to: 'persistence' },
];

const toneStyles: Record<NodeTone, { icon: string; card: string; badge: string }> = {
  blue: {
    icon: 'bg-blue-500 text-white',
    card: 'border-blue-100',
    badge: 'bg-blue-50 text-blue-700 border-blue-200',
  },
  violet: {
    icon: 'bg-violet-500 text-white',
    card: 'border-violet-100',
    badge: 'bg-violet-50 text-violet-700 border-violet-200',
  },
  amber: {
    icon: 'bg-amber-500 text-white',
    card: 'border-amber-100',
    badge: 'bg-amber-50 text-amber-700 border-amber-200',
  },
  slate: {
    icon: 'bg-slate-600 text-white',
    card: 'border-slate-200',
    badge: 'bg-slate-100 text-slate-700 border-slate-200',
  },
  green: {
    icon: 'bg-emerald-500 text-white',
    card: 'border-emerald-100',
    badge: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  },
  rose: {
    icon: 'bg-rose-500 text-white',
    card: 'border-rose-100',
    badge: 'bg-rose-50 text-rose-700 border-rose-200',
  },
};

function StatusIcon({ status }: { status: NodeStatus }) {
  if (status === 'complete') return <CheckCircle2 className="h-4 w-4 text-emerald-600" />;
  if (status === 'in-progress') return <Loader2 className="h-4 w-4 animate-spin text-blue-600" />;
  if (status === 'error') return <X className="h-4 w-4 text-rose-600" />;
  return <Circle className="h-4 w-4 text-slate-300" />;
}

function statusLabel(status: NodeStatus) {
  if (status === 'complete') return 'Ready';
  if (status === 'in-progress') return 'In progress';
  if (status === 'error') return 'Needs action';
  return 'Waiting';
}

function nodeCenter(node: CanvasNode) {
  return { x: node.x + 124, y: node.y + 74 };
}

function connectionPath(from: CanvasNode, to: CanvasNode) {
  const a = nodeCenter(from);
  const b = nodeCenter(to);
  const bend = Math.max(48, Math.abs(b.x - a.x) / 2);
  return `M ${a.x} ${a.y} C ${a.x + bend} ${a.y}, ${b.x - bend} ${b.y}, ${b.x} ${b.y}`;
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
  onBlockSelect,
}: OrchestrationCanvasProps) {
  const [activeNodeIds, setActiveNodeIds] = useState<WorkflowCanvasNodeId[]>([]);
  const [connections, setConnections] = useState<CanvasConnection[]>([]);
  const [connectingFrom, setConnectingFrom] = useState<WorkflowCanvasNodeId | null>(null);
  const searchNeedle = searchQuery.trim().toLowerCase();
  const finishedCount = stages.filter((stage) => stage.status === 'complete').length;

  const getStageStatus = (id: string): NodeStatus =>
    stages.find((stage) => stage.id === id)?.status ?? 'pending';

  const nodesById = useMemo<Record<WorkflowCanvasNodeId, CanvasNode>>(() => {
    const generationDetail = genResult
      ? `${genResult.steps.length} steps generated`
      : generating
        ? 'Running AI workflow'
        : 'Ready after testcase links are set';

    const persistenceDetail = saveError
      ? saveError
      : savedCount !== null
        ? `${savedCount} steps saved`
        : 'Save generated assets';

    return {
      project: {
        id: 'project',
        title: 'Project',
        subtitle: selectedProject?.name || selectedProject?.project_name || 'Choose project',
        detail: selectedProject ? 'Selected' : 'Drop then choose',
        status: getStageStatus('project'),
        tone: 'blue',
        icon: Database,
        ...nodePositions.project,
      },
      module: {
        id: 'module',
        title: 'Module',
        subtitle: selectedModule?.module_name || 'Choose module',
        detail: selectedModule ? 'Selected' : 'Connect project first',
        status: getStageStatus('module'),
        tone: 'blue',
        icon: TestTube,
        ...nodePositions.module,
      },
      testcase: {
        id: 'testcase',
        title: 'Test Case',
        subtitle: selectedTC?.name || selectedTC?.test_case_name || 'Select or create testcase',
        detail: selectedTC?.testcase_id || selectedTC?.tc_id || (genMode === 'file' ? 'Batch optional' : 'Required'),
        status: getStageStatus('testcase'),
        tone: 'amber',
        icon: FileText,
        ...nodePositions.testcase,
      },
      values: {
        id: 'values',
        title: 'Run Values',
        subtitle: nlPrompt.trim() || 'Drag values needed for this run',
        detail: nlPrompt.trim() ? 'Prompt/value input' : 'Needs values',
        status: nlPrompt.trim() ? 'complete' : 'pending',
        tone: 'violet',
        icon: Variable,
        ...nodePositions.values,
      },
      executor: {
        id: 'executor',
        title: 'Executor',
        subtitle: 'Selenium / Playwright execution target',
        detail: 'Connect to testcase',
        status: activeNodeIds.includes('executor') ? 'complete' : 'pending',
        tone: 'slate',
        icon: ServerCog,
        ...nodePositions.executor,
      },
      brd: {
        id: 'brd',
        title: 'BRD File',
        subtitle:
          selectedBrdFiles.length === 0
            ? 'Choose a BRD from uploaded files'
            : selectedBrdFiles.length === 1
              ? selectedBrdFiles[0].filename
              : `${selectedBrdFiles.length} BRD files selected`,
        detail: selectedBrdFiles.length > 0 ? 'Document input' : 'Needs file',
        status: selectedBrdFiles.length > 0 ? 'complete' : 'pending',
        tone: 'green',
        icon: Upload,
        ...nodePositions.brd,
      },
      model: {
        id: 'model',
        title: 'AI Model',
        subtitle: selectedAiModel,
        detail: 'Connect to testcase',
        status: 'complete',
        tone: 'rose',
        icon: Brain,
        ...nodePositions.model,
      },
      generation: {
        id: 'generation',
        title: 'Generate',
        subtitle: generationDetail,
        detail: selectedAiModel,
        status: getStageStatus('generation'),
        tone: 'blue',
        icon: Play,
        ...nodePositions.generation,
      },
      persistence: {
        id: 'persistence',
        title: 'Persist Output',
        subtitle: persistenceDetail,
        detail: savedCount !== null ? 'Saved' : 'Database sync',
        status: getStageStatus('persistence'),
        tone: saveError ? 'amber' : 'green',
        icon: Save,
        ...nodePositions.persistence,
      },
    };
  }, [
    activeNodeIds,
    genMode,
    generating,
    genResult,
    getStageStatus,
    nlPrompt,
    saveError,
    savedCount,
    selectedAiModel,
    selectedBrdFiles,
    selectedModule,
    selectedProject,
    selectedTC,
  ]);

  const activeNodes = activeNodeIds.map((id) => nodesById[id]).filter(Boolean);
  const visibleNodes = activeNodes.filter((node) => {
    if (!searchNeedle) return true;
    return `${node.title} ${node.subtitle} ${node.detail || ''}`.toLowerCase().includes(searchNeedle);
  });

  const addNode = (id: WorkflowCanvasNodeId) => {
    setActiveNodeIds((previous) => (previous.includes(id) ? previous : [...previous, id]));
    if (id === 'brd') {
      onSetGenMode('file');
      onOpenFilePanel();
    }
    if (id === 'values') {
      onSetGenMode('manual');
    }
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    const raw = event.dataTransfer.getData('application/x-ai-workflow-node');
    if (!raw) return;
    const payload = JSON.parse(raw) as { id?: WorkflowCanvasNodeId };
    if (payload.id) addNode(payload.id);
  };

  const handleConnectClick = (id: WorkflowCanvasNodeId) => {
    if (!connectingFrom) {
      setConnectingFrom(id);
      return;
    }

    if (connectingFrom !== id) {
      setConnections((previous) => {
        const exists = previous.some((connection) => connection.from === connectingFrom && connection.to === id);
        return exists ? previous : [...previous, { from: connectingFrom, to: id }];
      });
    }
    setConnectingFrom(null);
  };

  const removeNode = (id: WorkflowCanvasNodeId) => {
    setActiveNodeIds((previous) => previous.filter((nodeId) => nodeId !== id));
    setConnections((previous) => previous.filter((connection) => connection.from !== id && connection.to !== id));
    if (connectingFrom === id) setConnectingFrom(null);
  };

  const autoWire = () => {
    const nextConnections = defaultConnections.filter(
      (connection) => activeNodeIds.includes(connection.from) && activeNodeIds.includes(connection.to),
    );
    setConnections(nextConnections);
  };

  const getNodeActionLabel = (id: WorkflowCanvasNodeId) => {
    if (id === 'values') return nlPrompt.trim() ? 'Edit values' : 'Add values';
    if (id === 'generation') return 'Run';
    if (id === 'persistence') return 'Preview';
    if (id === 'executor') return 'Choose';
    return 'Select';
  };

  if (viewMode === 'table') {
    return (
      <div className="flex h-full flex-col">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-base font-semibold text-slate-900">Dropped Workflow Components</h2>
          <p className="text-sm text-slate-500">{activeNodes.length} component{activeNodes.length === 1 ? '' : 's'} on canvas</p>
        </div>
        <div className="flex-1 overflow-auto p-5">
          <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
            <table className="w-full text-left">
              <thead className="bg-slate-50">
                <tr>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Component</th>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Status</th>
                  <th className="px-5 py-4 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Detail</th>
                </tr>
              </thead>
              <tbody>
                {visibleNodes.map((node) => (
                  <tr key={node.id} className="border-t border-slate-100">
                    <td className="px-5 py-4 text-sm font-semibold text-slate-900">{node.title}</td>
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-2">
                        <StatusIcon status={node.status} />
                        <span className="text-sm text-slate-600">{statusLabel(node.status)}</span>
                      </div>
                    </td>
                    <td className="px-5 py-4 text-sm text-slate-600">{node.subtitle}</td>
                  </tr>
                ))}
                {activeNodes.length === 0 && (
                  <tr>
                    <td colSpan={3} className="px-5 py-12 text-center text-sm text-slate-500">
                      Drag components from the sidebar to build a workflow table.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-200 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Drag Workflow Canvas</h2>
            <p className="text-sm text-slate-500">
              Drag blocks from the sidebar, then use the link button on two blocks to connect them.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <div className="min-w-[170px]">
              <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
                <span>Configured</span>
                <span>{finishedCount}/{stages.length}</span>
              </div>
              <Progress value={(finishedCount / stages.length) * 100} className="h-2 bg-slate-200" />
            </div>
            <Button type="button" variant="outline" onClick={autoWire} disabled={activeNodes.length < 2} className="h-10 rounded-xl">
              <Link2 className="mr-2 h-4 w-4" />
              Auto connect
            </Button>
            <Button type="button" onClick={onGenerate} disabled={generating} className="h-10 rounded-xl bg-blue-600 text-white hover:bg-blue-500">
              {generating ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Sparkles className="mr-2 h-4 w-4" />}
              Run
            </Button>
          </div>
        </div>
      </div>

      <div
        className="relative flex-1 overflow-auto bg-[#f7f5f1]"
        onDragOver={(event) => event.preventDefault()}
        onDrop={handleDrop}
      >
        <div
          className="relative min-h-full min-w-[920px]"
          style={{
            backgroundImage: 'radial-gradient(circle at 1px 1px, rgba(148, 163, 184, 0.24) 1px, transparent 0)',
            backgroundSize: '24px 24px',
          }}
        >
          <svg className="pointer-events-none absolute inset-0 h-full w-full" width="920" height="760">
            {connections.map((connection) => {
              const from = nodesById[connection.from];
              const to = nodesById[connection.to];
              if (!activeNodeIds.includes(connection.from) || !activeNodeIds.includes(connection.to)) return null;
              return (
                <path
                  key={`${connection.from}-${connection.to}`}
                  d={connectionPath(from, to)}
                  fill="none"
                  stroke="#2563EB"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              );
            })}
          </svg>

          {activeNodes.length === 0 && (
            <div className="absolute left-1/2 top-1/2 w-[420px] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-dashed border-slate-300 bg-white/90 p-8 text-center shadow-sm">
              <Cpu className="mx-auto h-10 w-10 text-blue-600" />
              <h3 className="mt-4 text-lg font-semibold text-slate-900">Build the workflow from the sidebar</h3>
              <p className="mt-2 text-sm text-slate-500">
                Drop a testcase, run values, executor, BRD file, and AI model here. Connect the blocks to define how generation should run.
              </p>
            </div>
          )}

          {visibleNodes.map((node) => {
            const styles = toneStyles[node.tone];
            const Icon = node.icon;
            const isConnecting = connectingFrom === node.id;

            return (
              <motion.div
                key={node.id}
                initial={{ opacity: 0, scale: 0.96 }}
                animate={{ opacity: 1, scale: 1 }}
                className={`absolute w-[248px] rounded-2xl border bg-white p-4 shadow-[0_18px_40px_rgba(15,23,42,0.08)] ${styles.card}`}
                style={{ left: node.x, top: node.y }}
              >
                <div className="flex items-start gap-3">
                  <div className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-xl ${styles.icon}`}>
                    <Icon className="h-5 w-5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-slate-900">{node.title}</p>
                        <p className="mt-1 line-clamp-2 text-xs text-slate-500">{node.subtitle}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => removeNode(node.id)}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className={`rounded-full ${styles.badge}`}>
                        <StatusIcon status={node.status} />
                        <span className="ml-1">{statusLabel(node.status)}</span>
                      </Badge>
                      {node.detail && (
                        <Badge variant="outline" className="rounded-full border-slate-200 bg-slate-50 text-slate-600">
                          {node.detail}
                        </Badge>
                      )}
                    </div>
                  </div>
                </div>
                <div className="mt-4 flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => onBlockSelect(node.id)}
                    className="h-9 flex-1 rounded-xl border-blue-200 text-blue-700 hover:bg-blue-50"
                  >
                    {getNodeActionLabel(node.id)}
                  </Button>
                  <Button
                    type="button"
                    variant={isConnecting ? 'default' : 'outline'}
                    onClick={() => handleConnectClick(node.id)}
                    className={`h-9 flex-1 rounded-xl ${isConnecting ? 'bg-blue-600 text-white hover:bg-blue-500' : ''}`}
                  >
                    <Link2 className="mr-2 h-4 w-4" />
                    {isConnecting ? 'Pick target' : 'Connect'}
                  </Button>
                </div>
              </motion.div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
