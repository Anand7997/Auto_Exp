// File: src/components/TestResultsDashboard.tsx
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Progress } from '@/components/ui/progress';
import { ArrowLeft, CheckCircle, XCircle, Clock, AlertTriangle, Download, RefreshCw, BarChart3 } from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { useAuthorization } from '@/hooks/useAuthorization';
import { buildApiUrl } from '@/config/api';
import { formatExecutionDate } from '@/lib/utils';
import { openAuthenticatedAllureReport } from '@/lib/allure';
import { executionLabService, type ExecutionLabRun } from '@/services/executionLabService';

interface StepResult {
    tc_id: string;
    step_no: number;
    test_step_description: string;
    element_name: string;
    action_type: string;
    xpath: string;
    values: string;
    status: 'PASS' | 'FAIL';
    error?: string;
    before_screenshot?: string;
    after_screenshot?: string;
    screenshot_status?: 'success' | 'error' | 'timeout';
}

interface TestResult {
    id: number;
    testcase_id: string;
    testrun_id: string;
    result_id: string;
    testcase_name: string;
    tc_id: string;
    test_mode: string;
    status: 'PASS' | 'FAIL';
    total_steps: number;
    passed_steps: number;
    failed_steps: number;
    execution_time: string;
    test_data: string;
    step_results: StepResult[]; // Changed from string to StepResult[]
    step_details?: StepResult[]; // Alias for compatibility
    error_message: string;
    execution_date: string;
    start_time?: string;
    end_time?: string;
    browser_info?: string;
    page?: string;
    execution_mode?: string;
    agentid?: string;
    username?: string;
    role?: string;
    executor_type?: string;
    execution_lab_run_id?: string;
    execution_lab_status?: string;
    agent_pool?: string;
    environment_profile?: string;
    priority?: string;
    scheduled_at?: string;
    attempt_number?: number;
    max_attempts?: number;
    retry_of?: string;
    retry_backoff_seconds?: number;
    artifact_retention_days?: number;
    artifact_expires_at?: string;
    auto_cleanup_artifacts?: boolean | null;
    allure_report_url?: string;
    external_execution_id?: string;
}

interface TestResultsDashboardProps {
    selectedTestCase: any;
    onBack: () => void;
}

const TestResultsDashboard: React.FC<TestResultsDashboardProps> = ({
    selectedTestCase,
    onBack
}) => {
    const [testResults, setTestResults] = useState<TestResult[]>([]);
    const [executionLabRun, setExecutionLabRun] = useState<ExecutionLabRun | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [allureStatus, setAllureStatus] = useState<{available: boolean, report_ready: boolean, report_url?: string}>({available: false, report_ready: false});
    const [showOnlyFailures, setShowOnlyFailures] = useState(false);
    const isMountedRef = useRef(true);

    // Check authorization for reporting function
    const { authorized, loading: authLoading, error: authError } = useAuthorization('reporting');

    const { toast } = useToast();

    // Cleanup on unmount
    useEffect(() => {
        return () => {
            isMountedRef.current = false;
        };
    }, []);

    const checkAllureStatus = useCallback(async () => {
        if (!isMountedRef.current) return;
        
        try {
            const response = await fetch(buildApiUrl('/api/allure/status'));
            if (response.ok && isMountedRef.current) {
                const status = await response.json();
                setAllureStatus(status);
            }
        } catch (error) {
            console.error('Failed to check Allure status:', error);
        }
    }, []);

    const loadExecutionLabContext = useCallback(async (resultsArray: Array<Partial<TestResult>>) => {
        const candidates = new Set<string>();
        const addCandidate = (value: unknown) => {
            const token = typeof value === 'string' || typeof value === 'number'
                ? String(value).trim()
                : '';
            if (token) {
                candidates.add(token);
            }
        };

        addCandidate(selectedTestCase?.execution_id);
        resultsArray.forEach((result) => {
            addCandidate(result.result_id);
            addCandidate(result.testrun_id);
        });

        for (const candidate of candidates) {
            try {
                const run = await executionLabService.findRunByReference(candidate);
                if (run) {
                    if (isMountedRef.current) {
                        setExecutionLabRun(run);
                    }
                    return;
                }
            } catch (error) {
                console.error('Failed to load execution lab context:', error, 'candidate:', candidate);
                break;
            }
        }

        if (isMountedRef.current) {
            setExecutionLabRun(null);
        }
    }, [selectedTestCase?.execution_id]);

    const loadTestResults = useCallback(async () => {
        if (!isMountedRef.current) return;
        try {
            setIsLoading(true);
            
            // If we have an execution_id, use the detailed endpoint, otherwise use the general one
            const endpoint = selectedTestCase.execution_id 
                ? `/api/execution-details/${selectedTestCase.execution_id}`
                : `/api/results/${selectedTestCase.name}`;

            const response = await fetch(buildApiUrl(endpoint));

            if (response.ok && isMountedRef.current) {
                const data = await response.json();

                let resultsArray = [];

                if (selectedTestCase.execution_id) {
                    // Single execution details
                    resultsArray = [data];
                } else {
                    // Multiple results
                    resultsArray = Array.isArray(data) ? data : [data];
                }

                // Parse step_details if it's still a string from the backend
                const parsedData = resultsArray.map((result: any) => {
                    let stepResultsParsed = result.step_details || result.step_results || [];
                    if (typeof stepResultsParsed === 'string') {
                        try {
                            stepResultsParsed = JSON.parse(stepResultsParsed);
                        } catch (parseError) {
                            console.error('Failed to parse step_details JSON:', parseError, 'Raw data:', stepResultsParsed);
                            stepResultsParsed = [];
                        }
                    }
                    return {
                        ...result,
                        step_results: stepResultsParsed
                    };
                });

                if (isMountedRef.current) {
                    setTestResults(parsedData);
                }
                await loadExecutionLabContext(parsedData);
            } else if (isMountedRef.current) {
                console.error('Failed to load test results');
                setTestResults([]);
                setExecutionLabRun(null);
                toast({
                    title: "No Results Found",
                    description: "No test execution results found for this test case",
                    variant: "destructive"
                });
            }
        } catch (error) {
            if (isMountedRef.current) {
                console.error('Error loading test results:', error);
                setTestResults([]);
                setExecutionLabRun(null);
                toast({
                    title: "Error",
                    description: "Failed to load test results",
                    variant: "destructive"
                });
            }
        } finally {
            if (isMountedRef.current) {
                setIsLoading(false);
            }
        }
    }, [loadExecutionLabContext, selectedTestCase?.name, selectedTestCase?.execution_id, toast]);

    // Load test results when component mounts or selectedTestCase changes
    useEffect(() => {
        if (selectedTestCase?.name || selectedTestCase?.execution_id) {
            loadTestResults();
            checkAllureStatus();
        }
    }, [selectedTestCase?.name, selectedTestCase?.execution_id, loadTestResults, checkAllureStatus]);

    const calculateSummary = () => {
        const totalTests = testResults.length;
        const passedTests = testResults.filter(r => r.status === 'PASS').length;
        const failedTests = totalTests - passedTests;
        const passRate = totalTests > 0 ? (passedTests / totalTests) * 100 : 0;

        return { totalTests, passedTests, failedTests, passRate };
    };

    const summary = calculateSummary();
    const primaryResult = testResults[0];
    const persistedManagedRun: ExecutionLabRun | null =
        !executionLabRun && primaryResult?.execution_lab_run_id
            ? {
                run_id: primaryResult.execution_lab_run_id,
                status: primaryResult.execution_lab_status || primaryResult.status?.toLowerCase() || 'completed',
                submitted_by: primaryResult.username || '',
                agent_pool: primaryResult.agent_pool || '',
                environment_profile: primaryResult.environment_profile || '',
                priority: primaryResult.priority || 'normal',
                submitted_at: primaryResult.execution_date || '',
                scheduled_at: primaryResult.scheduled_at || null,
                started_at: primaryResult.start_time || null,
                completed_at: primaryResult.end_time || primaryResult.execution_date || null,
                attempts: primaryResult.attempt_number || 0,
                max_attempts: primaryResult.max_attempts || 1,
                artifact_retention_days: primaryResult.artifact_retention_days || 0,
                artifact_expires_at: primaryResult.artifact_expires_at || null,
                auto_cleanup_artifacts: primaryResult.auto_cleanup_artifacts ?? true,
                external_execution_id: primaryResult.external_execution_id || null,
                retry_of: primaryResult.retry_of || null,
                error: primaryResult.error_message || null,
            }
            : null;
    const effectiveManagedRun = executionLabRun || persistedManagedRun;

    const managedRunStatusClass = (status?: string) => {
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

    const managedExecutionDetails = effectiveManagedRun ? [
        { label: 'Run ID', value: effectiveManagedRun.run_id },
        { label: 'Environment Profile', value: effectiveManagedRun.environment_profile },
        { label: 'Agent Pool', value: effectiveManagedRun.agent_pool },
        { label: 'Executor Type', value: primaryResult?.executor_type?.toUpperCase() || 'N/A' },
        { label: 'Priority', value: effectiveManagedRun.priority || 'normal' },
        { label: 'Attempt / Max Attempts', value: `${effectiveManagedRun.attempts} / ${effectiveManagedRun.max_attempts}` },
        { label: 'External Execution ID', value: effectiveManagedRun.external_execution_id || 'Pending assignment' },
        { label: 'Submitted By', value: effectiveManagedRun.submitted_by || 'N/A' },
        { label: 'Scheduled At', value: formatExecutionDate(effectiveManagedRun.scheduled_at, { fallback: 'Immediate dispatch' }) },
        { label: 'Started At', value: formatExecutionDate(effectiveManagedRun.started_at, { fallback: 'Not started' }) },
        { label: 'Completed At', value: formatExecutionDate(effectiveManagedRun.completed_at, { fallback: 'In progress' }) },
        { label: 'Artifact Retention', value: `${effectiveManagedRun.artifact_retention_days ?? 0} day(s)` },
        { label: 'Artifact Expiry', value: formatExecutionDate(effectiveManagedRun.artifact_expires_at, { fallback: 'Calculated after completion' }) },
        { label: 'Auto Cleanup', value: effectiveManagedRun.auto_cleanup_artifacts ? 'Enabled' : 'Disabled' },
    ] : [];
    const singleResultManagedFallback = testResults.length === 1 ? effectiveManagedRun : null;

    const handleExportResults = () => {
        if (testResults.length === 0) {
            toast({
                title: "No Data",
                description: "There are no test results to export.",
                variant: "destructive",
            });
            return;
        }

        const escapeCell = (value: unknown): string => {
            const str = value === null || value === undefined ? '' : String(value);
            if (str.includes(',') || str.includes('"') || str.includes('\n')) {
                return `"${str.replace(/"/g, '""')}"`;
            }
            return str;
        };

        const headers = [
            'Result ID', 'Test Case Name', 'TC ID', 'Test Mode', 'Status',
            'Total Steps', 'Passed Steps', 'Failed Steps', 'Execution Time',
            'Executor Type', 'Execution Date', 'Error Message',
            'Username', 'Agent Pool', 'Environment Profile',
        ];

        const rows = testResults.map(r => [
            escapeCell(r.result_id),
            escapeCell(r.testcase_name),
            escapeCell(r.tc_id),
            escapeCell(r.test_mode),
            escapeCell(r.status),
            escapeCell(r.total_steps),
            escapeCell(r.passed_steps),
            escapeCell(r.failed_steps),
            escapeCell(r.execution_time),
            escapeCell(r.executor_type),
            escapeCell(r.execution_date),
            escapeCell(r.error_message),
            escapeCell(r.username),
            escapeCell(r.agent_pool),
            escapeCell(r.environment_profile),
        ]);

        const csvContent = [headers.join(','), ...rows.map(row => row.join(','))].join('\n');
        const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        const safeName = (selectedTestCase?.name || 'results').replace(/[^a-zA-Z0-9_-]/g, '_');
        link.download = `${safeName}_results_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);

        toast({
            title: "Export Complete",
            description: `${testResults.length} result(s) exported to CSV.`,
        });
    };

    const handleRerunTests = async () => {
        if (!selectedTestCase?.name) {
            toast({
                title: "Error",
                description: "No test case selected for re-execution",
                variant: "destructive"
            });
            return;
        }

        try {
            toast({
                title: "Test Re-execution",
                description: "Starting test re-execution...",
            });

            const response = await fetch(buildApiUrl(`/api/execute/${selectedTestCase.name}`), {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    suite_type: selectedTestCase.test_mode || 'regression'  // Use test_mode from the test case or default to regression
                })
            });

            if (response.ok) {
                const result = await response.json();
                toast({
                    title: "Test Execution",
                    description: `Test execution completed successfully. Status: ${result.overall_status || 'Unknown'}`,
                });
                
                // Refresh results after execution
                setTimeout(() => {
                    if (isMountedRef.current) {
                        loadTestResults();
                    }
                }, 2000);
            } else {
                const error = await response.json();
                toast({
                    title: "Execution Failed",
                    description: error.error || "Failed to execute test case",
                    variant: "destructive"
                });
            }
        } catch (error) {
            console.error('Error executing test:', error);
            toast({
                title: "Execution Error",
                description: "An error occurred while executing the test",
                variant: "destructive"
            });
        }
    };

    const handleRefreshResults = () => {
        loadTestResults();
        toast({
            title: "Refreshing",
            description: "Loading latest test results...",
        });
    };

    // Show loading while checking authorization
    if (authLoading) {
        return (
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardContent className="p-8 text-center">
                    <div className="flex items-center justify-center space-x-2 text-gray-600">
                        <RefreshCw className="w-5 h-5 animate-spin" />
                        <span>Checking authorization...</span>
                    </div>
                </CardContent>
            </Card>
        );
    }

    // Show error if authorization check failed
    if (authError) {
        return (
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardContent className="p-8 text-center">
                    <div className="text-center">
                        <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-4" />
                        <p className="text-red-600">Error checking authorization: {authError}</p>
                    </div>
                </CardContent>
            </Card>
        );
    }

    // Show access denied if not authorized
    if (!authorized) {
        return (
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardContent className="p-8 text-center">
                    <div className="text-center">
                        <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-4" />
                        <h2 className="text-2xl font-bold text-gray-900 mb-2">Access Denied</h2>
                        <p className="text-gray-600">You are not allowed to access this function.</p>
                    </div>
                </CardContent>
            </Card>
        );
    }

    if (isLoading) {
        return (
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardContent className="p-8 text-center">
                    <div className="flex items-center justify-center space-x-2 text-gray-600">
                        <RefreshCw className="w-5 h-5 animate-spin" />
                        <span>Loading test results...</span>
                    </div>
                </CardContent>
            </Card>
        );
    }

    return (
        <div className="space-y-6">
            {/* Header Section */}
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardHeader>
                    <div className="flex items-center justify-between">
                        <div>
                            <CardTitle className="text-2xl text-gray-900 flex items-center space-x-2">
                                <CheckCircle className="w-6 h-6 text-green-600" />
                                <span>Test Results Dashboard</span>
                            </CardTitle>
                            <p className="text-gray-600 mt-2">View detailed test execution results and analytics</p>
                        </div>
                        <div className="flex space-x-2">
                            {allureStatus.report_ready && (
                                <Button 
                                    onClick={() => openAuthenticatedAllureReport()} 
                                    variant="outline" 
                                    className="border-purple-500/20 text-purple-600 hover:bg-purple-50"
                                >
                                    <BarChart3 className="w-4 h-4 mr-2" />
                                    View Allure Report
                                </Button>
                            )}
                            <Button onClick={handleRefreshResults} variant="outline" className="border-green-500/20 text-green-600">
                                <RefreshCw className="w-4 h-4 mr-2" />
                                Refresh Results
                            </Button>
                            <Button onClick={handleExportResults} variant="outline" className="border-gray-200 text-gray-600">
                                <Download className="w-4 h-4 mr-2" />
                                Export Results
                            </Button>
                            <Button onClick={handleRerunTests} className="bg-blue-500 hover:bg-blue-600">
                                <RefreshCw className="w-4 h-4 mr-2" />
                                Re-run Tests
                            </Button>
                        </div>
                    </div>
                </CardHeader>
            </Card>

            {/* Summary Cards */}
            <div className="grid grid-cols-1 md:grid-cols-5 gap-6">
                <Card className="bg-gradient-to-br from-blue-500/10 to-blue-600/10 backdrop-blur-sm border-blue-500/20">
                    <CardContent className="p-6">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className="text-blue-600 text-sm">Total Tests</p>
                                <p className="text-2xl font-bold text-gray-900">{summary.totalTests}</p>
                            </div>
                            <div className="w-12 h-12 bg-blue-500/20 rounded-full flex items-center justify-center">
                                <Clock className="w-6 h-6 text-blue-600" />
                            </div>
                        </div>
                    </CardContent>
                </Card>

                <Card className="bg-gradient-to-br from-green-500/10 to-green-600/10 backdrop-blur-sm border-green-500/20">
                    <CardContent className="p-6">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className="text-green-600 text-sm">Passed</p>
                                <p className="text-2xl font-bold text-gray-900">{summary.passedTests}</p>
                            </div>
                            <div className="w-12 h-12 bg-green-500/20 rounded-full flex items-center justify-center">
                                <CheckCircle className="w-6 h-6 text-green-600" />
                            </div>
                        </div>
                    </CardContent>
                </Card>

                <Card className="bg-gradient-to-br from-red-500/10 to-red-600/10 backdrop-blur-sm border-red-500/20">
                    <CardContent className="p-6">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className="text-red-600 text-sm">Failed</p>
                                <p className="text-2xl font-bold text-gray-900">{summary.failedTests}</p>
                            </div>
                            <div className="w-12 h-12 bg-red-500/20 rounded-full flex items-center justify-center">
                                <XCircle className="w-6 h-6 text-red-600" />
                            </div>
                        </div>
                    </CardContent>
                </Card>

                <Card className="bg-gradient-to-br from-indigo-500/10 to-indigo-600/10 backdrop-blur-sm border-indigo-500/20">
                    <CardContent className="p-6">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className="text-indigo-600 text-sm">Pass Rate</p>
                                <p className="text-2xl font-bold text-gray-900">{summary.passRate.toFixed(1)}%</p>
                            </div>
                            <div className="w-12 h-12 bg-indigo-500/20 rounded-full flex items-center justify-center">
                                <AlertTriangle className="w-6 h-6 text-indigo-600" />
                            </div>
                        </div>
                    </CardContent>
                </Card>

                <Card className={`bg-gradient-to-br backdrop-blur-sm ${allureStatus.report_ready ? 'from-purple-500/10 to-purple-600/10 border-purple-500/20' : 'from-gray-500/10 to-gray-600/10 border-gray-500/20'}`}>
                    <CardContent className="p-6">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className={`text-sm ${allureStatus.report_ready ? 'text-purple-600' : 'text-gray-600'}`}>Allure Report</p>
                                <p className="text-2xl font-bold text-gray-900">{allureStatus.report_ready ? 'Ready' : 'N/A'}</p>
                            </div>
                            <div className={`w-12 h-12 rounded-full flex items-center justify-center ${allureStatus.report_ready ? 'bg-purple-500/20' : 'bg-gray-500/20'}`}>
                                <BarChart3 className={`w-6 h-6 ${allureStatus.report_ready ? 'text-purple-600' : 'text-gray-600'}`} />
                            </div>
                        </div>
                    </CardContent>
                </Card>
            </div>

            {/* Pass Rate Progress */}
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardHeader>
                    <CardTitle className="text-gray-900">Overall Test Pass Rate</CardTitle>
                </CardHeader>
                <CardContent>
                    <div className="space-y-2">
                        <div className="flex justify-between text-sm">
                            <span className="text-gray-600">Success Rate</span>
                            <span className="text-gray-900">{summary.passRate.toFixed(1)}%</span>
                        </div>
                        <Progress value={summary.passRate} className="h-2" />
                    </div>
                </CardContent>
            </Card>

            {effectiveManagedRun && (
                <Card className="bg-slate-50 border-slate-200">
                    <CardHeader>
                        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                            <div>
                                <CardTitle className="text-gray-900">Managed Execution Context</CardTitle>
                                <p className="text-sm text-gray-600 mt-2">
                                    This result came from the execution lab, so it includes queueing, scheduling, retry, and artifact retention details.
                                </p>
                            </div>
                            <div className="flex flex-wrap gap-2">
                                <Badge className={managedRunStatusClass(effectiveManagedRun.status)}>
                                    Final Status: {effectiveManagedRun.status}
                                </Badge>
                                <Badge className="bg-slate-200 text-slate-700">
                                    {effectiveManagedRun.environment_profile}
                                </Badge>
                                <Badge className="bg-slate-200 text-slate-700">
                                    {effectiveManagedRun.agent_pool}
                                </Badge>
                            </div>
                        </div>
                    </CardHeader>
                    <CardContent className="space-y-4">
                        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
                            {managedExecutionDetails.map((detail) => (
                                <div key={detail.label} className="rounded-lg border border-slate-200 bg-white p-4">
                                    <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{detail.label}</p>
                                    <p className="mt-2 break-words text-sm font-semibold text-slate-900">{detail.value}</p>
                                </div>
                            ))}
                        </div>

                        {(effectiveManagedRun.error || effectiveManagedRun.retry_of) && (
                            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                                {effectiveManagedRun.error && (
                                    <div className="rounded-lg border border-red-200 bg-red-50 p-4">
                                        <p className="text-xs font-medium uppercase tracking-wide text-red-600">Execution Lab Error</p>
                                        <p className="mt-2 text-sm text-red-700">{effectiveManagedRun.error}</p>
                                    </div>
                                )}
                                {effectiveManagedRun.retry_of && (
                                    <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                                        <p className="text-xs font-medium uppercase tracking-wide text-amber-700">Retry Of</p>
                                        <p className="mt-2 text-sm font-semibold text-amber-800">{effectiveManagedRun.retry_of}</p>
                                    </div>
                                )}
                            </div>
                        )}
                    </CardContent>
                </Card>
            )}

            {/* Detailed Step Results Table */}
            <Card className="glass-card border-border/30">
                <CardHeader>
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                        <div>
                            <CardTitle className="text-foreground">Detailed Step Results</CardTitle>
                            <p className="text-muted-foreground text-sm mt-0.5">Step-by-step execution from latest test run</p>
                        </div>
                        {testResults.length > 0 && testResults[0].step_results?.length > 0 && (
                            <div className="flex flex-col gap-2">
                                {/* Step timeline */}
                                <div className="flex items-center gap-0.5" title="Step pass/fail timeline">
                                    {testResults[0].step_results.map((step, i) => (
                                        <div
                                            key={i}
                                            title={`Step ${step.step_no}: ${step.status}`}
                                            className={`h-2 w-2 rounded-full ${step.status === 'PASS' ? 'bg-[hsl(var(--chart-success))]' : 'bg-[hsl(var(--chart-danger))]'}`}
                                        />
                                    ))}
                                </div>
                                {/* Show failures toggle */}
                                <button
                                    onClick={() => setShowOnlyFailures(v => !v)}
                                    className={`text-xs rounded-full px-2.5 py-1 font-medium border transition-all ${
                                        showOnlyFailures
                                            ? 'bg-[hsl(var(--chart-danger))]/10 border-[hsl(var(--chart-danger))]/30 text-[hsl(var(--chart-danger))]'
                                            : 'border-border bg-secondary/30 text-muted-foreground hover:bg-secondary/60'
                                    }`}
                                >
                                    {showOnlyFailures ? 'Showing failures only' : 'Show only failures'}
                                </button>
                            </div>
                        )}
                    </div>
                </CardHeader>
                <CardContent>
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="border-b border-border/40 bg-muted/30">
                                    <th className="text-left py-3 px-2 text-muted-foreground">TC_ID</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Step_No</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Test_Step_Description</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Element_Name</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Action_Type</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">XPath</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Values</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Screenshots</th>
                                    <th className="text-left py-3 px-2 text-muted-foreground">Pass/Fail</th>
                                </tr>
                            </thead>
                            <tbody>
                                {testResults.length > 0 && testResults[0].step_results && testResults[0].step_results.length > 0 ? (
                                    testResults[0].step_results
                                        .filter(step => !showOnlyFailures || step.status === 'FAIL')
                                        .map((step, index) => (
                                        <tr key={index} className={`border-b border-border/20 hover:bg-muted/20 ${
                                            step.status === 'FAIL' ? 'bg-[hsl(var(--chart-danger))]/5' : ''
                                        }`}>
                                            <td className="py-3 px-2 text-gray-900">{step.tc_id}</td>
                                            <td className="py-3 px-2 text-gray-900">{step.step_no}</td>
                                            <td className="py-3 px-2 text-gray-900 max-w-xs">
                                                <div className="truncate" title={step.test_step_description}>
                                                    {step.test_step_description}
                                                </div>
                                            </td>
                                            <td className={`py-3 px-2 max-w-xs ${
                                                step.status === 'FAIL' ? 'text-red-600 font-semibold' : 'text-gray-900'
                                            }`}>
                                                <div className={`truncate ${
                                                    step.status === 'FAIL' ? 'bg-red-100 px-2 py-1 rounded border border-red-300' : ''
                                                }`} title={step.element_name}>
                                                    {step.element_name}
                                                </div>
                                            </td>
                                            <td className="py-3 px-2 text-gray-900">{step.action_type}</td>
                                            <td className={`py-3 px-2 max-w-xs ${
                                                step.status === 'FAIL' ? 'text-red-600' : 'text-gray-600'
                                            }`}>
                                                <div className={`truncate font-mono text-xs ${
                                                    step.status === 'FAIL' ? 'bg-red-100 px-2 py-1 rounded border border-red-300' : ''
                                                }`} title={step.xpath}>
                                                    {step.xpath}
                                                </div>
                                            </td>
                                            <td className="py-3 px-2 text-gray-900 max-w-xs">
                                                <div className="truncate" title={step.values}>
                                                    {step.values === 'N/A' ? '-' : step.values}
                                                </div>
                                            </td>
                                            <td className="py-3 px-2">
                                                <div className="flex items-center space-x-2">
                                                    {step.status === 'FAIL' && step.after_screenshot ? (
                                                        <div className="flex flex-col space-y-1">
                                                            <button 
                                                                onClick={() => {
                                                                    // If value already looks like a full path, open directly
                                                                    const isFullPath = step.after_screenshot?.includes('/') || step.after_screenshot?.includes('\\');
                                                                    const url = isFullPath
                                                                        ? step.after_screenshot
                                                                        : buildApiUrl(`/allure-results/${step.after_screenshot}`);
                                                                    window.open(url, '_blank');
                                                                }}
                                                                className="text-xs px-2 py-1 bg-red-500/20 text-red-600 rounded hover:bg-red-500/30 transition-colors"
                                                                title="View Failure Screenshot"
                                                            >
                                                                Failure Screenshot
                                                            </button>
                                                        </div>
                                                    ) : (
                                                        <span className="text-gray-400 text-xs">No failure screenshot</span>
                                                    )}
                                                </div>
                                            </td>
                                            <td className="py-3 px-2">
                                                <div className="flex items-center space-x-2">
                                                    <Badge className={
                                                        step.status === 'PASS'
                                                            ? 'bg-green-500/20 text-green-600'
                                                            : 'bg-red-500/20 text-red-600'
                                                    }>
                                                        {step.status}
                                                    </Badge>
                                                    {step.error && (
                                                        <span className="text-red-600 text-xs italic truncate max-w-xs" title={step.error}>
                                                            {step.error}
                                                        </span>
                                                    )}
                                                </div>
                                            </td>
                                        </tr>
                                    ))
                                ) : (
                                    <tr>
                                        <td colSpan={9} className="py-8 px-4 text-center text-gray-600">
                                            No step results available. Run a test to see detailed step-by-step results.
                                        </td>
                                    </tr>
                                )}
                            </tbody>
                        </table>
                    </div>
                </CardContent>
            </Card>

            {/* Execution Summary Table */}
            <Card className="bg-white backdrop-blur-sm border-gray-200">
                <CardHeader>
                    <CardTitle className="text-gray-900">Execution History</CardTitle>
                    <p className="text-gray-600 text-sm">All test execution results stored in the `selenium_results` history table.</p>
                </CardHeader>
                <CardContent>
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="border-b border-gray-200">
                                    <th className="text-left py-3 px-2 text-gray-600">Test Case ID</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Test Run ID</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Result ID</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Execution Mode</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Managed Lab</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Schedule / Retry</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Artifacts / Report</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Status</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Steps</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Duration</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Execution Date</th>
                                    <th className="text-left py-3 px-2 text-gray-600">User</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Role</th>
                                    <th className="text-left py-3 px-2 text-gray-600">Error</th>
                                </tr>
                            </thead>
                            <tbody>
                                {testResults.map((result) => (
                                    <tr key={result.id} className="border-b border-gray-100 hover:bg-gray-50">
                                        <td className="py-3 px-2">
                                            <div className="bg-blue-50 p-2 rounded border border-blue-200">
                                                <span className="text-xs font-medium text-blue-700">TC ID:</span>
                                                <div className="font-mono text-sm text-blue-900">{result.testcase_id || 'N/A'}</div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="bg-green-50 p-2 rounded border border-green-200">
                                                <span className="text-xs font-medium text-green-700">TR ID:</span>
                                                <div className="font-mono text-sm text-green-900">{result.testrun_id || 'N/A'}</div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="bg-purple-50 p-2 rounded border border-purple-200">
                                                <span className="text-xs font-medium text-purple-700">Result:</span>
                                                <div className="font-mono text-sm text-purple-900">{result.result_id || 'N/A'}</div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <Badge className={
                                                result.execution_mode === 'agent'
                                                    ? 'bg-blue-500/20 text-blue-600'
                                                    : 'bg-gray-500/20 text-gray-600'
                                            }>
                                                {result.execution_mode === 'agent' ? 'Local Agent' : 'Server'}
                                            </Badge>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="rounded border border-slate-200 bg-slate-50 p-2 min-w-[220px]">
                                                <div className="text-xs text-slate-500">Run</div>
                                                <div className="font-mono text-xs text-slate-900 break-all">
                                                    {result.execution_lab_run_id || singleResultManagedFallback?.run_id || 'Direct execution'}
                                                </div>
                                                <div className="mt-2 text-xs text-slate-500">Pool / Env</div>
                                                <div className="text-sm text-slate-900">
                                                    {(result.agent_pool || singleResultManagedFallback?.agent_pool || 'N/A')} / {(result.environment_profile || singleResultManagedFallback?.environment_profile || 'default')}
                                                </div>
                                                <div className="mt-2 flex flex-wrap gap-2">
                                                    <Badge className="bg-slate-200 text-slate-700">
                                                        {(result.priority || singleResultManagedFallback?.priority || 'normal')} priority
                                                    </Badge>
                                                    {(result.execution_lab_status || singleResultManagedFallback?.status) && (
                                                        <Badge className={managedRunStatusClass(result.execution_lab_status || singleResultManagedFallback?.status)}>
                                                            {result.execution_lab_status || singleResultManagedFallback?.status}
                                                        </Badge>
                                                    )}
                                                </div>
                                                <div className="mt-2 text-xs text-slate-500">External Execution</div>
                                                <div className="font-mono text-xs text-slate-700 break-all">
                                                    {result.external_execution_id || singleResultManagedFallback?.external_execution_id || result.agentid || 'N/A'}
                                                </div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="rounded border border-amber-200 bg-amber-50 p-2 min-w-[220px]">
                                                <div className="text-xs text-amber-700">Scheduled</div>
                                                <div className="text-sm text-amber-900">
                                                    {formatExecutionDate(result.scheduled_at || singleResultManagedFallback?.scheduled_at, { fallback: 'Immediate dispatch' })}
                                                </div>
                                                <div className="mt-2 text-xs text-amber-700">Attempt / Max</div>
                                                <div className="text-sm font-semibold text-amber-900">
                                                    {(result.attempt_number || singleResultManagedFallback?.attempts || 0)} / {(result.max_attempts || singleResultManagedFallback?.max_attempts || 1)}
                                                </div>
                                                <div className="mt-2 text-xs text-amber-700">Retry</div>
                                                <div className="text-xs text-amber-900 break-all">
                                                    {result.retry_of || singleResultManagedFallback?.retry_of || (
                                                        (result.retry_backoff_seconds || 0) > 0 ? `Backoff ${result.retry_backoff_seconds}s` : 'No retry chain'
                                                    )}
                                                </div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="rounded border border-purple-200 bg-purple-50 p-2 min-w-[220px]">
                                                <div className="text-xs text-purple-700">Retention</div>
                                                <div className="text-sm text-purple-900">
                                                    {(result.artifact_retention_days ?? singleResultManagedFallback?.artifact_retention_days ?? 0)} day(s)
                                                </div>
                                                <div className="mt-2 text-xs text-purple-700">Expiry</div>
                                                <div className="text-xs text-purple-900">
                                                    {formatExecutionDate(result.artifact_expires_at || singleResultManagedFallback?.artifact_expires_at, { fallback: 'Pending completion' })}
                                                </div>
                                                <div className="mt-2 text-xs text-purple-700">Cleanup</div>
                                                <div className="text-xs text-purple-900">
                                                    {(result.auto_cleanup_artifacts ?? singleResultManagedFallback?.auto_cleanup_artifacts) ? 'Enabled' : 'Disabled'}
                                                </div>
                                                {(result.allure_report_url || allureStatus.report_url) && (
                                                    <Button
                                                        variant="outline"
                                                        size="sm"
                                                        className="mt-3 border-purple-200 text-purple-700 hover:bg-purple-100"
                                                        onClick={() => openAuthenticatedAllureReport()}
                                                    >
                                                        <BarChart3 className="w-4 h-4 mr-2" />
                                                        Allure Report
                                                    </Button>
                                                )}
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <Badge className={
                                                result.status === 'PASS'
                                                    ? 'bg-green-500/20 text-green-600'
                                                    : 'bg-red-500/20 text-red-600'
                                            }>
                                                {result.status}
                                            </Badge>
                                        </td>
                                        <td className="py-3 px-2 text-gray-900">
                                            <div className="flex items-center space-x-1">
                                                <span className="text-green-600">{result.passed_steps}</span>
                                                <span className="text-gray-600">/</span>
                                                <span className="text-gray-900">{result.total_steps}</span>
                                                {result.failed_steps > 0 && (
                                                    <>
                                                        <span className="text-gray-600">|</span>
                                                        <span className="text-red-600">{result.failed_steps} failed</span>
                                                    </>
                                                )}
                                            </div>
                                        </td>
                                        <td className="py-3 px-2 text-gray-900">{result.execution_time}</td>
                                        <td className="py-3 px-2 text-gray-900">
                                            {(() => {
                                                const dateStr = result.execution_date;
                                                try {
                                                  
                                                  if (!dateStr) return 'N/A';
                                                  
                                                  // Handle different date formats more reliably
                                                  let date;
                                                  
                                                  if (typeof dateStr === 'string') {
                                                    // Fix for server execution: backend strips 'Z' from UTC timestamps
                                                    // If it looks like an ISO string without timezone, treat as UTC from server
                                                    if (dateStr.includes('T') && !dateStr.includes('Z') && !dateStr.includes('+') && !dateStr.includes('-')) {
                                                      // This is likely a server execution timestamp that had 'Z' stripped
                                                      // Add 'Z' back to indicate UTC for server execution
                                                      if (result.execution_mode !== 'agent') {
                                                        date = new Date(dateStr + 'Z');
                                                      } else {
                                                        // Local agent execution - treat as local time
                                                        date = new Date(dateStr);
                                                      }
                                                    } else if (dateStr.includes('T') || dateStr.includes('Z')) {
                                                      // Already has timezone info
                                                      date = new Date(dateStr);
                                                    } else if (dateStr.match(/^\d{4}-\d{2}-\d{2}/)) {
                                                      // YYYY-MM-DD format - assume local time
                                                      date = new Date(dateStr);
                                                    } else if (dateStr.includes('/')) {
                                                      // DD/MM/YYYY format - parse manually
                                                      const [day, month, year] = dateStr.split('/').map(Number);
                                                      date = new Date(year, month - 1, day);
                                                    } else {
                                                      // Fallback to Date constructor
                                                      date = new Date(dateStr);
                                                    }
                                                    
                                                    // Check if the date is valid
                                                    if (isNaN(date.getTime())) {
                                                      throw new Error('Invalid date format');
                                                    }
                                                  } else {
                                                    date = new Date(dateStr);
                                                  }
                                                  
                                                  // Format to local time in en-IN format with execution mode indicator
                                                  const formattedDate = date.toLocaleString('en-IN', {
                                                    year: 'numeric',
                                                    month: '2-digit',
                                                    day: '2-digit',
                                                    hour: '2-digit',
                                                    minute: '2-digit',
                                                    second: '2-digit',
                                                    hour12: false
                                                  });
                                                  
                                                  // Add execution mode indicator for debugging
                                                  const modeIndicator = result.execution_mode === 'agent' ? ' (L)' : ' (S)';
                                                  return formattedDate + modeIndicator;
                                                } catch (error) {
                                                  console.error('Date formatting error:', error, 'Date string:', dateStr, 'Execution mode:', result.execution_mode);
                                                  return formatExecutionDate(result.execution_date);
                                                }
                                            })()}
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="bg-orange-50 p-2 rounded border border-orange-200 max-w-xs">
                                                <span className="text-xs font-medium text-orange-700">User:</span>
                                                <div className="font-mono text-sm text-orange-900 truncate" title={result.username || 'N/A'}>
                                                    {result.username || 'N/A'}
                                                </div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2">
                                            <div className="bg-teal-50 p-2 rounded border border-teal-200 max-w-xs">
                                                <span className="text-xs font-medium text-teal-700">Role:</span>
                                                <div className="font-mono text-sm text-teal-900 truncate" title={result.role || 'N/A'}>
                                                    {result.role || 'N/A'}
                                                </div>
                                            </div>
                                        </td>
                                        <td className="py-3 px-2 text-red-600 max-w-xs truncate">
                                            {result.error_message || '-'}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </CardContent>
            </Card>

            {/* Navigation */}
            <div className="flex justify-between items-center">
                <Button variant="outline" onClick={onBack} className="border-gray-200 text-gray-600">
                    <ArrowLeft className="w-4 h-4 mr-2" />
                    Back to Summary
                </Button>

                <div className="text-sm text-gray-600">
                    Results automatically saved to `selenium_results`
                </div>
            </div>
        </div>
    );
};

export default TestResultsDashboard;
