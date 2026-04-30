import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ScrollArea } from '@/components/ui/scroll-area';
import {
  Activity,
  CheckCircle,
  ChevronDown,
  ChevronRight,
  Clock,
  Globe,
  Loader2,
  MousePointerClick,
  Network,
  Play,
  TerminalSquare,
  Type,
  XCircle,
  Zap,
} from 'lucide-react';
import io from 'socket.io-client';
import { buildApiUrl } from '@/config/api';

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

interface StepEvent {
  event_type: 'step_started' | 'step_completed' | 'run_started' | 'run_completed' | 'network_activity';
  execution_id: string;
  step_number?: number;
  action_type?: string;
  element_name?: string;
  description?: string;
  selector?: string;
  values?: string;
  selected_mode?: string;
  adapter?: string;
  status?: string;
  duration_ms?: number;
  error_message?: string;
  adapter_used?: string;
  data?: Record<string, any>;
  started_at?: string;
  finished_at?: string;
  // run-level
  testcase_name?: string;
  total_steps?: number;
  browser?: string;
  headless?: boolean;
  profile?: string;
  passed_steps?: number;
  failed_steps?: number;
  execution_time?: string;
  // network
  requests?: NetworkRequest[];
}

interface NetworkRequest {
  url: string;
  method: string;
  status: number;
  resource_type: string;
  timing_ms: number;
  failed: boolean;
}

interface ExtremeLivePanelProps {
  executionId: string;
  onClose?: () => void;
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

const ACTION_ICONS: Record<string, React.ReactNode> = {
  CLICK: <MousePointerClick className="w-3.5 h-3.5" />,
  DOUBLE_CLICK: <MousePointerClick className="w-3.5 h-3.5" />,
  TYPE: <Type className="w-3.5 h-3.5" />,
  CLICK_AND_TYPE: <Type className="w-3.5 h-3.5" />,
  CLEAR_AND_TYPE: <Type className="w-3.5 h-3.5" />,
  NAVIGATE_TO_URL: <Globe className="w-3.5 h-3.5" />,
  OPEN_URL: <Globe className="w-3.5 h-3.5" />,
  OPEN_BROWSER: <Globe className="w-3.5 h-3.5" />,
  VERIFY_TEXT: <CheckCircle className="w-3.5 h-3.5" />,
  VERIFY_VISIBLE: <CheckCircle className="w-3.5 h-3.5" />,
  VERIFY_URL_CONTAINS: <CheckCircle className="w-3.5 h-3.5" />,
  WAIT: <Clock className="w-3.5 h-3.5" />,
  SMART_WAIT: <Clock className="w-3.5 h-3.5" />,
  SCREENSHOT: <Activity className="w-3.5 h-3.5" />,
  PRESS_KEY: <TerminalSquare className="w-3.5 h-3.5" />,
};

function getActionIcon(action: string) {
  return ACTION_ICONS[action?.toUpperCase()] || <Zap className="w-3.5 h-3.5" />;
}

function formatDuration(ms: number) {
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function statusColor(status?: string) {
  switch (status?.toUpperCase()) {
    case 'PASS':
      return 'text-green-500';
    case 'FAIL':
      return 'text-red-500';
    default:
      return 'text-blue-500';
  }
}

function statusBg(status?: string) {
  switch (status?.toUpperCase()) {
    case 'PASS':
      return 'bg-green-50 border-green-200';
    case 'FAIL':
      return 'bg-red-50 border-red-200';
    default:
      return 'bg-blue-50 border-blue-200';
  }
}

/* ------------------------------------------------------------------ */
/*  Step Row                                                           */
/* ------------------------------------------------------------------ */

const StepRow: React.FC<{
  step: StepEvent;
  isRunning: boolean;
  expanded: boolean;
  onToggle: () => void;
}> = ({ step, isRunning, expanded, onToggle }) => {
  const action = step.action_type || 'UNKNOWN';
  const status = step.status;

  return (
    <div className={`border-l-2 ${status === 'PASS' ? 'border-l-green-400' : status === 'FAIL' ? 'border-l-red-400' : 'border-l-blue-400'} mb-0.5`}>
      {/* Main row */}
      <button
        onClick={onToggle}
        className={`w-full flex items-center gap-2 px-3 py-2 text-left text-xs hover:bg-gray-50 transition-colors ${isRunning ? 'bg-blue-50/60 animate-pulse' : ''}`}
      >
        {/* Expand chevron */}
        {expanded ? (
          <ChevronDown className="w-3 h-3 text-gray-400 shrink-0" />
        ) : (
          <ChevronRight className="w-3 h-3 text-gray-400 shrink-0" />
        )}

        {/* Step number */}
        <span className="w-5 text-center font-mono text-gray-400 shrink-0">
          {step.step_number}
        </span>

        {/* Status indicator */}
        {isRunning ? (
          <Loader2 className="w-3.5 h-3.5 text-blue-500 animate-spin shrink-0" />
        ) : status === 'PASS' ? (
          <CheckCircle className="w-3.5 h-3.5 text-green-500 shrink-0" />
        ) : status === 'FAIL' ? (
          <XCircle className="w-3.5 h-3.5 text-red-500 shrink-0" />
        ) : (
          <Clock className="w-3.5 h-3.5 text-gray-400 shrink-0" />
        )}

        {/* Action icon */}
        <span className="text-gray-500 shrink-0">{getActionIcon(action)}</span>

        {/* Action label */}
        <span className="font-medium text-gray-700 truncate">
          {action.replace(/_/g, ' ')}
        </span>

        {/* Element name */}
        {step.element_name && (
          <span className="text-gray-400 truncate max-w-[120px]">
            {step.element_name}
          </span>
        )}

        {/* Spacer */}
        <span className="flex-1" />

        {/* Duration */}
        {step.duration_ms !== undefined && (
          <span className="font-mono text-[10px] text-gray-400 shrink-0">
            {formatDuration(step.duration_ms)}
          </span>
        )}
      </button>

      {/* Expanded details */}
      {expanded && (
        <div className="px-4 py-2 bg-gray-50 border-t border-gray-100 text-[11px] space-y-1.5">
          {step.description && (
            <div>
              <span className="text-gray-400">Description: </span>
              <span className="text-gray-700">{step.description}</span>
            </div>
          )}
          {step.selector && (
            <div>
              <span className="text-gray-400">Selector: </span>
              <code className="bg-gray-200 px-1 py-0.5 rounded text-[10px] break-all">
                {step.selector}
              </code>
            </div>
          )}
          {step.values && (
            <div>
              <span className="text-gray-400">Values: </span>
              <span className="text-gray-700 font-medium">{String(step.values)}</span>
            </div>
          )}
          {step.adapter_used && (
            <div>
              <span className="text-gray-400">Adapter: </span>
              <Badge variant="outline" className="text-[10px] py-0 h-4">
                {step.adapter_used}
              </Badge>
            </div>
          )}
          {step.error_message && (
            <div className="text-red-600 bg-red-50 p-1.5 rounded border border-red-100">
              {step.error_message}
            </div>
          )}
          {step.data && Object.keys(step.data).length > 0 && (
            <details className="cursor-pointer">
              <summary className="text-gray-400">Response data</summary>
              <pre className="mt-1 text-[10px] bg-white p-2 rounded border max-h-32 overflow-auto">
                {JSON.stringify(step.data, null, 2)}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
};

/* ------------------------------------------------------------------ */
/*  Network Row                                                        */
/* ------------------------------------------------------------------ */

const NetworkRow: React.FC<{ req: NetworkRequest }> = ({ req }) => {
  const isError = req.failed || req.status >= 400;
  return (
    <div className={`flex items-center gap-2 px-3 py-1 text-[10px] ${isError ? 'bg-red-50' : ''}`}>
      <span className={`font-mono font-bold w-8 text-right ${isError ? 'text-red-500' : 'text-green-600'}`}>
        {req.status || '---'}
      </span>
      <Badge variant="outline" className="text-[9px] py-0 h-3.5 shrink-0">
        {req.method}
      </Badge>
      <span className="text-gray-500 truncate flex-1" title={req.url}>
        {req.url.replace(/https?:\/\/[^/]+/, '')}
      </span>
      <span className="text-gray-400 font-mono shrink-0">
        {req.resource_type}
      </span>
    </div>
  );
};

/* ------------------------------------------------------------------ */
/*  Main Panel                                                         */
/* ------------------------------------------------------------------ */

const ExtremeLivePanel: React.FC<ExtremeLivePanelProps> = ({ executionId, onClose }) => {
  const [events, setEvents] = useState<StepEvent[]>([]);
  const [networkRequests, setNetworkRequests] = useState<NetworkRequest[]>([]);
  const [runInfo, setRunInfo] = useState<StepEvent | null>(null);
  const [runCompleted, setRunCompleted] = useState<StepEvent | null>(null);
  const [expandedStep, setExpandedStep] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<'steps' | 'network'>('steps');
  const bottomRef = useRef<HTMLDivElement>(null);

  // Derive step states
  const stepMap = useMemo(() => {
    const map = new Map<number, StepEvent>();
    for (const evt of events) {
      if (evt.step_number !== undefined) {
        const existing = map.get(evt.step_number);
        if (!existing || evt.event_type === 'step_completed') {
          map.set(evt.step_number, evt);
        }
      }
    }
    return map;
  }, [events]);

  const completedSteps = useMemo(
    () => events.filter((e) => e.event_type === 'step_completed'),
    [events]
  );
  const runningStep = useMemo(() => {
    const started = events.filter((e) => e.event_type === 'step_started');
    const completedNums = new Set(completedSteps.map((e) => e.step_number));
    return started.find((e) => e.step_number !== undefined && !completedNums.has(e.step_number)) || null;
  }, [events, completedSteps]);

  const passCount = completedSteps.filter((e) => e.status === 'PASS').length;
  const failCount = completedSteps.filter((e) => e.status === 'FAIL').length;
  const totalSteps = runInfo?.total_steps || stepMap.size;

  // Connect to SocketIO
  useEffect(() => {
    if (!executionId) return;

    // Fetch existing events first (late-joiner replay)
    fetch(buildApiUrl(`/api/extreme/live/${executionId}/events`))
      .then((r) => r.json())
      .then((data) => {
        if (data.events?.length) {
          setEvents(data.events);
        }
      })
      .catch(() => {});

    const socket = io(buildApiUrl(''), { transports: ['websocket', 'polling'] });

    socket.on('connect', () => {
      socket.emit('join_extreme_live', { execution_id: executionId });
    });

    socket.on('extreme_step_event', (data: StepEvent) => {
      setEvents((prev) => [...prev, data]);
    });

    socket.on('extreme_run_event', (data: StepEvent) => {
      if (data.event_type === 'run_started') setRunInfo(data);
      if (data.event_type === 'run_completed') setRunCompleted(data);
      setEvents((prev) => [...prev, data]);
    });

    socket.on('extreme_network_event', (data: any) => {
      if (data.requests?.length) {
        setNetworkRequests((prev) => [...prev, ...data.requests]);
      }
    });

    socket.on('extreme_live_replay', (data: any) => {
      if (data.events?.length) {
        setEvents(data.events);
      }
    });

    return () => {
      socket.emit('leave_extreme_live', { execution_id: executionId });
      socket.disconnect();
    };
  }, [executionId]);

  // Auto-scroll
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [events]);

  const sortedSteps = useMemo(() => {
    return Array.from(stepMap.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([num, evt]) => evt);
  }, [stepMap]);

  const toggleStep = useCallback(
    (num: number) => setExpandedStep((prev) => (prev === num ? null : num)),
    []
  );

  const isRunDone = !!runCompleted;
  const overallStatus = runCompleted?.status;

  return (
    <Card className="w-full max-w-md border-gray-200 bg-white shadow-lg flex flex-col max-h-[85vh]">
      {/* Header */}
      <CardHeader className="p-3 border-b bg-gradient-to-r from-gray-900 to-gray-800">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded bg-yellow-500 flex items-center justify-center">
              <Zap className="w-4 h-4 text-white" />
            </div>
            <div>
              <CardTitle className="text-sm text-white font-semibold">
                EXtreme Runner
              </CardTitle>
              <p className="text-[10px] text-gray-400">
                {runInfo?.testcase_name || 'Waiting for execution...'}
              </p>
            </div>
          </div>

          {/* Status pill */}
          {isRunDone ? (
            <Badge
              className={`text-[10px] ${
                overallStatus === 'PASS'
                  ? 'bg-green-600 text-white'
                  : 'bg-red-600 text-white'
              }`}
            >
              {overallStatus}
            </Badge>
          ) : runningStep ? (
            <Badge className="text-[10px] bg-blue-600 text-white animate-pulse">
              Running
            </Badge>
          ) : (
            <Badge variant="outline" className="text-[10px] text-gray-400 border-gray-600">
              Idle
            </Badge>
          )}
        </div>

        {/* Stats bar */}
        <div className="flex items-center gap-3 mt-2 text-[10px] text-gray-400">
          <span className="flex items-center gap-1">
            <Play className="w-3 h-3" /> {completedSteps.length}/{totalSteps} steps
          </span>
          <span className="flex items-center gap-1 text-green-400">
            <CheckCircle className="w-3 h-3" /> {passCount}
          </span>
          <span className="flex items-center gap-1 text-red-400">
            <XCircle className="w-3 h-3" /> {failCount}
          </span>
          {runInfo?.browser && (
            <span className="flex items-center gap-1">
              <Globe className="w-3 h-3" /> {runInfo.browser}
            </span>
          )}
          {runInfo?.profile && (
            <Badge variant="outline" className="text-[9px] py-0 h-3.5 border-gray-600 text-gray-400">
              {runInfo.profile}
            </Badge>
          )}
        </div>

        {/* Progress bar */}
        <div className="mt-2 h-1 bg-gray-700 rounded-full overflow-hidden">
          <div
            className={`h-full transition-all duration-300 ${failCount > 0 ? 'bg-red-500' : 'bg-green-500'}`}
            style={{ width: `${totalSteps > 0 ? (completedSteps.length / totalSteps) * 100 : 0}%` }}
          />
        </div>
      </CardHeader>

      {/* Tab bar */}
      <div className="flex border-b text-xs">
        <button
          onClick={() => setActiveTab('steps')}
          className={`flex-1 py-1.5 text-center font-medium transition-colors ${
            activeTab === 'steps'
              ? 'border-b-2 border-yellow-500 text-yellow-600'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          Steps ({completedSteps.length})
        </button>
        <button
          onClick={() => setActiveTab('network')}
          className={`flex-1 py-1.5 text-center font-medium transition-colors ${
            activeTab === 'network'
              ? 'border-b-2 border-yellow-500 text-yellow-600'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          <span className="flex items-center justify-center gap-1">
            <Network className="w-3 h-3" /> Network ({networkRequests.length})
          </span>
        </button>
      </div>

      {/* Content */}
      <ScrollArea className="flex-1 min-h-0">
        <CardContent className="p-0">
          {activeTab === 'steps' && (
            <div>
              {sortedSteps.length === 0 && (
                <div className="p-6 text-center text-gray-400 text-xs">
                  <Loader2 className="w-6 h-6 mx-auto mb-2 animate-spin" />
                  Waiting for steps...
                </div>
              )}
              {sortedSteps.map((step) => (
                <StepRow
                  key={step.step_number}
                  step={step}
                  isRunning={runningStep?.step_number === step.step_number}
                  expanded={expandedStep === step.step_number}
                  onToggle={() => toggleStep(step.step_number!)}
                />
              ))}
              <div ref={bottomRef} />
            </div>
          )}

          {activeTab === 'network' && (
            <div>
              {networkRequests.length === 0 && (
                <div className="p-6 text-center text-gray-400 text-xs">
                  No network requests captured yet
                </div>
              )}
              {networkRequests.map((req, i) => (
                <NetworkRow key={i} req={req} />
              ))}
            </div>
          )}
        </CardContent>
      </ScrollArea>

      {/* Footer */}
      {isRunDone && (
        <div
          className={`p-2 text-center text-xs font-medium border-t ${
            overallStatus === 'PASS' ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-700'
          }`}
        >
          Execution {overallStatus === 'PASS' ? 'passed' : 'failed'} in{' '}
          {runCompleted?.execution_time || '--'}
          {runCompleted?.error_message && (
            <div className="mt-1 text-[10px] text-red-500 truncate">
              {runCompleted.error_message}
            </div>
          )}
        </div>
      )}
    </Card>
  );
};

export default ExtremeLivePanel;
