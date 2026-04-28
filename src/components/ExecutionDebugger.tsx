import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { useToast } from '@/hooks/use-toast';
import { cn } from '@/lib/utils';
import {
  implementSolution,
  previewSolutionFix,
  rerunFailedStep,
  revertSolution,
  fetchFlaws,
  fetchRawData,
  fetchSolutions,
  type ExecutionRecord,
  type Flaw,
  type PreviewFixResponse,
  type RawLogEntry,
  type RerunStepResponse,
  type Solution,
  type SolutionImplementationData,
} from '@/services/debuggingAnalysisService';
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileCode2,
  Filter,
  Loader2,
  PauseCircle,
  Pin,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  TerminalSquare,
  Wrench,
  XCircle,
} from 'lucide-react';

interface ExecutionDebuggerProps {
  onBack: () => void;
}

type LogSeverityFilter = 'all' | 'info' | 'warn' | 'error' | 'debug';

const LOG_SEVERITY_OPTIONS: LogSeverityFilter[] = ['all', 'error', 'warn', 'info', 'debug'];

const severityBadgeClass: Record<string, string> = {
  critical: 'bg-red-600 text-white',
  warning: 'bg-amber-500 text-slate-950',
  info: 'bg-sky-600 text-white',
  error: 'bg-red-600 text-white',
  warn: 'bg-amber-500 text-slate-950',
  debug: 'bg-slate-500 text-white',
  PASS: 'bg-emerald-600 text-white',
  FAIL: 'bg-red-600 text-white',
  ERROR: 'bg-orange-600 text-white',
  TIMEOUT: 'bg-amber-500 text-slate-950',
};

const solutionTypeMeta: Record<string, { label: string; className: string }> = {
  ai_healed_locator: { label: 'AI Healed', className: 'bg-fuchsia-600 text-white' },
  ai_triage: { label: 'AI Triage', className: 'bg-sky-600 text-white' },
  ai_comprehensive: { label: 'AI Comprehensive', className: 'bg-emerald-500 text-slate-950' },
  ai_consensus: { label: 'Consensus', className: 'bg-emerald-700 text-white' },
  code_technique: { label: 'Code Technique', className: 'bg-cyan-500 text-slate-950' },
};

const providerBadgeClass: Record<string, string> = {
  openai: 'bg-slate-900 text-white',
  anthropic: 'bg-orange-500 text-slate-950',
  consensus: 'bg-emerald-700 text-white',
};

function getExecutionKey(execution?: Pick<ExecutionRecord, 'id'> | null): string | null {
  return execution ? String(execution.id) : null;
}

function getStepNumber(value?: { step_no?: number | string; step_number?: number | string } | null): number | null {
  const raw = value?.step_no ?? value?.step_number;
  if (raw === undefined || raw === null || raw === '') {
    return null;
  }
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : null;
}

function getPreferredFailedStep(execution?: ExecutionRecord | null): number | null {
  if (!execution?.step_results?.length) {
    return null;
  }
  const failed = execution.step_results.find((step) => {
    const status = String(step.status || '').toUpperCase();
    return status === 'FAIL' || status === 'FAILED' || status === 'ERROR' || status === 'TIMEOUT';
  });
  return getStepNumber(failed ?? execution.step_results[0]);
}

function buildExecutionQuery(execution?: ExecutionRecord | null, filterText?: string) {
  if (execution?.result_id) {
    return { result_id: execution.result_id };
  }
  if (execution?.execution_id) {
    return { execution_id: execution.execution_id };
  }
  if (filterText) {
    return { testcase_name: filterText };
  }
  if (execution?.testcase_name) {
    return { testcase_name: execution.testcase_name };
  }
  return {};
}

function resolveTestcaseIdentifier(execution?: ExecutionRecord | null, flaw?: Flaw | null): string {
  if (execution?.testcase_db_id != null) {
    return String(execution.testcase_db_id);
  }
  return execution?.testcase_public_id || flaw?.testcase_public_id || execution?.testcase_name || flaw?.testcase_name || '';
}

function formatTimestamp(value?: string | null): string {
  if (!value) {
    return 'Unknown time';
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString();
}

function truncate(value?: string | null, limit = 180): string {
  if (!value) {
    return '';
  }
  return value.length <= limit ? value : `${value.slice(0, limit - 1)}...`;
}

function statusBadge(status?: string) {
  const normalized = String(status || 'UNKNOWN').toUpperCase();
  return <Badge className={cn('text-[11px]', severityBadgeClass[normalized] || 'bg-slate-600 text-white')}>{normalized}</Badge>;
}

function formatProviderLabel(provider?: string | null): string {
  const normalized = String(provider || '').trim().toLowerCase();
  if (normalized === 'anthropic') {
    return 'Anthropic';
  }
  if (normalized === 'consensus') {
    return 'Consensus';
  }
  return 'OpenAI';
}

function formatRecommendationStrength(value?: string | null): string {
  const normalized = String(value || '').trim().toLowerCase();
  if (normalized === 'most_recommended') {
    return 'Most Recommended';
  }
  if (normalized === 'review_needed') {
    return 'Needs Review';
  }
  return 'Recommended';
}

function matchesLogSearch(log: RawLogEntry, query: string): boolean {
  if (!query) {
    return true;
  }
  const haystack = [
    log.message,
    log.raw_message,
    log.stream,
    log.source,
    log.group_title,
    log.file_path,
    log.stack_trace,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return haystack.includes(query.toLowerCase());
}

function buildImplementationData(
  solution: Solution,
  flaw: Flaw,
  execution?: ExecutionRecord | null,
): SolutionImplementationData {
  return {
    ...solution.implementation_data,
    step_no: solution.implementation_data?.step_no ?? flaw.step_no,
    new_xpath:
      solution.implementation_data?.new_xpath ??
      solution.healed_xpath ??
      solution.corrected_xpath ??
      undefined,
    page_name: solution.implementation_data?.page_name ?? flaw.page_name ?? undefined,
    element_name: solution.implementation_data?.element_name ?? flaw.element_name ?? undefined,
    testcase_public_id:
      solution.implementation_data?.testcase_public_id ??
      execution?.testcase_public_id ??
      flaw.testcase_public_id ??
      undefined,
    testcase_name:
      solution.implementation_data?.testcase_name ??
      execution?.testcase_name ??
      flaw.testcase_name ??
      undefined,
    result_id: solution.implementation_data?.result_id ?? execution?.result_id ?? flaw.result_id ?? undefined,
    action_type: solution.implementation_data?.action_type ?? flaw.action_type ?? undefined,
  };
}

function getSolutionPriority(solution: Solution): number {
  if (solution.type === 'ai_comprehensive') {
    return 0;
  }
  if (solution.type === 'ai_healed_locator') {
    return 1;
  }
  if (solution.type === 'ai_triage') {
    return 2;
  }
  return 3;
}

const ExecutionDebugger: React.FC<ExecutionDebuggerProps> = ({ onBack }) => {
  const { toast } = useToast();

  const [filterText, setFilterText] = useState('');
  const [logSearch, setLogSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState<LogSeverityFilter>('all');
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [diagnostics, setDiagnostics] = useState<Flaw[]>([]);
  const [solutions, setSolutions] = useState<Solution[]>([]);
  const [selectedExecutionId, setSelectedExecutionId] = useState<string | null>(null);
  const [selectedFlawId, setSelectedFlawId] = useState<string | null>(null);
  const [selectedSolutionId, setSelectedSolutionId] = useState<string | null>(null);
  const [previewBySolutionId, setPreviewBySolutionId] = useState<Record<string, PreviewFixResponse>>({});
  const [appliedFixes, setAppliedFixes] = useState<
    Record<
      string,
      {
        backupId: string;
        appliedAt?: string;
        changesApplied: string[];
      }
    >
  >({});
  const [rerunByFlawId, setRerunByFlawId] = useState<Record<string, RerunStepResponse>>({});
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});
  const [previewModalSolutionId, setPreviewModalSolutionId] = useState<string | null>(null);
  const [loadingExecutions, setLoadingExecutions] = useState(false);
  const [loadingDiagnostics, setLoadingDiagnostics] = useState(false);
  const [loadingSolutions, setLoadingSolutions] = useState(false);
  const [previewingSolutionId, setPreviewingSolutionId] = useState<string | null>(null);
  const [applyingSolutionId, setApplyingSolutionId] = useState<string | null>(null);
  const [revertingSolutionId, setRevertingSolutionId] = useState<string | null>(null);
  const [rerunningFlawId, setRerunningFlawId] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [pinToLatest, setPinToLatest] = useState(true);
  const [pauseLogs, setPauseLogs] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);

  const logContainerRef = useRef<HTMLDivElement | null>(null);
  const logRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const solutionRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const solutionRequestSequence = useRef(0);

  const selectedExecution = executions.find((execution) => getExecutionKey(execution) === selectedExecutionId) ?? null;
  const selectedFlaw = diagnostics.find((flaw) => flaw.flaw_id === selectedFlawId) ?? null;
  const selectedSolution = solutions.find((solution) => solution.solution_id === selectedSolutionId) ?? null;
  const consensusSolution = solutions.find((solution) => solution.type === 'ai_consensus') ?? null;
  const currentPreview = selectedSolution ? previewBySolutionId[selectedSolution.solution_id] : undefined;
  const currentRerun = selectedFlaw ? rerunByFlawId[selectedFlaw.flaw_id] : undefined;
  const highlightedLogIds = new Set(selectedFlaw?.log_line_ids || []);
  const providerImplementationCandidates = ['openai', 'anthropic']
    .map((provider) =>
      solutions
        .filter((solution) => solution.provider === provider && solution.can_implement)
        .sort((left, right) => getSolutionPriority(left) - getSolutionPriority(right))[0] ?? null,
    )
    .filter((solution): solution is Solution => Boolean(solution));
  const recommendedProvider = consensusSolution?.recommended_provider ?? null;
  const highlyRecommendedSolution =
    (recommendedProvider
      ? providerImplementationCandidates.find((solution) => solution.provider === recommendedProvider)
      : null) ?? consensusSolution;
  const secondOptionSolution =
    providerImplementationCandidates.find(
      (solution) =>
        solution.solution_id !== highlyRecommendedSolution?.solution_id &&
        solution.provider !== highlyRecommendedSolution?.provider,
    ) ?? null;

  const loadExecutions = useCallback(
    async ({ silent = false }: { silent?: boolean } = {}) => {
      if (!silent) {
        setLoadingExecutions(true);
      }

      try {
        const response = await fetchRawData({
          testcase_name: filterText || undefined,
          limit: 12,
        });
        const nextExecutions = response.executions || [];
        setExecutions(nextExecutions);
        setSelectedExecutionId((current) => {
          if (current && nextExecutions.some((execution) => getExecutionKey(execution) === current)) {
            return current;
          }
          return getExecutionKey(nextExecutions[0]);
        });
        setLastSyncedAt(new Date().toISOString());
      } catch (error: any) {
        toast({
          title: 'Unable to load execution runs',
          description: error.message,
          variant: 'destructive',
        });
      } finally {
        if (!silent) {
          setLoadingExecutions(false);
        }
      }
    },
    [filterText, toast],
  );

  const loadDiagnostics = useCallback(
    async (execution: ExecutionRecord | null, { silent = false }: { silent?: boolean } = {}) => {
      if (!execution) {
        setDiagnostics([]);
        setSelectedFlawId(null);
        return;
      }

      if (!silent) {
        setLoadingDiagnostics(true);
      }

      try {
        const response = await fetchFlaws(buildExecutionQuery(execution, filterText));
        const nextDiagnostics = response.diagnostics || response.flaws || [];
        setDiagnostics(nextDiagnostics);
        setSelectedFlawId((current) => {
          if (current && nextDiagnostics.some((flaw) => flaw.flaw_id === current)) {
            return current;
          }
          const preferredStep = getPreferredFailedStep(execution);
          const matching = nextDiagnostics.find((flaw) => flaw.step_no === preferredStep);
          return matching?.flaw_id ?? nextDiagnostics[0]?.flaw_id ?? null;
        });
      } catch (error: any) {
        toast({
          title: 'Unable to load diagnostics',
          description: error.message,
          variant: 'destructive',
        });
      } finally {
        if (!silent) {
          setLoadingDiagnostics(false);
        }
      }
    },
    [filterText, toast],
  );

  const loadSolutions = useCallback(
    async (flaw: Flaw | null) => {
      const requestId = ++solutionRequestSequence.current;
      if (!flaw) {
        setSolutions([]);
        setSelectedSolutionId(null);
        setLoadingSolutions(false);
        return;
      }

      setLoadingSolutions(true);
      setSolutions([]);
      setSelectedSolutionId(null);

      try {
        const response = await fetchSolutions({
          flaw_id: flaw.flaw_id,
          result_id: flaw.result_id,
          step_no: flaw.step_no,
          testcase_name: flaw.testcase_name,
          testcase_public_id: flaw.testcase_public_id,
          error_message: flaw.error_message,
          xpath: flaw.xpath,
          element_name: flaw.element_name,
          page_name: flaw.page_name,
          action_type: flaw.action_type,
          category: flaw.category,
          executor_type: flaw.executor_type,
        });
        if (solutionRequestSequence.current !== requestId) {
          return;
        }
        const nextSolutions = response.solutions || [];
        setSolutions(nextSolutions);
        setSelectedSolutionId((current) => {
          if (current && nextSolutions.some((solution) => solution.solution_id === current)) {
            return current;
          }
          return nextSolutions.find((solution) => solution.type === 'ai_consensus')?.solution_id ?? nextSolutions[0]?.solution_id ?? null;
        });
      } catch (error: any) {
        if (solutionRequestSequence.current !== requestId) {
          return;
        }
        toast({
          title: 'Unable to load solution analysis',
          description: error.message,
          variant: 'destructive',
        });
      } finally {
        if (solutionRequestSequence.current === requestId) {
          setLoadingSolutions(false);
        }
      }
    },
    [toast],
  );

  const ensurePreview = useCallback(
    async (solution: Solution, flaw: Flaw | null) => {
      if (!flaw) {
        return null;
      }

      const cached = previewBySolutionId[solution.solution_id];
      if (cached?.success) {
        return cached;
      }

      const testcaseId = resolveTestcaseIdentifier(selectedExecution, flaw);
      if (!testcaseId) {
        toast({
          title: 'Missing test case context',
          description: 'The debugger could not resolve which test case should be patched.',
          variant: 'destructive',
        });
        return null;
      }

      setPreviewingSolutionId(solution.solution_id);
      try {
        const preview = await previewSolutionFix({
          testcase_id: testcaseId,
          solution_id: solution.solution_id,
          implementation_data: buildImplementationData(solution, flaw, selectedExecution),
        });
        setPreviewBySolutionId((current) => ({ ...current, [solution.solution_id]: preview }));
        if (!preview.success) {
          toast({
            title: 'Diff preview failed',
            description: preview.error || 'Unable to prepare the fix preview.',
            variant: 'destructive',
          });
          return null;
        }
        return preview;
      } catch (error: any) {
        toast({
          title: 'Diff preview failed',
          description: error.message,
          variant: 'destructive',
        });
        return null;
      } finally {
        setPreviewingSolutionId(null);
      }
    },
    [previewBySolutionId, selectedExecution, toast],
  );

  useEffect(() => {
    void loadExecutions();
  }, [loadExecutions]);

  useEffect(() => {
    void loadDiagnostics(selectedExecution, { silent: true });
  }, [loadDiagnostics, selectedExecution]);

  useEffect(() => {
    void loadSolutions(selectedFlaw);
  }, [loadSolutions, selectedFlawId]);

  useEffect(() => {
    if (!selectedSolution || !selectedFlaw || !selectedSolution.can_implement) {
      return;
    }
    if (previewBySolutionId[selectedSolution.solution_id] || previewingSolutionId === selectedSolution.solution_id) {
      return;
    }
    void ensurePreview(selectedSolution, selectedFlaw);
  }, [ensurePreview, previewBySolutionId, previewingSolutionId, selectedFlaw, selectedSolution]);

  useEffect(() => {
    if (!autoRefresh) {
      return undefined;
    }
    const interval = window.setInterval(() => {
      void loadExecutions({ silent: true });
    }, 5000);
    return () => window.clearInterval(interval);
  }, [autoRefresh, loadExecutions]);

  useEffect(() => {
    if (!pinToLatest || pauseLogs || !selectedExecution?.raw_logs?.length) {
      return;
    }
    const container = logContainerRef.current;
    if (!container) {
      return;
    }
    container.scrollTop = container.scrollHeight;
  }, [pauseLogs, pinToLatest, selectedExecution?.raw_logs]);

  useEffect(() => {
    if (!selectedFlaw?.log_line_ids?.length) {
      return;
    }
    const firstId = selectedFlaw.log_line_ids[0];
    const node = logRefs.current[firstId];
    node?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [selectedFlawId]);

  useEffect(() => {
    if (!selectedSolutionId) {
      return;
    }
    const node = solutionRefs.current[selectedSolutionId];
    node?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [selectedFlawId, selectedSolutionId, solutions]);

  const handleExecutionSelect = (execution: ExecutionRecord) => {
    setSelectedExecutionId(getExecutionKey(execution));
    setSelectedFlawId(null);
    setSelectedSolutionId(null);
    setPreviewModalSolutionId(null);
  };

  const handleFlawSelect = (flaw: Flaw) => {
    setSelectedFlawId(flaw.flaw_id);
    setSelectedSolutionId(null);
  };

  const handleSolutionSelect = async (solution: Solution) => {
    setSelectedSolutionId(solution.solution_id);
    if (solution.can_implement) {
      await ensurePreview(solution, selectedFlaw);
    }
  };

  const openPreviewModal = async (solution: Solution) => {
    const preview = solution.can_implement ? await ensurePreview(solution, selectedFlaw) : null;
    if (solution.can_implement && (!preview || !preview.success || !preview.can_apply)) {
      return;
    }
    setSelectedSolutionId(solution.solution_id);
    setPreviewModalSolutionId(solution.solution_id);
  };

  const handleConfirmApply = async () => {
    if (!selectedFlaw || !previewModalSolutionId) {
      return;
    }

    const solution = solutions.find((entry) => entry.solution_id === previewModalSolutionId);
    const preview = solution ? previewBySolutionId[solution.solution_id] : undefined;
    if (!solution || !preview?.preview_id) {
      toast({
        title: 'Missing diff preview',
        description: 'Generate the preview again before applying this fix.',
        variant: 'destructive',
      });
      return;
    }

    const testcaseId = resolveTestcaseIdentifier(selectedExecution, selectedFlaw);
    if (!testcaseId) {
      toast({
        title: 'Missing test case context',
        description: 'The debugger could not resolve the target test case for this fix.',
        variant: 'destructive',
      });
      return;
    }

    setApplyingSolutionId(solution.solution_id);
    try {
      const result = await implementSolution({
        testcase_id: testcaseId,
        solution_id: solution.solution_id,
        preview_id: preview.preview_id,
        confirm: true,
      });

      if (!result.success) {
        toast({
          title: 'Unable to apply fix',
          description: result.error || 'The suggested changes could not be applied.',
          variant: 'destructive',
        });
        return;
      }

      if (result.backup_id) {
        setAppliedFixes((current) => ({
          ...current,
          [solution.solution_id]: {
            backupId: result.backup_id,
            appliedAt: result.applied_at,
            changesApplied: result.changes_applied || [],
          },
        }));
      }
      setPreviewModalSolutionId(null);
      toast({
        title: 'Fix implemented',
        description: `${result.changes_applied?.length || 0} change(s) were applied with a rollback backup.`,
      });
    } catch (error: any) {
      toast({
        title: 'Implementation error',
        description: error.message,
        variant: 'destructive',
      });
    } finally {
      setApplyingSolutionId(null);
    }
  };

  const handleRevert = async (solution: Solution) => {
    const applied = appliedFixes[solution.solution_id];
    if (!applied?.backupId) {
      return;
    }
    setRevertingSolutionId(solution.solution_id);
    try {
      const result = await revertSolution(applied.backupId);
      if (!result.success) {
        toast({
          title: 'Revert failed',
          description: result.error || 'Unable to revert this backup.',
          variant: 'destructive',
        });
        return;
      }
      setAppliedFixes((current) => {
        const next = { ...current };
        delete next[solution.solution_id];
        return next;
      });
      toast({
        title: 'Fix reverted',
        description: `${result.restored_targets?.length || 0} target(s) were restored from backup.`,
      });
    } catch (error: any) {
      toast({
        title: 'Revert failed',
        description: error.message,
        variant: 'destructive',
      });
    } finally {
      setRevertingSolutionId(null);
    }
  };

  const handleRerunFailedStep = async (solution: Solution) => {
    if (!selectedFlaw) {
      return;
    }
    const testcaseId = resolveTestcaseIdentifier(selectedExecution, selectedFlaw);
    if (!testcaseId) {
      toast({
        title: 'Missing test case context',
        description: 'The debugger could not resolve which failed step should be re-run.',
        variant: 'destructive',
      });
      return;
    }

    setRerunningFlawId(selectedFlaw.flaw_id);
    try {
      const rerun = await rerunFailedStep({
        testcase_id: testcaseId,
        step_no: selectedFlaw.step_no,
        executor_type: selectedExecution?.executor_type || selectedFlaw.executor_type || 'selenium',
        testcase_name: selectedExecution?.testcase_name || selectedFlaw.testcase_name,
        testcase_public_id: selectedExecution?.testcase_public_id || selectedFlaw.testcase_public_id,
        result_id: selectedExecution?.result_id || selectedFlaw.result_id,
      });
      if (!rerun.success) {
        toast({
          title: 'Step rerun failed',
          description: rerun.error || 'Unable to rerun the failed step.',
          variant: 'destructive',
        });
        return;
      }
      setRerunByFlawId((current) => ({ ...current, [selectedFlaw.flaw_id]: rerun }));
      toast({
        title: 'Failed step re-ran',
        description: `Step ${selectedFlaw.step_no} completed with ${String(rerun.step_result?.status || rerun.rerun_result?.status || 'UNKNOWN').toUpperCase()}.`,
      });
      if (solution.solution_id) {
        await ensurePreview(solution, selectedFlaw);
      }
    } catch (error: any) {
      toast({
        title: 'Step rerun failed',
        description: error.message,
        variant: 'destructive',
      });
    } finally {
      setRerunningFlawId(null);
    }
  };

  const visibleLogs = (selectedExecution?.raw_logs || []).filter((log) => {
    if (highlightedLogIds.has(log.id)) {
      return true;
    }
    if (severityFilter !== 'all' && log.severity !== severityFilter) {
      return false;
    }
    return matchesLogSearch(log, logSearch);
  });

  const logGroups: Array<{ id: string; title: string; stepNo: number | null; logs: RawLogEntry[] }> = [];
  for (const log of visibleLogs) {
    const groupId = log.group_id || (log.step_no ? `step-${log.step_no}` : 'execution-overview');
    let group = logGroups.find((entry) => entry.id === groupId);
    if (!group) {
      group = {
        id: groupId,
        title: log.group_title || (log.step_no ? `Step ${log.step_no}` : 'Execution Overview'),
        stepNo: log.step_no ?? null,
        logs: [],
      };
      logGroups.push(group);
    }
    group.logs.push(log);
  }

  const previewModalSolution = solutions.find((solution) => solution.solution_id === previewModalSolutionId) ?? null;
  const previewModalFlaw = selectedFlaw;
  const previewModalData = previewModalSolution ? previewBySolutionId[previewModalSolution.solution_id] : undefined;

  return (
    <div className="space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={onBack}>
            <ArrowLeft className="mr-1 h-4 w-4" />
            Back
          </Button>
          <div>
            <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
              <TerminalSquare className="h-5 w-5 text-primary" />
              Test Analysis & Debugging Dashboard
            </h1>
            <p className="text-sm text-muted-foreground">
              One synchronized workspace for raw logs, parsed diagnostics, AI fixes, safe previews, and step reruns.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={filterText}
              onChange={(event) => setFilterText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  void loadExecutions();
                }
              }}
              placeholder="Search test case"
              className="w-60 pl-9"
            />
          </div>
          <div className="flex items-center gap-2 rounded-lg border border-border/60 bg-background px-3 py-2">
            <Switch checked={autoRefresh} onCheckedChange={setAutoRefresh} />
            <span className="text-sm text-muted-foreground">Auto-refresh</span>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadExecutions()} disabled={loadingExecutions}>
            {loadingExecutions ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-1 h-4 w-4" />}
            Refresh
          </Button>
        </div>
      </div>

      <Card className="overflow-hidden border-border/60">
        <CardHeader className="border-b border-border/40 bg-muted/20 py-3">
          <CardTitle className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            Recent execution runs
            <Badge variant="outline">{executions.length} loaded</Badge>
            {lastSyncedAt && (
              <span className="ml-auto text-xs font-normal text-muted-foreground">
                Last synced {formatTimestamp(lastSyncedAt)}
              </span>
            )}
          </CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto p-3">
          <div className="flex min-w-max gap-3">
            {executions.length === 0 && !loadingExecutions && (
              <div className="rounded-xl border border-dashed border-border/60 px-4 py-6 text-sm text-muted-foreground">
                No execution runs matched the current search.
              </div>
            )}
            {executions.map((execution) => {
              const selected = getExecutionKey(execution) === selectedExecutionId;
              return (
                <button
                  key={getExecutionKey(execution)}
                  onClick={() => handleExecutionSelect(execution)}
                  className={cn(
                    'w-72 rounded-2xl border p-4 text-left transition-all',
                    selected
                      ? 'border-primary/50 bg-primary/5 shadow-sm ring-1 ring-primary/20'
                      : 'border-border/60 bg-card hover:border-primary/30 hover:bg-accent/10',
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-semibold text-foreground">
                        {execution.testcase_resolved_name || execution.testcase_name}
                      </div>
                      <div className="mt-1 text-xs text-muted-foreground">
                        {execution.execution_id || execution.result_id || execution.id}
                      </div>
                    </div>
                    {statusBadge(execution.status)}
                  </div>

                  <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
                    <Badge variant="outline">Failed {execution.failed_steps || 0}</Badge>
                    <Badge variant="outline">Steps {execution.total_steps || execution.step_results?.length || 0}</Badge>
                    {execution.executor_type && <Badge variant="outline">{execution.executor_type}</Badge>}
                  </div>

                  <div className="mt-3 text-xs text-muted-foreground">
                    <div>Started: {formatTimestamp(execution.start_time)}</div>
                    <div>Browser: {execution.browser || 'N/A'}</div>
                    <div>Env: {execution.environment || 'N/A'}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1.2fr_0.95fr_1.1fr]">
        <Card className="flex min-h-[72vh] flex-col overflow-hidden border-border/60">
          <CardHeader className="border-b border-border/40 bg-slate-950 py-3 text-slate-100">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold">
              <TerminalSquare className="h-4 w-4 text-emerald-400" />
              Column 1: Raw Logs
              {selectedExecution?.raw_log_summary && (
                <Badge variant="outline" className="ml-auto border-slate-700 text-slate-200">
                  {selectedExecution.raw_log_summary.total_lines} lines
                </Badge>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col gap-3 bg-slate-950 p-4">
            <div className="grid gap-3 lg:grid-cols-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <Input
                  value={logSearch}
                  onChange={(event) => setLogSearch(event.target.value)}
                  placeholder="Search logs, stack traces, files"
                  className="border-slate-800 bg-slate-900 pl-9 text-slate-100 placeholder:text-slate-500"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {LOG_SEVERITY_OPTIONS.map((level) => (
                  <Button
                    key={level}
                    variant={severityFilter === level ? 'default' : 'outline'}
                    size="sm"
                    onClick={() => setSeverityFilter(level)}
                    className={cn(severityFilter === level ? 'bg-primary text-primary-foreground' : 'border-slate-800 text-slate-200')}
                  >
                    <Filter className="mr-1 h-3.5 w-3.5" />
                    {level}
                  </Button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/80 px-3 py-2">
                <Switch checked={pinToLatest} onCheckedChange={setPinToLatest} />
                <Pin className="h-3.5 w-3.5" />
                Pin to latest
              </div>
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/80 px-3 py-2">
                <Switch checked={pauseLogs} onCheckedChange={setPauseLogs} />
                <PauseCircle className="h-3.5 w-3.5" />
                Pause auto-scroll
              </div>
              {selectedExecution?.raw_log_summary && (
                <div className="flex flex-wrap gap-2">
                  <Badge variant="outline" className="border-slate-700 text-slate-200">
                    Errors {selectedExecution.raw_log_summary.error_count}
                  </Badge>
                  <Badge variant="outline" className="border-slate-700 text-slate-200">
                    Warnings {selectedExecution.raw_log_summary.warning_count}
                  </Badge>
                </div>
              )}
            </div>

            <div ref={logContainerRef} className="flex-1 overflow-y-auto rounded-2xl border border-slate-800 bg-black/30">
              {!selectedExecution && (
                <div className="flex h-full items-center justify-center p-6 text-sm text-slate-400">
                  Select an execution run to inspect the live raw logs.
                </div>
              )}

              {selectedExecution && logGroups.length === 0 && (
                <div className="flex h-full items-center justify-center p-6 text-sm text-slate-400">
                  No log lines matched the current search and severity filters.
                </div>
              )}

              {selectedExecution &&
                logGroups.map((group) => {
                  const collapsed = collapsedGroups[group.id] ?? false;
                  return (
                    <div key={group.id} className="border-b border-slate-900 last:border-b-0">
                      <button
                        className="flex w-full items-center justify-between gap-3 bg-slate-900/80 px-4 py-3 text-left text-sm text-slate-100"
                        onClick={() =>
                          setCollapsedGroups((current) => ({
                            ...current,
                            [group.id]: !(current[group.id] ?? false),
                          }))
                        }
                      >
                        <span className="flex items-center gap-2">
                          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                          <span className="font-medium">{group.title}</span>
                          {group.stepNo != null && (
                            <Badge variant="outline" className="border-slate-700 text-slate-200">
                              Step {group.stepNo}
                            </Badge>
                          )}
                        </span>
                        <Badge variant="outline" className="border-slate-700 text-slate-200">
                          {group.logs.length} line(s)
                        </Badge>
                      </button>

                      {!collapsed && (
                        <div className="divide-y divide-slate-900/60">
                          {group.logs.map((log) => {
                            const highlighted = highlightedLogIds.has(log.id);
                            return (
                              <div
                                key={log.id}
                                ref={(node) => {
                                  logRefs.current[log.id] = node;
                                }}
                                className={cn(
                                  'grid grid-cols-[56px_1fr] gap-3 px-4 py-3 text-xs text-slate-300',
                                  log.severity === 'error' && 'bg-red-950/20',
                                  log.severity === 'warn' && 'bg-amber-950/10',
                                  log.severity === 'debug' && 'bg-slate-900/30',
                                  highlighted && 'bg-primary/20 ring-1 ring-primary/30',
                                )}
                              >
                                <div className="space-y-2 text-[11px] text-slate-500">
                                  <div>#{log.line_no}</div>
                                  <Badge className={cn('text-[10px]', severityBadgeClass[log.severity] || 'bg-slate-600 text-white')}>
                                    {log.severity}
                                  </Badge>
                                </div>

                                <div className="space-y-2">
                                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                                    <span>{formatTimestamp(log.timestamp)}</span>
                                    <Badge variant="outline" className="border-slate-700 text-slate-300">
                                      {log.stream}
                                    </Badge>
                                    <Badge variant="outline" className="border-slate-700 text-slate-300">
                                      {log.source}
                                    </Badge>
                                    {log.file_path && (
                                      <Badge variant="outline" className="border-slate-700 text-slate-300">
                                        {log.file_path}
                                        {log.line_number ? `:${log.line_number}` : ''}
                                      </Badge>
                                    )}
                                  </div>
                                  <div className="whitespace-pre-wrap break-words font-mono text-[12px] leading-5 text-slate-100">
                                    {log.message}
                                  </div>
                                  {log.stack_trace && log.stack_trace !== log.message && (
                                    <pre className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/80 p-3 text-[11px] text-red-100">
                                      {log.stack_trace}
                                    </pre>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
            </div>
          </CardContent>
        </Card>

        <Card className="flex min-h-[72vh] flex-col overflow-hidden border-border/60">
          <CardHeader className="border-b border-border/40 bg-muted/20 py-3">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold">
              <ShieldAlert className="h-4 w-4 text-orange-500" />
              Column 2: Errors & Diagnostics
              {loadingDiagnostics && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
              <Badge variant="outline" className="ml-auto">
                {diagnostics.length} issue(s)
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col gap-3 p-4">
            <div className="flex flex-wrap gap-2">
              {diagnostics.slice(0, 5).map((flaw) => (
                <Badge key={flaw.flaw_id} variant="outline">
                  Step {flaw.step_no} {flaw.category_label}
                </Badge>
              ))}
              {diagnostics.length === 0 && (
                <div className="text-sm text-muted-foreground">
                  {selectedExecution ? 'No diagnostics were extracted for this run yet.' : 'Select a run to parse failures.'}
                </div>
              )}
            </div>

            <div className="flex-1 overflow-y-auto rounded-2xl border border-border/60">
              {diagnostics.map((flaw) => {
                const selected = flaw.flaw_id === selectedFlawId;
                return (
                  <button
                    key={flaw.flaw_id}
                    onClick={() => handleFlawSelect(flaw)}
                    className={cn(
                      'w-full border-b border-border/50 px-4 py-4 text-left transition-colors last:border-b-0 hover:bg-accent/10',
                      selected && 'bg-primary/5 ring-1 ring-inset ring-primary/20',
                    )}
                  >
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5 text-orange-500">
                        {flaw.display_severity === 'critical' ? (
                          <XCircle className="h-4 w-4" />
                        ) : flaw.display_severity === 'warning' ? (
                          <AlertTriangle className="h-4 w-4" />
                        ) : (
                          <CheckCircle2 className="h-4 w-4" />
                        )}
                      </span>
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-foreground">{flaw.category_label}</span>
                          <Badge className={cn('text-[10px]', severityBadgeClass[flaw.display_severity || flaw.severity] || 'bg-slate-600 text-white')}>
                            {flaw.display_severity || flaw.severity}
                          </Badge>
                          <Badge variant="outline" className="text-[10px]">
                            Step {flaw.step_no}
                          </Badge>
                          <span className="text-[11px] text-muted-foreground">{formatTimestamp(flaw.timestamp)}</span>
                        </div>

                        <div className="text-sm text-foreground">{truncate(flaw.error_message, 220)}</div>

                        <div className="grid gap-2 text-xs text-muted-foreground">
                          <div>
                            <span className="font-medium text-foreground">Error type:</span> {flaw.status || 'Unknown'}
                          </div>
                          <div>
                            <span className="font-medium text-foreground">Triggered by:</span>{' '}
                            {flaw.test_step_description || flaw.step_description || 'No step description recorded'}
                          </div>
                          <div>
                            <span className="font-medium text-foreground">Location:</span>{' '}
                            {flaw.file_path ? `${flaw.file_path}${flaw.line_number ? `:${flaw.line_number}` : ''}` : 'Not resolved from logs'}
                          </div>
                          {flaw.stack_trace_snippet && (
                            <pre className="overflow-x-auto rounded-xl border border-border/60 bg-muted/30 p-3 text-[11px] text-muted-foreground">
                              {flaw.stack_trace_snippet}
                            </pre>
                          )}
                        </div>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <Card className="flex min-h-[72vh] flex-col overflow-hidden border-border/60">
          <CardHeader className="border-b border-border/40 bg-background py-3">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold">
              <Bot className="h-4 w-4 text-primary" />
              Column 3: Solution Terminal
              {loadingSolutions && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
              <Badge variant="outline" className="ml-auto">
                {solutions.length} solution(s)
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col gap-3 p-4">
            {!selectedFlaw && (
              <div className="flex flex-1 items-center justify-center rounded-2xl border border-dashed border-border/60 p-6 text-center text-sm text-muted-foreground">
                Select a diagnostic card to generate and inspect AI-backed fixes.
              </div>
            )}

            {selectedFlaw && (
              <>
                <div className="rounded-2xl border border-border/60 bg-muted/20 p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge className={cn('text-[10px]', severityBadgeClass[selectedFlaw.display_severity || selectedFlaw.severity] || 'bg-slate-600 text-white')}>
                      {selectedFlaw.display_severity || selectedFlaw.severity}
                    </Badge>
                    <Badge variant="outline">Step {selectedFlaw.step_no}</Badge>
                    {selectedExecution?.executor_type && <Badge variant="outline">{selectedExecution.executor_type}</Badge>}
                  </div>
                  <div className="mt-2 text-sm font-medium text-foreground">{selectedFlaw.category_label}</div>
                  <div className="mt-1 text-sm text-muted-foreground">{selectedFlaw.error_message}</div>
                </div>

                <div className="flex-1 overflow-y-auto rounded-2xl border border-border/60">
                  {loadingSolutions && solutions.length === 0 && (
                    <div className="flex items-center justify-center gap-3 p-6 text-sm text-muted-foreground">
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Generating root-cause analysis and fix suggestions...
                    </div>
                  )}

                  {solutions.length === 0 && !loadingSolutions && (
                    <div className="p-6 text-center text-sm text-muted-foreground">
                      No solution suggestions are available for the selected diagnostic yet.
                    </div>
                  )}

                  {solutions.map((solution) => {
                    const selected = solution.solution_id === selectedSolutionId;
                    const preview = previewBySolutionId[solution.solution_id];
                    const appliedFix = appliedFixes[solution.solution_id];
                    const rerun = selectedFlaw ? rerunByFlawId[selectedFlaw.flaw_id] : undefined;
                    const isConsensus = solution.type === 'ai_consensus';
                    const isHighlyRecommended =
                      solution.solution_id === highlyRecommendedSolution?.solution_id ||
                      (isConsensus && Boolean(highlyRecommendedSolution));
                    const isSecondOption = solution.solution_id === secondOptionSolution?.solution_id;
                    const typeMeta = solutionTypeMeta[solution.type] || {
                      label: solution.type,
                      className: 'bg-slate-600 text-white',
                    };

                    return (
                      <div
                        key={solution.solution_id}
                        ref={(node) => {
                          solutionRefs.current[solution.solution_id] = node;
                        }}
                        className={cn(
                          'border-b border-border/50 p-4 last:border-b-0',
                          selected && 'bg-primary/5',
                        )}
                      >
                        <button className="w-full text-left" onClick={() => void handleSolutionSelect(solution)}>
                          <div className="flex items-start gap-3">
                            <Wrench className="mt-0.5 h-4 w-4 text-primary" />
                            <div className="min-w-0 flex-1 space-y-3">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-sm font-semibold text-foreground">{solution.title}</span>
                                <Badge className={cn('text-[10px]', typeMeta.className)}>{typeMeta.label}</Badge>
                                {solution.provider && (
                                  <Badge className={cn('text-[10px]', providerBadgeClass[solution.provider] || 'bg-slate-700 text-white')}>
                                    {formatProviderLabel(solution.provider)}
                                  </Badge>
                                )}
                                <Badge variant="outline" className="text-[10px]">
                                  {solution.confidence_label || `${Math.round((solution.confidence || 0) * 100)}% confidence`}
                                </Badge>
                                {isHighlyRecommended && (
                                  <Badge className="bg-emerald-600 text-white text-[10px]">
                                    Highly Recommended
                                  </Badge>
                                )}
                                {isSecondOption && (
                                  <Badge variant="outline" className="text-[10px] border-amber-500/40 text-amber-700">
                                    2nd Option
                                  </Badge>
                                )}
                                {solution.recommended_provider && (
                                  <Badge variant="outline" className="text-[10px]">
                                    {formatRecommendationStrength(solution.recommendation_strength)}: {formatProviderLabel(solution.recommended_provider)}
                                  </Badge>
                                )}
                                {solution.model_used && (
                                  <Badge variant="outline" className="max-w-[220px] truncate text-[10px]">
                                    {solution.model_used}
                                  </Badge>
                                )}
                                {preview?.patches?.length ? (
                                  <Badge variant="outline" className="text-[10px]">
                                    {preview.patches.length} patch(es)
                                  </Badge>
                                ) : null}
                              </div>

                              <div className="space-y-2 text-sm text-muted-foreground">
                                <div>
                                  <span className="font-medium text-foreground">Root cause:</span>{' '}
                                  {solution.root_cause || solution.description}
                                </div>
                                {solution.suggested_fix && (
                                  <div>
                                    <span className="font-medium text-foreground">Fix approach:</span> {solution.suggested_fix}
                                  </div>
                                )}
                              </div>

                              {solution.comparison && (
                                <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                  <div className="mb-2 flex flex-wrap items-center gap-2 text-xs font-medium text-foreground">
                                    <Sparkles className="h-3.5 w-3.5" />
                                    Model-to-model recommendation
                                    {solution.recommended_provider && (
                                      <Badge variant="outline" className="text-[10px]">
                                        {formatRecommendationStrength(solution.recommendation_strength)}: {formatProviderLabel(solution.recommended_provider)}
                                      </Badge>
                                    )}
                                  </div>
                                  {solution.comparison.rationale && (
                                    <div className="text-xs text-muted-foreground">{solution.comparison.rationale}</div>
                                  )}
                                  {solution.comparison.unavailable_providers && solution.comparison.unavailable_providers.length > 0 && (
                                    <div className="mt-2 text-xs text-muted-foreground">
                                      Missing provider(s): {solution.comparison.unavailable_providers.map((provider) => formatProviderLabel(provider)).join(', ')}
                                    </div>
                                  )}
                                  {solution.comparison.agreement_points && solution.comparison.agreement_points.length > 0 && (
                                    <div className="mt-3 space-y-1 text-xs text-muted-foreground">
                                      <div className="font-medium text-foreground">Shared conclusions</div>
                                      {solution.comparison.agreement_points.map((point) => (
                                        <div key={point}>{point}</div>
                                      ))}
                                    </div>
                                  )}
                                  {solution.comparison.difference_points && solution.comparison.difference_points.length > 0 && (
                                    <div className="mt-3 space-y-1 text-xs text-muted-foreground">
                                      <div className="font-medium text-foreground">Points to watch</div>
                                      {solution.comparison.difference_points.map((point) => (
                                        <div key={point}>{point}</div>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              )}

                              {(solution.healed_xpath || solution.corrected_xpath) && (
                                <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 font-mono text-[11px] text-emerald-100">
                                  {solution.healed_xpath || solution.corrected_xpath}
                                </div>
                              )}

                              {selected && (
                                <div className="space-y-3">
                                  {solution.comparison?.reviews && solution.comparison.reviews.length > 0 && (
                                    <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                      <div className="mb-2 text-xs font-medium text-foreground">Model discussion</div>
                                      <div className="space-y-2 text-xs text-muted-foreground">
                                        {solution.comparison.reviews.map((review, index) => (
                                          <div key={`${review.reviewer_provider}-${index}`} className="rounded-lg border border-border/50 bg-background/80 p-2">
                                            <div className="flex flex-wrap items-center gap-2">
                                              <Badge className={cn('text-[10px]', providerBadgeClass[review.reviewer_provider] || 'bg-slate-700 text-white')}>
                                                {review.reviewer_label || formatProviderLabel(review.reviewer_provider)}
                                              </Badge>
                                              {review.reviewer_model && <Badge variant="outline" className="text-[10px]">{review.reviewer_model}</Badge>}
                                              {review.recommended_provider && (
                                                <Badge variant="outline" className="text-[10px]">
                                                  Picks {formatProviderLabel(review.recommended_provider)}
                                                </Badge>
                                              )}
                                            </div>
                                            {review.rationale && <div className="mt-2">{review.rationale}</div>}
                                          </div>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {solution.code_snippet && (
                                    <div className="rounded-xl border border-border/60 bg-muted/30 p-3">
                                      <div className="mb-2 flex items-center gap-2 text-xs font-medium text-foreground">
                                        <FileCode2 className="h-3.5 w-3.5" />
                                        Suggested code change
                                      </div>
                                      <pre className="overflow-x-auto text-[11px] text-muted-foreground">{solution.code_snippet}</pre>
                                    </div>
                                  )}

                                  {(preview?.affected_files?.length || solution.affected_files?.length) && (
                                    <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                      <div className="mb-2 text-xs font-medium text-foreground">Affected files</div>
                                      <div className="space-y-2 text-xs text-muted-foreground">
                                        {(preview?.affected_files || solution.affected_files || []).map((item) => (
                                          <div key={`${solution.solution_id}-${item.path}`} className="rounded-lg border border-border/50 bg-background/80 p-2">
                                            <div className="font-mono text-[11px] text-foreground">{item.path}</div>
                                            <div>{item.reason}</div>
                                          </div>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {solution.side_effects && solution.side_effects.length > 0 && (
                                    <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                      <div className="mb-2 text-xs font-medium text-foreground">Potential side effects</div>
                                      <div className="space-y-2 text-xs text-muted-foreground">
                                        {solution.side_effects.map((effect) => (
                                          <div key={effect}>{effect}</div>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {preview?.patches && preview.patches.length > 0 && (
                                    <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                      <div className="mb-2 flex items-center gap-2 text-xs font-medium text-foreground">
                                        <Sparkles className="h-3.5 w-3.5" />
                                        Preview diffs
                                      </div>
                                      <div className="space-y-3">
                                        {preview.patches.map((patch) => (
                                          <div key={patch.operation_id} className="rounded-xl border border-border/60 bg-background/80 p-3">
                                            <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                                              <Badge variant="outline">{patch.kind}</Badge>
                                              <span className="font-mono text-foreground">{patch.path}</span>
                                            </div>
                                            <div className="mb-2 text-xs text-muted-foreground">{patch.summary}</div>
                                            <pre className="max-h-48 overflow-auto rounded-lg bg-slate-950 p-3 text-[11px] text-slate-100">
                                              {patch.diff}
                                            </pre>
                                          </div>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {appliedFix && (
                                    <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-100">
                                      <div className="font-medium text-emerald-200">
                                        Applied at {formatTimestamp(appliedFix.appliedAt)}
                                      </div>
                                      <div className="mt-2 space-y-1">
                                        {appliedFix.changesApplied.map((change) => (
                                          <div key={change}>{change}</div>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {rerun && (
                                    <div className="rounded-xl border border-border/60 bg-muted/20 p-3">
                                      <div className="mb-2 flex items-center gap-2 text-xs font-medium text-foreground">
                                        <Play className="h-3.5 w-3.5" />
                                        Latest rerun result
                                      </div>
                                      <div className="flex flex-wrap items-center gap-2">
                                        {statusBadge(rerun.step_result?.status || rerun.rerun_result?.status)}
                                        <Badge variant="outline">Step {rerun.step_no}</Badge>
                                        <Badge variant="outline">{rerun.diagnostics?.length || 0} diagnostics</Badge>
                                      </div>
                                      {rerun.step_result?.error_message && (
                                        <div className="mt-2 text-xs text-muted-foreground">{rerun.step_result.error_message}</div>
                                      )}
                                      {rerun.raw_logs && rerun.raw_logs.length > 0 && (
                                        <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-slate-950 p-3 text-[11px] text-slate-100">
                                          {rerun.raw_logs.map((log) => `#${log.line_no} ${log.message}`).join('\n')}
                                        </pre>
                                      )}
                                    </div>
                                  )}
                                </div>
                              )}
                            </div>
                          </div>
                        </button>

                        <div className="mt-4 flex flex-wrap items-center gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void handleSolutionSelect(solution)}
                            disabled={previewingSolutionId === solution.solution_id}
                          >
                            View Analysis
                          </Button>

                          {!isConsensus && (
                            <Button
                              size="sm"
                              onClick={() => void openPreviewModal(solution)}
                              disabled={!solution.can_implement || previewingSolutionId === solution.solution_id}
                            >
                              {previewingSolutionId === solution.solution_id ? (
                                <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                              ) : (
                                <Wrench className="mr-1 h-4 w-4" />
                              )}
                              Implement Fix
                            </Button>
                          )}

                          {isConsensus && highlyRecommendedSolution && (
                            <Button
                              size="sm"
                              onClick={() => void openPreviewModal(highlyRecommendedSolution)}
                              disabled={!highlyRecommendedSolution.can_implement || previewingSolutionId === highlyRecommendedSolution.solution_id}
                            >
                              {previewingSolutionId === highlyRecommendedSolution.solution_id ? (
                                <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                              ) : (
                                <Wrench className="mr-1 h-4 w-4" />
                              )}
                              {highlyRecommendedSolution.provider && highlyRecommendedSolution.provider !== 'consensus'
                                ? `Implement Highly Recommended ${formatProviderLabel(highlyRecommendedSolution.provider)} Fix`
                                : 'Implement Highly Recommended Fix'}
                            </Button>
                          )}

                          {isConsensus && secondOptionSolution && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void openPreviewModal(secondOptionSolution)}
                              disabled={!secondOptionSolution.can_implement || previewingSolutionId === secondOptionSolution.solution_id}
                            >
                              {previewingSolutionId === secondOptionSolution.solution_id ? (
                                <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                              ) : (
                                <Wrench className="mr-1 h-4 w-4" />
                              )}
                              {secondOptionSolution.provider
                                ? `Preview 2nd Option: ${formatProviderLabel(secondOptionSolution.provider)}`
                                : 'Preview 2nd Option'}
                            </Button>
                          )}

                          {appliedFix && (
                            <>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleRerunFailedStep(solution)}
                                disabled={rerunningFlawId === selectedFlaw?.flaw_id}
                              >
                                {rerunningFlawId === selectedFlaw?.flaw_id ? (
                                  <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                                ) : (
                                  <Play className="mr-1 h-4 w-4" />
                                )}
                                Re-run Failed Step
                              </Button>

                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleRevert(solution)}
                                disabled={revertingSolutionId === solution.solution_id}
                              >
                                {revertingSolutionId === solution.solution_id ? (
                                  <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                                ) : (
                                  <RotateCcw className="mr-1 h-4 w-4" />
                                )}
                                Revert
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <Dialog open={Boolean(previewModalSolutionId)} onOpenChange={(open) => !open && setPreviewModalSolutionId(null)}>
        <DialogContent className="max-w-6xl">
          <DialogHeader>
            <DialogTitle>Review diff preview before applying</DialogTitle>
            <DialogDescription>
              This modal shows every file and database patch the debugger is ready to apply. Nothing is written until you confirm.
            </DialogDescription>
          </DialogHeader>

          <div className="max-h-[70vh] space-y-4 overflow-y-auto pr-2">
            {previewModalSolution && previewModalFlaw && (
              <div className="rounded-xl border border-border/60 bg-muted/20 p-4">
                <div className="text-sm font-semibold text-foreground">{previewModalSolution.title}</div>
                <div className="mt-1 text-sm text-muted-foreground">
                  {previewModalSolution.root_cause || previewModalSolution.description}
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Badge variant="outline">Step {previewModalFlaw.step_no}</Badge>
                  <Badge variant="outline">{previewModalData?.operation_count || 0} operations</Badge>
                </div>
              </div>
            )}

            {previewModalData?.changes_summary && previewModalData.changes_summary.length > 0 && (
              <div className="rounded-xl border border-border/60 bg-muted/20 p-4">
                <div className="mb-2 text-sm font-semibold text-foreground">Change summary</div>
                <div className="space-y-2 text-sm text-muted-foreground">
                  {previewModalData.changes_summary.map((change) => (
                    <div key={change}>{change}</div>
                  ))}
                </div>
              </div>
            )}

            {previewModalData?.patches?.map((patch) => (
              <div key={patch.operation_id} className="rounded-xl border border-border/60 bg-background p-4">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <Badge variant="outline">{patch.kind}</Badge>
                  <span className="font-mono text-sm text-foreground">{patch.path}</span>
                </div>
                <div className="mb-3 text-sm text-muted-foreground">{patch.summary}</div>
                <pre className="max-h-[26vh] overflow-auto rounded-xl bg-slate-950 p-4 text-[11px] text-slate-100">
                  {patch.diff}
                </pre>
              </div>
            ))}
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => setPreviewModalSolutionId(null)}>
              Cancel
            </Button>
            <Button onClick={() => void handleConfirmApply()} disabled={!previewModalData?.preview_id || applyingSolutionId === previewModalSolutionId}>
              {applyingSolutionId === previewModalSolutionId ? (
                <Loader2 className="mr-1 h-4 w-4 animate-spin" />
              ) : (
                <Wrench className="mr-1 h-4 w-4" />
              )}
              Confirm & Apply Fix
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default ExecutionDebugger;
