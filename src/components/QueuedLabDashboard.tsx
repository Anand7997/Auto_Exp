import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ArrowLeft, Clock, Database, PlayCircle, RefreshCw, AlertTriangle, Filter, Trash2 } from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { useAuthorization } from '@/hooks/useAuthorization';
import { formatExecutionDate } from '@/lib/utils';
import {
  executionLabService,
  type QueuedLabResponse,
  type QueuedTestcaseRecord,
} from '@/services/executionLabService';

interface QueuedLabDashboardProps {
  onBack?: () => void;
}

const NON_IMMEDIATE_STATUSES = new Set(['running', 'dispatching', 'cancellation_requested']);

const QueuedLabDashboard: React.FC<QueuedLabDashboardProps> = ({ onBack }) => {
  const [queuedItems, setQueuedItems] = useState<QueuedTestcaseRecord[]>([]);
  const [summary, setSummary] = useState<QueuedLabResponse['summary']>({ total: 0, counts: {} });
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isExecutingImmediately, setIsExecutingImmediately] = useState(false);
  const [deletingQueueItemKey, setDeletingQueueItemKey] = useState<string | null>(null);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [executorFilter, setExecutorFilter] = useState('all');
  const [environmentFilter, setEnvironmentFilter] = useState('all');
  const [selectedQueueItems, setSelectedQueueItems] = useState<string[]>([]);
  const [immediateExecutionMode, setImmediateExecutionMode] = useState<'sequential' | 'parallel'>('sequential');

  const { authorized, loading: authLoading, error: authError } = useAuthorization('test_lab');
  const { toast } = useToast();

  const loadQueuedLab = useCallback(async (silent = false) => {
    if (!silent) {
      setIsLoading(true);
    } else {
      setIsRefreshing(true);
    }

    try {
      const data = await executionLabService.getQueuedTestcases();
      setQueuedItems(data.items || []);
      setSummary(data.summary || { total: 0, counts: {} });
      setLastRefreshedAt(new Date().toISOString());
    } catch (error) {
      console.error('Failed to load queued lab data:', error);
      if (!silent) {
        toast({
          title: 'Queued Lab Load Failed',
          description: error instanceof Error ? error.message : 'Failed to load queued lab data',
          variant: 'destructive',
        });
      }
    } finally {
      if (!silent) {
        setIsLoading(false);
      } else {
        setIsRefreshing(false);
      }
    }
  }, [toast]);

  useEffect(() => {
    if (!authorized) {
      return;
    }

    loadQueuedLab();

    const intervalId = window.setInterval(() => {
      loadQueuedLab(true);
    }, 15000);

    const handleQueuedRun = () => {
      loadQueuedLab(true);
    };

    window.addEventListener('executionLabRunQueued', handleQueuedRun);
    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener('executionLabRunQueued', handleQueuedRun);
    };
  }, [authorized, loadQueuedLab]);

  useEffect(() => {
    const executableKeys = new Set(
      queuedItems
        .filter((item) => !NON_IMMEDIATE_STATUSES.has((item.queue_status || '').toLowerCase()))
        .map((item) => item.queue_item_key)
    );
    setSelectedQueueItems((prev) => prev.filter((key) => executableKeys.has(key)));
  }, [queuedItems]);

  const statusClass = (status: string) => {
    switch ((status || '').toLowerCase()) {
      case 'completed':
        return 'bg-green-500/20 text-green-700';
      case 'failed':
      case 'cancelled':
        return 'bg-red-500/20 text-red-700';
      case 'running':
      case 'dispatching':
        return 'bg-blue-500/20 text-blue-700';
      case 'queued':
      case 'scheduled':
      case 'retry_pending':
      case 'cancellation_requested':
        return 'bg-amber-500/20 text-amber-700';
      default:
        return 'bg-slate-500/20 text-slate-700';
    }
  };

  const executorOptions = useMemo(
    () => Array.from(new Set(queuedItems.map((item) => item.executor_type).filter(Boolean))).sort(),
    [queuedItems]
  );
  const environmentOptions = useMemo(
    () => Array.from(new Set(queuedItems.map((item) => item.environment_profile).filter(Boolean))).sort(),
    [queuedItems]
  );

  const filteredQueuedItems = useMemo(() => {
    const searchToken = searchQuery.trim().toLowerCase();
    return queuedItems.filter((item) => {
      if (statusFilter !== 'all' && item.queue_status !== statusFilter) {
        return false;
      }
      if (executorFilter !== 'all' && item.executor_type !== executorFilter) {
        return false;
      }
      if (environmentFilter !== 'all' && item.environment_profile !== environmentFilter) {
        return false;
      }
      if (!searchToken) {
        return true;
      }

      return [
        item.testcase_name,
        item.testcase_id,
        item.suite_name,
        item.project_name,
        item.module_name,
        item.executor_type,
        item.agent_pool,
        item.environment_profile,
        item.submitted_by,
        item.run_id,
      ]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(searchToken));
    });
  }, [environmentFilter, executorFilter, queuedItems, searchQuery, statusFilter]);

  const executableFilteredItems = filteredQueuedItems.filter(
    (item) => !NON_IMMEDIATE_STATUSES.has((item.queue_status || '').toLowerCase())
  );
  const allFilteredSelected =
    executableFilteredItems.length > 0 &&
    executableFilteredItems.every((item) => selectedQueueItems.includes(item.queue_item_key));

  const handleToggleSelectAll = (checked: boolean) => {
    if (checked) {
      const nextKeys = new Set(selectedQueueItems);
      executableFilteredItems.forEach((item) => nextKeys.add(item.queue_item_key));
      setSelectedQueueItems(Array.from(nextKeys));
      return;
    }

    const filteredKeys = new Set(executableFilteredItems.map((item) => item.queue_item_key));
    setSelectedQueueItems((prev) => prev.filter((key) => !filteredKeys.has(key)));
  };

  const handleToggleSelectOne = (queueItemKey: string, checked: boolean) => {
    setSelectedQueueItems((prev) => {
      if (checked) {
        return prev.includes(queueItemKey) ? prev : [...prev, queueItemKey];
      }
      return prev.filter((item) => item !== queueItemKey);
    });
  };

  const handleExecuteImmediately = async () => {
    if (selectedQueueItems.length === 0) {
      toast({
        title: 'No Testcases Selected',
        description: 'Please select at least one queued testcase to execute immediately.',
        variant: 'destructive',
      });
      return;
    }

    setIsExecutingImmediately(true);
    try {
      const response = await executionLabService.executeQueuedImmediately(selectedQueueItems, immediateExecutionMode);
      const startedExecutions = response.batches.map((batch) => batch.execution_id).join(', ');
      setSelectedQueueItems([]);
      await loadQueuedLab(true);
      toast({
        title: 'Immediate Execution Started',
        description:
          response.batches.length === 1
            ? `Started ${immediateExecutionMode} execution with ID ${startedExecutions}.`
            : `Started ${response.batches.length} execution batches in ${immediateExecutionMode} mode.`,
      });
    } catch (error) {
      console.error('Failed to execute queued testcases immediately:', error);
      toast({
        title: 'Immediate Execution Failed',
        description: error instanceof Error ? error.message : 'Failed to execute queued testcases immediately',
        variant: 'destructive',
      });
    } finally {
      setIsExecutingImmediately(false);
    }
  };

  const handleDeleteQueuedItem = async (item: QueuedTestcaseRecord) => {
    const currentStatus = (item.queue_status || '').toLowerCase();
    if (NON_IMMEDIATE_STATUSES.has(currentStatus)) {
      toast({
        title: 'Delete Unavailable',
        description: 'This queued testcase is already active and cannot be deleted right now.',
        variant: 'destructive',
      });
      return;
    }

    const confirmed = window.confirm(`Delete "${item.testcase_name}" from the queued lab?`);
    if (!confirmed) {
      return;
    }

    setDeletingQueueItemKey(item.queue_item_key);
    try {
      await executionLabService.deleteQueuedTestcase(item.queue_item_key);
      setSelectedQueueItems((prev) => prev.filter((key) => key !== item.queue_item_key));
      await loadQueuedLab(true);
      toast({
        title: 'Queued Testcase Deleted',
        description: `${item.testcase_name} was removed from the queued lab.`,
      });
    } catch (error) {
      console.error('Failed to delete queued testcase:', error);
      toast({
        title: 'Delete Failed',
        description: error instanceof Error ? error.message : 'Failed to delete queued testcase',
        variant: 'destructive',
      });
    } finally {
      setDeletingQueueItemKey(null);
    }
  };

  if (authLoading) {
    return (
      <Card className="bg-white border-gray-200">
        <CardContent className="p-8 text-center">
          <div className="flex items-center justify-center space-x-2 text-gray-600">
            <RefreshCw className="w-4 h-4 animate-spin" />
            <span>Checking authorization...</span>
          </div>
        </CardContent>
      </Card>
    );
  }

  if (authError) {
    return (
      <Card className="bg-white border-gray-200">
        <CardContent className="p-8 text-center">
          <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <p className="text-red-600">Error checking authorization: {authError}</p>
        </CardContent>
      </Card>
    );
  }

  if (!authorized) {
    return (
      <Card className="bg-white border-gray-200">
        <CardContent className="p-8 text-center">
          <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <h2 className="text-2xl font-bold text-gray-900 mb-2">Access Denied</h2>
          <p className="text-gray-600">You are not allowed to access the Queued Lab function.</p>
        </CardContent>
      </Card>
    );
  }

  const activeCount =
    (summary.counts.queued || 0) +
    (summary.counts.scheduled || 0) +
    (summary.counts.dispatching || 0) +
    (summary.counts.running || 0);

  return (
    <div className="space-y-6">
      <Card className="bg-white border-gray-200">
        <CardHeader>
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-center space-x-3">
              <div className="w-12 h-12 rounded-lg bg-orange-500 flex items-center justify-center">
                <Database className="w-6 h-6 text-white" />
              </div>
              <div>
                <CardTitle className="text-2xl text-gray-900">Queued Lab Dashboard</CardTitle>
                <p className="text-gray-600">
                  Persisted execution-lab queue records for every testcase submitted to managed execution.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                onClick={() => loadQueuedLab(true)}
                className="border-gray-200 text-gray-700"
                disabled={isRefreshing}
              >
                <RefreshCw className={`w-4 h-4 mr-2 ${isRefreshing ? 'animate-spin' : ''}`} />
                Refresh
              </Button>
              {onBack && (
                <Button variant="outline" onClick={onBack} className="border-gray-200 text-gray-700">
                  <ArrowLeft className="w-4 h-4 mr-2" />
                  Back
                </Button>
              )}
            </div>
          </div>
        </CardHeader>
      </Card>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <Card className="bg-white border-gray-200">
          <CardContent className="p-5">
            <p className="text-sm text-gray-600">Total Queued Items</p>
            <p className="mt-2 text-3xl font-bold text-gray-900">{summary.total}</p>
          </CardContent>
        </Card>
        <Card className="bg-white border-gray-200">
          <CardContent className="p-5">
            <p className="text-sm text-gray-600">Active Queue</p>
            <p className="mt-2 text-3xl font-bold text-amber-700">{activeCount}</p>
          </CardContent>
        </Card>
        <Card className="bg-white border-gray-200">
          <CardContent className="p-5">
            <p className="text-sm text-gray-600">Running</p>
            <p className="mt-2 text-3xl font-bold text-blue-700">{summary.counts.running || 0}</p>
          </CardContent>
        </Card>
        <Card className="bg-white border-gray-200">
          <CardContent className="p-5">
            <p className="text-sm text-gray-600">Completed</p>
            <p className="mt-2 text-3xl font-bold text-green-700">{summary.counts.completed || 0}</p>
          </CardContent>
        </Card>
      </div>

      <Card className="bg-white border-gray-200">
        <CardHeader className="space-y-4">
          <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <CardTitle className="text-lg text-gray-900">Queued Testcases</CardTitle>
              <p className="text-sm text-gray-600">
                Last refreshed: {lastRefreshedAt ? formatExecutionDate(lastRefreshedAt) : 'Not loaded yet'}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Badge className="bg-slate-200 text-slate-700">Queued {summary.counts.queued || 0}</Badge>
              <Badge className="bg-slate-200 text-slate-700">Scheduled {summary.counts.scheduled || 0}</Badge>
              <Badge className="bg-slate-200 text-slate-700">Failed {summary.counts.failed || 0}</Badge>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-4">
            <div className="lg:col-span-2">
              <Input
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Filter by testcase, suite, executor, pool, environment, run id..."
              />
            </div>
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Filter by status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                {Object.keys(summary.counts)
                  .sort()
                  .map((status) => (
                    <SelectItem key={status} value={status}>
                      {status}
                    </SelectItem>
                  ))}
              </SelectContent>
            </Select>
            <Select value={executorFilter} onValueChange={setExecutorFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Filter by executor" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Executors</SelectItem>
                {executorOptions.map((executor) => (
                  <SelectItem key={executor} value={executor}>
                    {executor.toUpperCase()}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-4">
            <Select value={environmentFilter} onValueChange={setEnvironmentFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Filter by environment" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Environments</SelectItem>
                {environmentOptions.map((environment) => (
                  <SelectItem key={environment} value={environment}>
                    {environment}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="lg:col-span-3 flex items-center gap-2 text-sm text-gray-600">
              <Filter className="w-4 h-4" />
              Showing {filteredQueuedItems.length} of {queuedItems.length} queued testcase records
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {isLoading ? (
            <div className="py-10 text-center text-gray-600">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-3" />
              Loading queued lab data...
            </div>
          ) : filteredQueuedItems.length === 0 ? (
            <div className="py-10 text-center text-gray-600">
              <Clock className="w-10 h-10 mx-auto mb-3 text-gray-400" />
              <h3 className="text-lg font-semibold text-gray-900 mb-2">No queued testcases found</h3>
              <p>Adjust the filters or queue new testcases from the execution dashboard.</p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-gray-200">
                      <th className="px-3 py-3 text-left text-gray-600">
                        <Checkbox
                          checked={allFilteredSelected}
                          onCheckedChange={(checked) => handleToggleSelectAll(Boolean(checked))}
                          aria-label="Select all filtered queued testcases"
                        />
                      </th>
                      <th className="px-3 py-3 text-left text-gray-600">Test Case</th>
                      <th className="px-3 py-3 text-left text-gray-600">Suite / Scope</th>
                      <th className="px-3 py-3 text-left text-gray-600">Executor</th>
                      <th className="px-3 py-3 text-left text-gray-600">Pool / Agent</th>
                      <th className="px-3 py-3 text-left text-gray-600">Environment</th>
                      <th className="px-3 py-3 text-left text-gray-600">Scheduled For</th>
                      <th className="px-3 py-3 text-left text-gray-600">Queued At</th>
                      <th className="px-3 py-3 text-left text-gray-600">Status</th>
                      <th className="px-3 py-3 text-left text-gray-600">Attempts</th>
                      <th className="px-3 py-3 text-left text-gray-600">Submitted By</th>
                      <th className="px-3 py-3 text-left text-gray-600">Run ID</th>
                      <th className="px-3 py-3 text-left text-gray-600">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredQueuedItems.map((item) => {
                      const isSelectable = !NON_IMMEDIATE_STATUSES.has((item.queue_status || '').toLowerCase());
                      const isDeleting = deletingQueueItemKey === item.queue_item_key;
                      return (
                        <tr key={item.queue_item_key} className="border-b border-gray-100 align-top">
                          <td className="px-3 py-4">
                            <Checkbox
                              checked={selectedQueueItems.includes(item.queue_item_key)}
                              onCheckedChange={(checked) =>
                                handleToggleSelectOne(item.queue_item_key, Boolean(checked))
                              }
                              disabled={!isSelectable}
                              aria-label={`Select ${item.testcase_name}`}
                            />
                          </td>
                          <td className="px-3 py-4">
                            <div className="font-semibold text-gray-900">{item.testcase_name}</div>
                            <div className="text-xs text-gray-500">{item.testcase_id || 'No testcase id'}</div>
                            {item.last_error && (
                              <div className="mt-2 text-xs text-red-600 max-w-xs">{item.last_error}</div>
                            )}
                          </td>
                          <td className="px-3 py-4">
                            <div className="text-gray-900">{item.suite_name || 'General'}</div>
                            <div className="text-xs text-gray-500">
                              {[item.project_name, item.module_name].filter(Boolean).join(' / ') || 'No scope metadata'}
                            </div>
                          </td>
                          <td className="px-3 py-4">
                            <Badge className="bg-indigo-500/15 text-indigo-700">
                              <PlayCircle className="w-3 h-3 mr-1" />
                              {item.executor_type?.toUpperCase() || 'N/A'}
                            </Badge>
                          </td>
                          <td className="px-3 py-4">
                            <div className="text-gray-900">{item.agent_pool || 'Unassigned pool'}</div>
                            <div className="text-xs text-gray-500">{item.assigned_agent || 'Pending assignment'}</div>
                          </td>
                          <td className="px-3 py-4 text-gray-900">{item.environment_profile || 'default'}</td>
                          <td className="px-3 py-4 text-gray-900">
                            {item.scheduled_for ? formatExecutionDate(item.scheduled_for) : 'Immediate'}
                          </td>
                          <td className="px-3 py-4 text-gray-900">
                            {item.queued_at ? formatExecutionDate(item.queued_at) : 'Pending'}
                          </td>
                          <td className="px-3 py-4">
                            <Badge className={statusClass(item.queue_status)}>{item.queue_status}</Badge>
                            <div className="mt-2 text-xs text-gray-500">{item.priority || 'normal'} priority</div>
                            {!isSelectable && (
                              <div className="mt-2 text-xs text-gray-400">Immediate execution unavailable</div>
                            )}
                          </td>
                          <td className="px-3 py-4 text-gray-900">
                            {item.attempt_number} / {item.max_attempts}
                          </td>
                          <td className="px-3 py-4 text-gray-900">{item.submitted_by || 'Unknown'}</td>
                          <td className="px-3 py-4">
                            <div className="font-mono text-xs text-gray-700 break-all">{item.run_id}</div>
                            {item.external_execution_id && (
                              <div className="mt-2 text-xs text-gray-500 break-all">{item.external_execution_id}</div>
                            )}
                          </td>
                          <td className="px-3 py-4">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => handleDeleteQueuedItem(item)}
                              disabled={!isSelectable || isDeleting}
                              className="text-red-600 hover:bg-red-50 hover:text-red-700"
                            >
                              <Trash2 className={`w-4 h-4 ${isDeleting ? 'animate-pulse' : ''}`} />
                              {isDeleting ? 'Deleting...' : 'Delete'}
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-col gap-4 border-t border-gray-200 pt-4 lg:flex-row lg:items-end lg:justify-between">
                <div className="text-sm text-gray-600">
                  {selectedQueueItems.length} testcase(s) selected for immediate execution
                </div>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                  <div className="min-w-[220px]">
                    <p className="mb-2 text-sm font-medium text-gray-700">Execution Mode</p>
                    <Select
                      value={immediateExecutionMode}
                      onValueChange={(value: 'sequential' | 'parallel') => setImmediateExecutionMode(value)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select execution mode" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="sequential">Sequential</SelectItem>
                        <SelectItem value="parallel">Parallel</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <Button
                    onClick={handleExecuteImmediately}
                    disabled={selectedQueueItems.length === 0 || isExecutingImmediately}
                    className="bg-orange-500 hover:bg-orange-600 text-white"
                  >
                    <PlayCircle className={`w-4 h-4 mr-2 ${isExecutingImmediately ? 'animate-pulse' : ''}`} />
                    Execute Immediately
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

export default QueuedLabDashboard;
