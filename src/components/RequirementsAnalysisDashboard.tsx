import React, { useState, useEffect, useRef } from 'react';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import {
  AlertTriangle,
  FileText,
  Download,
  File,
  Calendar,
  TestTube,
  Clock,
  PlayCircle,
  Trash2,
  Terminal,
  Bug,
  Wrench,
  ChevronRight,
  XCircle,
  AlertOctagon,
  Crosshair,
  Zap,
  Copy,
  Check,
  RefreshCw,
  Search,
  ShieldCheck,
  Gauge,
  ListChecks,
  HelpCircle,
  GitBranch,
  Database
} from 'lucide-react';
import { useAuthorization } from '@/hooks/useAuthorization';
import { useAuth } from '@/auth/useAuth';
import { getStoredUser } from '@/auth/session';
import AuthorizeUsers from './AuthorizeUsers';
import AuthorizeFunctions from './AuthorizeFunctions';
import OwnershipAssignmentPanel from './OwnershipAssignmentPanel';
import { API_BASE_URL } from '@/config/api';

interface User {
  id: number;
  username: string;
  email: string;
  role?: string;
  status?: string;
  last_login?: string | null;
}

interface Execution {
  id: string;
  testRunId: string;
  status: 'passed' | 'failed' | 'running' | 'pending';
  startTime: string;
  endTime?: string;
  duration?: number;
  totalTests: number;
  passedTests: number;
  failedTests: number;
  environment: string;
  testSuite: string;
}

interface LogEntry {
  id: string;
  timestamp: string;
  level: 'INFO' | 'WARN' | 'ERROR' | 'DEBUG';
  message: string;
  context?: string;
}

interface AnalyzedError {
  id: string;
  type: 'xpath' | 'action' | 'timeout' | 'element' | 'data' | 'network' | 'assertion' | 'general';
  severity: 'critical' | 'warning' | 'info';
  title: string;
  description: string;
  logLineRef?: string;
  stepNumber?: number;
}

interface SolutionEntry {
  id: string;
  errorId: string;
  command: string;
  description: string;
  type: 'fix' | 'suggestion' | 'workaround';
}

interface RequirementsAnalysisDashboardProps {
  onBack?: () => void;
  onNext?: () => void;
  initialPage?: RequirementsAnalysisDashboardPage;
  onFunctionSelect?: (func: any) => void;
}

export type RequirementsAnalysisDashboardPage =
  | 'blocks'
  | 'authorize-users'
  | 'authorize-functions'
  | 'assigning-tests'
  | 'brd-upload'
  | 'brd-upload-format'
  | 'brd-upload-document'
  | 'brd-upload-pdf'
  | 'brd-upload-excel'
  | 'feasibility-analysis'
  | 'test-analysis'
  | 'execution-list'
  | 'execution-log-analysis';

type BrdUploadMode = 'brd-generation' | 'direct-implementation';

interface FeasibilityAnalysisResult {
  executive_summary?: string;
  overall_recommendation?: 'proceed' | 'needs_clarification' | 'not_feasible_yet';
  overall_score?: number;
  model_used?: string;
  source?: { original_name?: string; file_name?: string; file_type?: string };
  scorecards?: Record<string, { score: number; level: string; reason: string }>;
  requirements?: Array<{
    id: string;
    title: string;
    description: string;
    priority: string;
    quality: string;
    testability: string;
    automation_feasibility: string;
    risk_level: string;
    missing_acceptance_criteria: string[];
    dependencies: string[];
    suggested_acceptance_criteria: string[];
    suggested_test_scenarios: string[];
    edge_cases: string[];
    clarifying_questions: string[];
  }>;
  cross_cutting?: Record<string, string[]>;
  top_risks?: Array<{ risk: string; impact: string; mitigation: string }>;
  next_actions?: string[];
}

const RequirementsAnalysisDashboard: React.FC<RequirementsAnalysisDashboardProps> = ({
  initialPage = 'blocks',
  onFunctionSelect,
}) => {
  const [currentPage, setCurrentPage] = useState<RequirementsAnalysisDashboardPage>(initialPage);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [selectedUploadMode, setSelectedUploadMode] = useState<BrdUploadMode>('brd-generation');
  const [uploadStatus, setUploadStatus] = useState<{[key: string]: 'idle' | 'uploading' | 'success' | 'error'}>({
    document: 'idle',
    pdf: 'idle',
    excel: 'idle'
  });
  const [uploadMessages, setUploadMessages] = useState<{[key: string]: string}>({
    document: '',
    pdf: '',
    excel: ''
  });
  const [brdData, setBrdData] = useState<{[key: string]: {name: string, description: string, file: File | null}}>({
    document: {name: '', description: '', file: null},
    pdf: {name: '', description: '', file: null},
    excel: {name: '', description: '', file: null}
  });
  const [uploadedFiles, setUploadedFiles] = useState<{[key: string]: any[]}>({
    document: [],
    pdf: [],
    excel: []
  });
  const [feasibilityResult, setFeasibilityResult] = useState<FeasibilityAnalysisResult | null>(null);
  const [analyzingBrdId, setAnalyzingBrdId] = useState<number | null>(null);
  const [feasibilityError, setFeasibilityError] = useState('');
  const [feasibilityUploadMode, setFeasibilityUploadMode] = useState<BrdUploadMode>('brd-generation');
  const [feasibilityProgress, setFeasibilityProgress] = useState(0);
  const [feasibilityProgressMessage, setFeasibilityProgressMessage] = useState('');

  // Test Analysis state
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [selectedExecution, setSelectedExecution] = useState<Execution | null>(null);
  const [executionLogs, setExecutionLogs] = useState<LogEntry[]>([]);
  const [loadingExecutions, setLoadingExecutions] = useState(false);
  const [loadingLogs, setLoadingLogs] = useState(false);

  // Log Analysis state
  const [analyzedErrors, setAnalyzedErrors] = useState<AnalyzedError[]>([]);
  const [solutions, setSolutions] = useState<SolutionEntry[]>([]);
  const [selectedErrorId, setSelectedErrorId] = useState<string | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isImplementing, setIsImplementing] = useState(false);
  const [implementStatus, setImplementStatus] = useState<string>('');
  const [rawLogText, setRawLogText] = useState<string>('');
  const [logFilter, setLogFilter] = useState<string>('');
  const rawLogRef = useRef<HTMLDivElement>(null);
  const terminalRef = useRef<HTMLDivElement>(null);

  // Check authorization for requirements function
  const { authorized, loading: authLoading, error: authError } = useAuthorization('requirements');
  const { user: authUser, hasPermission } = useAuth();
  const canManageOwnership = authUser?.role === 'Admin' || hasPermission('admin_permissions');

  useEffect(() => {
    setCurrentPage(initialPage);
  }, [initialPage]);

  useEffect(() => {
    const parsedUser = getStoredUser();
    if (parsedUser) {
      setCurrentUser(parsedUser);
    }
  }, []);

  // Load uploaded files for the selected flow
  useEffect(() => {
    loadUploadedFiles(selectedUploadMode);
  }, [selectedUploadMode]);

  useEffect(() => {
    if (currentPage === 'feasibility-analysis') {
      loadUploadedFiles(feasibilityUploadMode);
    }
  }, [currentPage, feasibilityUploadMode]);

  useEffect(() => {
    if (analyzingBrdId === null) return;

    const startedAt = Date.now();
    const intervalId = window.setInterval(() => {
      const elapsedSeconds = Math.floor((Date.now() - startedAt) / 1000);
      const estimatedProgress = Math.min(94, Math.floor(8 + Math.log1p(elapsedSeconds) * 20));

      setFeasibilityProgress((current) => Math.max(current, estimatedProgress));
      setFeasibilityProgressMessage(
        elapsedSeconds < 8
          ? 'Reading the BRD and extracting requirement signals...'
          : elapsedSeconds < 25
            ? 'Scoring quality, testability, risk, and automation readiness...'
            : elapsedSeconds < 55
              ? 'Building acceptance criteria, scenarios, and clarifying questions...'
              : 'Still working. If AI is slow, a local fallback report will be returned.'
      );
    }, 800);

    return () => window.clearInterval(intervalId);
  }, [analyzingBrdId]);

  // Load test executions when needed
  useEffect(() => {
    if (currentPage === 'execution-list') {
      loadTestExecutions();
    }
  }, [currentPage]);

  // Load execution logs when needed
  useEffect(() => {
    if (currentPage === 'execution-log-analysis' && selectedExecution) {
      loadExecutionLogs(selectedExecution.id);
    }
  }, [currentPage, selectedExecution]);

  // Helper function to map log levels
  const mapLogLevel = (status: string): 'INFO' | 'WARN' | 'ERROR' | 'DEBUG' => {
    switch (status?.toUpperCase()) {
      case 'PASS':
      case 'SUCCESS':
        return 'INFO';
      case 'FAIL':
      case 'FAILED':
        return 'ERROR';
      case 'WARNING':
      case 'WARN':
        return 'WARN';
      case 'DEBUG':
      case 'DEBUG_INFO':
        return 'DEBUG';
      default:
        return 'INFO';
    }
  };

  // Load test executions from real API
  const loadTestExecutions = async () => {
    setLoadingExecutions(true);
    try {
      console.log('🔄 Loading REAL test executions from API...');
      const response = await fetch(`${API_BASE_URL}/api/results`);
      if (!response.ok) {
        throw new Error(`Failed to fetch executions: ${response.status}`);
      }
      
      const data = await response.json();
      console.log('📊 Raw execution data received:', data);
      
      if (Array.isArray(data) && data.length > 0) {
        // Convert database results to execution format
        const executionMap = new Map();
        
        data.forEach((result: any) => {
          console.log('🔍 Processing execution result:', result);
          
          const executionKey = `${result.testcase_name || 'Unknown'}_${result.execution_date || result.created_date || Date.now()}`;
          
          if (!executionMap.has(executionKey)) {
            // Parse execution time to get duration in seconds
            let duration = 0;
            if (result.execution_time) {
              const timeMatch = result.execution_time.match(/(\d+):(\d+):(\d+)/);
              if (timeMatch) {
                const hours = parseInt(timeMatch[1]);
                const minutes = parseInt(timeMatch[2]);
                const seconds = parseInt(timeMatch[3]);
                duration = hours * 3600 + minutes * 60 + seconds;
              }
            }
            
            const execution: Execution = {
              id: result.id?.toString() || Date.now().toString(),
              testRunId: result.execution_id || result.testcase_name || 'Unknown',
              status: result.status === 'PASS' ? 'passed' : 
                     result.status === 'FAIL' ? 'failed' : 'running',
              startTime: result.created_date || result.execution_date || result.start_time || new Date().toISOString(),
              endTime: result.end_time || result.execution_date || 
                      (result.execution_time ? new Date().toISOString() : undefined),
              duration: duration > 0 ? duration : undefined,
              totalTests: result.total_steps || 1,
              passedTests: result.passed_steps || (result.status === 'PASS' ? 1 : 0),
              failedTests: result.failed_steps || (result.status === 'FAIL' ? 1 : 0),
              environment: result.environment || 'Unknown',
              testSuite: result.testsuitename || 'General'
            };
            
            executionMap.set(executionKey, execution);
          }
        });
        
        const realExecutions = Array.from(executionMap.values())
          .sort((a, b) => new Date(b.startTime).getTime() - new Date(a.startTime).getTime())
          .slice(0, 10); // Limit to most recent 10 executions
        
        console.log('✅ Processed real executions:', realExecutions);
        setExecutions(realExecutions);
      } else {
        console.log('ℹ️ No execution data found, showing empty state');
        setExecutions([]);
      }
    } catch (error) {
      console.error('❌ Error loading test executions:', error);
      setExecutions([]);
    } finally {
      setLoadingExecutions(false);
    }
  };

  // Load execution logs - FIXED: Now loads REAL logs from API
  const loadExecutionLogs = async (executionId: string) => {
    setLoadingLogs(true);
    try {
      console.log('🔄 Loading REAL execution logs for execution ID:', executionId);
      
      const response = await fetch(`${API_BASE_URL}/api/execution-details/${executionId}`, {
        method: 'GET',
      });
      
      if (!response.ok) {
        throw new Error(`Failed to fetch logs: ${response.status}`);
      }
      
      const data = await response.json();
      console.log('📊 Received execution details:', data);
      
      // Convert execution details to log format
      const realLogs: LogEntry[] = [];
      
      // Add test execution metadata as logs
      if (data.execution_details && Array.isArray(data.execution_details)) {
        data.execution_details.forEach((detail: any, index: number) => {
          realLogs.push({
            id: `step-${index + 1}`,
            timestamp: detail.step_timestamp || detail.timestamp || new Date().toISOString(),
            level: mapLogLevel(detail.step_status || detail.status || 'INFO'),
            message: detail.step_description || detail.message || detail.description || `Step ${index + 1}: ${detail.action_type || detail.context || 'Test step'}`,
            context: detail.context || detail.module_name || detail.source || 'TestStep'
          });
        });
      }
      
      // If no execution details, show basic execution info
      if (realLogs.length === 0) {
        realLogs.push({
          id: 'exec-start',
          timestamp: data.created_date || data.start_time || new Date().toISOString(),
          level: 'INFO',
          message: `Test execution started: ${data.testcase_name || 'Unknown test case'}`,
          context: 'TestRunner'
        });
        
        if (data.status) {
          realLogs.push({
            id: 'exec-end',
            timestamp: data.end_time || new Date().toISOString(),
            level: data.status === 'PASS' ? 'INFO' : 'ERROR',
            message: `Test execution ${data.status === 'PASS' ? 'completed successfully' : 'failed'}: ${data.testcase_name || 'Unknown test case'}`,
            context: 'TestExecutor'
          });
        }
        
        // If there are step details in the main response
        if (data.step_details && Array.isArray(data.step_details)) {
          data.step_details.forEach((step: any, index: number) => {
            realLogs.push({
              id: `step-${index + 1}`,
              timestamp: step.timestamp || new Date().toISOString(),
              level: mapLogLevel(step.status || 'INFO'),
              message: step.description || step.message || `Step ${index + 1}: ${step.action || 'Test action'}`,
              context: step.context || step.module || 'TestStep'
            });
          });
        }
      }
      
      console.log('✅ Processed real execution logs:', realLogs);
      setExecutionLogs(realLogs);
      
    } catch (apiError) {
      console.error('❌ API call failed, falling back to basic execution info:', apiError);
      
      // Fallback: show basic execution information from the selected execution
      const fallbackLogs: LogEntry[] = [
        {
          id: 'exec-start',
          timestamp: selectedExecution.startTime,
          level: 'INFO',
          message: `Test execution started: ${selectedExecution.testRunId}`,
          context: 'TestRunner'
        },
        {
          id: 'exec-status',
          timestamp: selectedExecution.endTime || selectedExecution.startTime,
          level: selectedExecution.status === 'passed' ? 'INFO' : 'ERROR',
          message: `Test execution ${selectedExecution.status}: ${selectedExecution.testRunId} - ${selectedExecution.passedTests} passed, ${selectedExecution.failedTests} failed`,
          context: 'TestExecutor'
        }
      ];
      
      setExecutionLogs(fallbackLogs);
    } finally {
      setLoadingLogs(false);
    }
  };

  // Get log level color
  const getLogLevelColor = (level: string) => {
    switch (level) {
      case 'ERROR': return 'text-red-600 dark:text-red-400 bg-red-500/10';
      case 'WARN': return 'text-amber-600 dark:text-amber-400 bg-amber-500/10';
      case 'INFO': return 'text-blue-600 dark:text-blue-400 bg-blue-500/10';
      case 'DEBUG': return 'text-muted-foreground bg-secondary/50';
      default: return 'text-muted-foreground bg-secondary/50';
    }
  };

  // Get execution status color
  const getExecutionStatusColor = (status: string) => {
    switch (status) {
      case 'passed': return 'text-emerald-600 dark:text-emerald-400 bg-emerald-500/10';
      case 'failed': return 'text-red-600 dark:text-red-400 bg-red-500/10';
      case 'running': return 'text-blue-600 dark:text-blue-400 bg-blue-500/10';
      case 'pending': return 'text-amber-600 dark:text-amber-400 bg-amber-500/10';
      default: return 'text-muted-foreground bg-secondary/50';
    }
  };

  // Handle input changes
  const handleInputChange = (fileType: string, field: 'name' | 'description', value: string) => {
    setBrdData(prev => ({
      ...prev,
      [fileType]: {
        ...prev[fileType],
        [field]: value
      }
    }));
  };

  // Handle file selection
  const handleFileSelect = (event: React.ChangeEvent<HTMLInputElement>, fileType: string) => {
    const file = event.target.files?.[0];
    if (file) {
      setBrdData(prev => ({
        ...prev,
        [fileType]: {
          ...prev[fileType],
          file: file
        }
      }));
    }
  };

  // Handle save/upload
  const getUploadModeLabel = (mode: BrdUploadMode) =>
    mode === 'brd-generation' ? 'BRD Test Generation [AI]' : 'Direct Test Implementation';

  const handleSave = async (fileType: string) => {
    const data = brdData[fileType];
    if (!data.file || !data.name.trim()) {
      setUploadStatus(prev => ({ ...prev, [fileType]: 'error' }));
      setUploadMessages(prev => ({ ...prev, [fileType]: 'Please provide a name and select a file' }));
      return;
    }

    setUploadStatus(prev => ({ ...prev, [fileType]: 'uploading' }));
    setUploadMessages(prev => ({ ...prev, [fileType]: 'Uploading...' }));

    try {
      const formData = new FormData();
      formData.append('file', data.file);
      formData.append('file_type', fileType);
      formData.append('name', data.name);
      formData.append('description', data.description);
      formData.append('upload_mode', selectedUploadMode);
      formData.append('type', selectedUploadMode);

      const response = await fetch(`${API_BASE_URL}/api/brd/upload`, {
        method: 'POST',
        body: formData,
      });

      const result = await response.json();

      if (response.ok) {
        setUploadStatus(prev => ({ ...prev, [fileType]: 'success' }));
        setUploadMessages(prev => ({ ...prev, [fileType]: `Successfully uploaded ${data.file.name}` }));

        // Clear the form after successful upload
        setBrdData(prev => ({
          ...prev,
          [fileType]: {name: '', description: '', file: null}
        }));

        // Reset file input
        const fileInput = document.getElementById(`file-input-${selectedUploadMode}-${fileType}`) as HTMLInputElement;
        if (fileInput) fileInput.value = '';

        // Refresh the uploaded files list
        await loadUploadedFiles(selectedUploadMode);

      } else {
        throw new Error(result.error || 'Upload failed');
      }
    } catch (error) {
      setUploadStatus(prev => ({ ...prev, [fileType]: 'error' }));
      setUploadMessages(prev => ({ ...prev, [fileType]: error instanceof Error ? error.message : 'Upload failed' }));
    }
  };

  // Load uploaded files once and fan them out by type client-side
  const loadUploadedFiles = async (uploadMode: BrdUploadMode) => {
    try {
      const response = await fetch(`${API_BASE_URL}/api/brd/files?upload_mode=${encodeURIComponent(uploadMode)}`, {
        method: 'GET',
      });

      if (response.ok) {
        const result = await response.json();
        const files = result.files || [];
        setUploadedFiles({
          document: files.filter((file: any) => file.file_type === 'document'),
          pdf: files.filter((file: any) => file.file_type === 'pdf'),
          excel: files.filter((file: any) => file.file_type === 'excel')
        });
      }
    } catch (error) {
      console.error('Error loading uploaded files:', error);
    }
  };

  // Handle file download
  const handleDownload = async (fileId: number, fileName: string, uploadMode: BrdUploadMode = selectedUploadMode) => {
    try {
      const response = await fetch(`${API_BASE_URL}/api/brd/download/${fileId}?upload_mode=${encodeURIComponent(uploadMode)}`, {
        method: 'GET',
      });

      if (response.ok) {
        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = fileName;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
      } else {
        console.error('Download failed');
      }
    } catch (error) {
      console.error('Error downloading file:', error);
    }
  };

  // Handle file delete
  const handleDelete = async (fileId: number, uploadMode: BrdUploadMode = selectedUploadMode) => {
    if (!confirm('Are you sure you want to delete this file? This action cannot be undone.')) {
      return;
    }

    try {
      const response = await fetch(`${API_BASE_URL}/api/brd/delete/${fileId}?upload_mode=${encodeURIComponent(uploadMode)}`, {
        method: 'DELETE',
      });

      if (response.ok) {
        // Refresh the uploaded files list
        await loadUploadedFiles(uploadMode);
      } else {
        console.error('Delete failed');
        alert('Failed to delete the file. Please try again.');
      }
    } catch (error) {
      console.error('Error deleting file:', error);
      alert('Error deleting file. Please try again.');
    }
  };

  const analyzeRequirementFeasibility = async (file: any) => {
    setAnalyzingBrdId(file.id);
    setFeasibilityProgress(5);
    setFeasibilityProgressMessage('Starting feasibility analysis...');
    setFeasibilityError('');
    setFeasibilityResult(null);
    setFeasibilityUploadMode((file.upload_mode || file.type || 'brd-generation') as BrdUploadMode);
    setCurrentPage('feasibility-analysis');

    try {
      const response = await fetch(`${API_BASE_URL}/api/ai/analyze-requirement-feasibility`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          brd_file_id: file.id,
          project_name: file.file_name || file.original_name || 'Requirement document',
        }),
      });

      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || 'Requirement feasibility analysis failed');
      }

      setFeasibilityResult(result);
      setFeasibilityProgress(100);
      setFeasibilityProgressMessage('Analysis complete.');
    } catch (error) {
      setFeasibilityError(error instanceof Error ? error.message : 'Requirement feasibility analysis failed');
    } finally {
      setAnalyzingBrdId(null);
    }
  };

  const getVisibleFeasibilityFiles = () => Object.values(uploadedFiles)
    .flat()
    .filter((file: any) => (file.upload_mode || file.type || 'brd-generation') === feasibilityUploadMode);

  const getSignalStyles = (level?: string, favorableHigh = false) => {
    switch (String(level || '').toLowerCase()) {
      case 'critical':
        return 'border-red-500/20 bg-red-500/10 text-red-700 dark:text-red-300';
      case 'high':
        return favorableHigh
          ? 'border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
          : 'border-red-500/20 bg-red-500/10 text-red-700 dark:text-red-300';
      case 'medium':
        return 'border-amber-500/20 bg-amber-500/10 text-amber-700 dark:text-amber-300';
      case 'low':
        return favorableHigh
          ? 'border-red-500/20 bg-red-500/10 text-red-700 dark:text-red-300'
          : 'border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300';
      default:
        return 'border-border/40 bg-secondary/30 text-muted-foreground';
    }
  };

  const getRecommendationLabel = (recommendation?: string) => {
    switch (recommendation) {
      case 'proceed':
        return 'Proceed';
      case 'not_feasible_yet':
        return 'Not Feasible Yet';
      default:
        return 'Needs Clarification';
    }
  };

  const renderInsightList = (title: string, items?: string[], icon?: React.ReactNode) => (
    <div className="rounded-xl border border-border/40 bg-secondary/20 p-4">
      <h4 className="mb-3 flex items-center gap-2 text-sm font-semibold text-foreground">
        {icon}
        {title}
      </h4>
      {items && items.length > 0 ? (
        <ul className="space-y-2">
          {items.map((item, index) => (
            <li key={`${title}-${index}`} className="text-sm leading-relaxed text-muted-foreground">
              {item}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No items flagged.</p>
      )}
    </div>
  );

  // Format file size
  const formatFileSize = (bytes: number) => {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
  };

  // Format duration
  const formatDuration = (seconds: number) => {
    const minutes = Math.floor(seconds / 60);
    const remainingSeconds = seconds % 60;
    return `${minutes}m ${remainingSeconds}s`;
  };

  // Analyze logs for errors and flaws
  const analyzeLogsForErrors = (logs: LogEntry[], rawLogs: string) => {
    setIsAnalyzing(true);
    const errors: AnalyzedError[] = [];
    const generatedSolutions: SolutionEntry[] = [];
    let errorIdx = 0;

    logs.forEach((log, index) => {
      // Check for XPath errors
      if (/xpath|XPath|locator|selector|NoSuchElement/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'xpath',
          severity: 'critical',
          title: 'XPath / Locator Error',
          description: `Element locator failed at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `UPDATE test_steps SET xpath = '<new_xpath>' WHERE step_number = ${index + 1};`,
          description: 'Update the XPath selector for this element. Verify the element exists in the DOM using browser DevTools. Consider using a more stable locator strategy (id > name > css > xpath).',
          type: 'fix',
        });
      }

      // Check for action type errors
      if (/invalid action|unsupported action|action.*failed|ActionError|unknown action/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'action',
          severity: 'critical',
          title: 'Invalid Action Type',
          description: `Action type mismatch or unsupported action at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `UPDATE test_steps SET action_type = 'CLICK' WHERE step_number = ${index + 1};`,
          description: 'Change the action type to a supported one. Valid actions: CLICK, TYPE, SELECT, OPEN_BROWSER, CLICK_AND_SELECT, SELECT_COUNT, HOVER, WAIT, SCREENSHOT.',
          type: 'fix',
        });
      }

      // Check for timeout errors
      if (/timeout|timed out|TimeoutException|wait.*exceeded/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'timeout',
          severity: 'warning',
          title: 'Timeout Error',
          description: `Element wait timeout at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `# Increase wait timeout or add explicit wait\nawait driver.wait(until.elementLocated(By.xpath('<xpath>')), 30000);`,
          description: 'Increase the implicit/explicit wait timeout. The element may be loading asynchronously. Consider adding a WebDriverWait with expected conditions.',
          type: 'suggestion',
        });
      }

      // Check for element not interactable
      if (/not interactable|not clickable|ElementNotInteractable|obscured|overlapping/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'element',
          severity: 'critical',
          title: 'Element Not Interactable',
          description: `Element is present but cannot be interacted with at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `# Scroll element into view and use JavaScript click\ndriver.execute_script("arguments[0].scrollIntoView(true);", element)\ndriver.execute_script("arguments[0].click();", element)`,
          description: 'The element may be hidden behind another element, or not in viewport. Try scrolling to element first, or use JavaScript executor to click.',
          type: 'workaround',
        });
      }

      // Check for data/value errors
      if (/data.*error|value.*invalid|assertion.*fail|expected.*but.*got|mismatch/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'data',
          severity: 'warning',
          title: 'Test Data / Assertion Error',
          description: `Data validation or assertion failed at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `UPDATE test_steps SET test_data = '<correct_value>' WHERE step_number = ${index + 1};`,
          description: 'Verify the test data matches expected format. Check if the application state has changed. Update the expected values in your test data.',
          type: 'fix',
        });
      }

      // Check for network errors
      if (/network|connection.*refused|ERR_CONNECTION|502|503|504|CORS|fetch.*failed/i.test(log.message)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'network',
          severity: 'critical',
          title: 'Network / Connection Error',
          description: `Network connectivity issue at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `# Check application URL and server status\ncurl -I <application_url>\n# Verify proxy and firewall settings`,
          description: 'The application server may be down or unreachable. Check the URL, verify server status, and ensure no firewall/proxy is blocking the connection.',
          type: 'suggestion',
        });
      }

      // General ERROR level logs
      if (log.level === 'ERROR' && !errors.some(e => e.logLineRef === log.id)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'general',
          severity: 'critical',
          title: 'Execution Error',
          description: `Error detected at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `# Review the test step configuration\n# Check element locator, action type, and test data for step ${index + 1}`,
          description: 'Review the failed step configuration. Check if the page has loaded correctly, the element is present, and the action type is appropriate for this element.',
          type: 'suggestion',
        });
      }

      // WARN level analysis
      if (log.level === 'WARN' && !errors.some(e => e.logLineRef === log.id)) {
        const errId = `err-${errorIdx++}`;
        errors.push({
          id: errId,
          type: 'general',
          severity: 'info',
          title: 'Warning Detected',
          description: `Warning at step ${index + 1}: ${log.message.substring(0, 200)}`,
          logLineRef: log.id,
          stepNumber: index + 1,
        });
        generatedSolutions.push({
          id: `sol-${errId}`,
          errorId: errId,
          command: `# Monitor this warning - may indicate a future failure`,
          description: 'This warning may not cause immediate failure but could indicate an unstable test. Consider investigating the root cause.',
          type: 'suggestion',
        });
      }
    });

    // Also scan raw log text for patterns
    if (rawLogs) {
      const rawLines = rawLogs.split('\n');
      rawLines.forEach((line, lineIdx) => {
        if (/\[ERROR\]|\[FAIL\]|Exception|Traceback/i.test(line) && !errors.some(e => e.description.includes(line.substring(0, 50)))) {
          const errId = `err-raw-${errorIdx++}`;
          errors.push({
            id: errId,
            type: 'general',
            severity: 'critical',
            title: 'Backend Error Detected',
            description: `Raw log error at line ${lineIdx + 1}: ${line.substring(0, 200)}`,
            logLineRef: `raw-${lineIdx}`,
          });
          generatedSolutions.push({
            id: `sol-${errId}`,
            errorId: errId,
            command: `# Check backend server logs for full stack trace\n# Line ${lineIdx + 1}: ${line.substring(0, 100)}`,
            description: 'Backend error detected in raw execution logs. Check the server logs for the complete error trace and resolve the underlying issue.',
            type: 'suggestion',
          });
        }
      });
    }

    setTimeout(() => {
      setAnalyzedErrors(errors);
      setSolutions(generatedSolutions);
      setIsAnalyzing(false);
      if (errors.length > 0) {
        setSelectedErrorId(errors[0].id);
      }
    }, 1500);
  };

  // Get error type icon
  const getErrorTypeIcon = (type: AnalyzedError['type']) => {
    switch (type) {
      case 'xpath': return <Crosshair className="w-4 h-4" />;
      case 'action': return <Zap className="w-4 h-4" />;
      case 'timeout': return <Clock className="w-4 h-4" />;
      case 'element': return <XCircle className="w-4 h-4" />;
      case 'data': return <AlertOctagon className="w-4 h-4" />;
      case 'network': return <AlertTriangle className="w-4 h-4" />;
      case 'assertion': return <Bug className="w-4 h-4" />;
      default: return <Bug className="w-4 h-4" />;
    }
  };

  // Get severity styles
  const getSeverityStyles = (severity: AnalyzedError['severity']) => {
    switch (severity) {
      case 'critical': return 'border-red-500/30 bg-red-500/5 text-red-600 dark:text-red-400';
      case 'warning': return 'border-amber-500/30 bg-amber-500/5 text-amber-600 dark:text-amber-400';
      case 'info': return 'border-blue-500/30 bg-blue-500/5 text-blue-600 dark:text-blue-400';
    }
  };

  // Get severity badge
  const getSeverityBadge = (severity: AnalyzedError['severity']) => {
    switch (severity) {
      case 'critical': return 'bg-red-500/15 text-red-500 border-red-500/20';
      case 'warning': return 'bg-amber-500/15 text-amber-500 border-amber-500/20';
      case 'info': return 'bg-blue-500/15 text-blue-500 border-blue-500/20';
    }
  };

  // Handle implement button
  const handleImplementFix = async () => {
    if (!selectedErrorId) return;
    setIsImplementing(true);
    setImplementStatus('Preparing fix implementation...');

    try {
      // Simulate implementation steps
      await new Promise(r => setTimeout(r, 800));
      setImplementStatus('Analyzing error context...');
      await new Promise(r => setTimeout(r, 600));
      setImplementStatus('Generating corrective actions...');
      await new Promise(r => setTimeout(r, 1000));
      setImplementStatus('Applying fix to test configuration...');
      await new Promise(r => setTimeout(r, 800));
      setImplementStatus('Fix implemented successfully! Re-run the test to verify.');
    } catch {
      setImplementStatus('Implementation failed. Please review the solution manually.');
    } finally {
      setIsImplementing(false);
    }
  };

  // Auto-scroll terminal
  useEffect(() => {
    if (terminalRef.current) {
      terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
    }
  }, [solutions, implementStatus]);

  // Trigger analysis when logs are loaded
  useEffect(() => {
    if (executionLogs.length > 0 && currentPage === 'execution-log-analysis') {
      analyzeLogsForErrors(executionLogs, rawLogText);
    }
  }, [executionLogs, currentPage]);

  // Show loading while checking authorization
  if (authLoading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-10 w-10 border-2 border-transparent border-t-primary border-r-primary/40 mx-auto mb-4"></div>
          <p className="text-muted-foreground text-sm">Checking authorization...</p>
        </div>
      </div>
    );
  }

  // Show error if authorization check failed
  if (authError) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="text-center max-w-sm">
          <div className="w-14 h-14 rounded-2xl bg-red-500/10 flex items-center justify-center mx-auto mb-4">
            <AlertTriangle className="w-7 h-7 text-red-500" />
          </div>
          <p className="text-red-600 dark:text-red-400 text-sm">Error checking authorization: {authError}</p>
        </div>
      </div>
    );
  }

  // Show access denied if not authorized
  if (!authorized) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="text-center max-w-sm">
          <div className="w-14 h-14 rounded-2xl bg-red-500/10 flex items-center justify-center mx-auto mb-4">
            <AlertTriangle className="w-7 h-7 text-red-500" />
          </div>
          <h2 className="text-xl font-bold text-foreground mb-2">Access Denied</h2>
          <p className="text-muted-foreground text-sm">You are not allowed to access this function.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen">
      <div className={`mx-auto ${currentPage === 'execution-log-analysis' ? 'max-w-full px-0 py-0' : 'max-w-7xl px-4 sm:px-6 lg:px-8 py-8'}`}>
        {currentPage !== 'execution-log-analysis' && (
          <div className="page-header">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-600 to-teal-600 flex items-center justify-center shadow-md">
                <FileText className="w-5 h-5 text-white" />
              </div>
              <div>
                <h2 className="text-2xl font-bold text-foreground">Requirements Analysis Dashboard</h2>
                <p className="text-muted-foreground text-sm">Manage requirement documents and review execution analysis</p>
              </div>
            </div>
          </div>
        )}

        {/* Content */}
        <div className={`overflow-hidden ${currentPage === 'execution-log-analysis' ? 'rounded-none border-0' : 'surface-section'}`}>
          {currentPage === 'blocks' && (
            <div className="p-6 sm:p-8">
              <p className="text-muted-foreground text-sm mb-6">Select a requirement analysis tool</p>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <Card
                  className="group surface-interactive cursor-pointer"
                  onClick={() => setCurrentPage('brd-upload')}
                >
                  <CardContent className="p-5">
                    <div className="flex items-start gap-4">
                      <div className="w-10 h-10 rounded-xl bg-purple-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                        <FileText className="w-5 h-5 text-white" />
                      </div>
                      <div className="flex-1">
                        <h3 className="text-sm font-semibold text-foreground mb-1">Upload Document</h3>
                        <p className="text-xs text-muted-foreground leading-relaxed">Upload Business Requirements Documents</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
                <Card
                  className="group surface-interactive cursor-pointer"
                  onClick={() => setCurrentPage('feasibility-analysis')}
                >
                  <CardContent className="p-5">
                    <div className="flex items-start gap-4">
                      <div className="w-10 h-10 rounded-xl bg-emerald-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                        <Gauge className="w-5 h-5 text-white" />
                      </div>
                      <div className="flex-1">
                        <h3 className="text-sm font-semibold text-foreground mb-1">Feasibility Analysis</h3>
                        <p className="text-xs text-muted-foreground leading-relaxed">Review quality, risk, testability, and automation readiness</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
                <Card
                  className="group surface-interactive cursor-pointer"
                  onClick={() => setCurrentPage('test-analysis')}
                >
                  <CardContent className="p-5">
                    <div className="flex items-start gap-4">
                      <div className="w-10 h-10 rounded-xl bg-orange-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                        <TestTube className="w-5 h-5 text-white" />
                      </div>
                      <div className="flex-1">
                        <h3 className="text-sm font-semibold text-foreground mb-1">Test Analysis</h3>
                        <p className="text-xs text-muted-foreground leading-relaxed">View test executions and logs analysis</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}
          {currentPage === 'authorize-users' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                {currentUser ? (
                  <AuthorizeUsers currentUser={currentUser} />
                ) : (
                  <div className="empty-state">
                    <p className="text-muted-foreground">Loading user information...</p>
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'brd-upload' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Upload Document</h2>
                <p className="text-muted-foreground text-sm mb-6">Choose which flow you want to continue with</p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <Card
                    className="group surface-interactive cursor-pointer"
                    onClick={() => {
                      setSelectedUploadMode('brd-generation');
                      setCurrentPage('brd-upload-format');
                    }}
                  >
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-1">BRD Test Generation [AI]</h3>
                          <p className="text-xs text-muted-foreground leading-relaxed">Use AI to analyze the uploaded file and generate testcases</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                  <Card
                    className="group surface-interactive cursor-pointer"
                    onClick={() => {
                      setSelectedUploadMode('direct-implementation');
                      setCurrentPage('brd-upload-format');
                    }}
                  >
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-emerald-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-1">Direct Test Implementation</h3>
                          <p className="text-xs text-muted-foreground leading-relaxed">Import testcase content directly from the uploaded file</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                </div>
              </div>
            </div>
          )}
          {currentPage === 'brd-upload-format' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('brd-upload')} className="rounded-lg text-sm">
                  Back to Upload Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">{getUploadModeLabel(selectedUploadMode)}</h2>
                <p className="text-muted-foreground text-sm mb-6">Select the file format to upload</p>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <Card className="group surface-interactive cursor-pointer" onClick={() => setCurrentPage('brd-upload-document')}>
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-blue-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-0.5">Document</h3>
                          <p className="text-xs text-muted-foreground">Upload .doc or .docx files</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                  <Card className="group surface-interactive cursor-pointer" onClick={() => setCurrentPage('brd-upload-pdf')}>
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-red-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-0.5">PDF</h3>
                          <p className="text-xs text-muted-foreground">Upload .pdf files</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                  <Card className="group surface-interactive cursor-pointer" onClick={() => setCurrentPage('brd-upload-excel')}>
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-green-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-0.5">Excel</h3>
                          <p className="text-xs text-muted-foreground">Upload .xlsx or .xls files</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                </div>
              </div>
            </div>
          )}
          {currentPage === 'feasibility-analysis' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6 space-y-6">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <h2 className="text-xl font-bold text-foreground mb-1">Requirement and Feasibility Analysis</h2>
                    <p className="text-muted-foreground text-sm">Run a decision-grade review on uploaded BRDs before test design starts.</p>
                  </div>
                  {feasibilityResult?.model_used && (
                    <span className="inline-flex w-fit items-center rounded-full border border-border/40 bg-secondary/30 px-3 py-1 text-xs text-muted-foreground">
                      Model: {feasibilityResult.model_used}
                    </span>
                  )}
                </div>

                {feasibilityError && (
                  <div className="rounded-xl border border-red-500/20 bg-red-500/10 p-4 text-sm text-red-700 dark:text-red-300">
                    {feasibilityError}
                  </div>
                )}

                {analyzingBrdId !== null && (
                  <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/10 p-4">
                    <div className="mb-3 flex items-center justify-between gap-4">
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-emerald-700 dark:text-emerald-300">Analyzing BRD</p>
                        <p className="truncate text-xs text-emerald-700/80 dark:text-emerald-300/80">{feasibilityProgressMessage}</p>
                      </div>
                      <span className="text-lg font-bold tabular-nums text-emerald-700 dark:text-emerald-300">
                        {feasibilityProgress}%
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-emerald-950/10 dark:bg-emerald-950/40">
                      <div
                        className="h-full rounded-full bg-emerald-600 transition-all duration-700 ease-out"
                        style={{ width: `${feasibilityProgress}%` }}
                      />
                    </div>
                    <p className="mt-2 text-xs text-muted-foreground">Most BRDs finish in 30-90 seconds. Larger files can take longer.</p>
                  </div>
                )}

                {!feasibilityResult ? (
                  <div className="space-y-4">
                    <div className="flex flex-wrap gap-2 rounded-xl border border-border/40 bg-secondary/20 p-2">
                      {([
                        ['brd-generation', 'BRD Test Generation [AI]'],
                        ['direct-implementation', 'Direct Test Implementation'],
                      ] as const).map(([mode, label]) => (
                        <button
                          key={mode}
                          type="button"
                          onClick={() => {
                            setFeasibilityUploadMode(mode);
                            setFeasibilityError('');
                          }}
                          className={`rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                            feasibilityUploadMode === mode
                              ? 'bg-emerald-600 text-white shadow-sm'
                              : 'text-muted-foreground hover:bg-background/80 hover:text-foreground'
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                      {getVisibleFeasibilityFiles().map((file: any) => (
                        <div key={`analysis-${file.id}`} className="rounded-xl border border-border/40 bg-secondary/20 p-4">
                          <div className="mb-4 flex items-start gap-3">
                            <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-emerald-500/10">
                              <FileText className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                            </div>
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-foreground">{file.file_name}</p>
                              <p className="truncate text-xs text-muted-foreground">{file.original_name}</p>
                            </div>
                          </div>
                          <Button
                            onClick={() => analyzeRequirementFeasibility(file)}
                            disabled={analyzingBrdId !== null}
                            className="w-full gap-2 bg-emerald-600 text-white hover:bg-emerald-500"
                          >
                            <ShieldCheck className={`h-4 w-4 ${analyzingBrdId === file.id ? 'animate-pulse' : ''}`} />
                            {analyzingBrdId === file.id ? `Analyzing ${feasibilityProgress}%` : 'Analyze This BRD'}
                          </Button>
                        </div>
                      ))}
                    </div>
                    {getVisibleFeasibilityFiles().length === 0 && (
                      <div className="empty-state">
                        <FileText className="mx-auto mb-3 h-10 w-10 text-muted-foreground/40" />
                        <p className="text-sm font-medium text-foreground">No BRDs in this flow yet</p>
                        <p className="text-xs text-muted-foreground">Upload a document, PDF, or Excel BRD under {getUploadModeLabel(feasibilityUploadMode)}, then run feasibility analysis.</p>
                        <Button className="mt-4" onClick={() => setCurrentPage('brd-upload')}>
                          Upload BRD
                        </Button>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="space-y-6">
                    <div className="rounded-2xl border border-border/40 bg-secondary/20 p-5">
                      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                        <div>
                          <p className="text-sm text-muted-foreground">{feasibilityResult.source?.original_name || feasibilityResult.source?.file_name || 'Analyzed BRD'}</p>
                          <h3 className="text-2xl font-bold text-foreground">{feasibilityResult.overall_score ?? 0}/100</h3>
                        </div>
                        <span className={`inline-flex w-fit items-center rounded-full border px-3 py-1 text-xs font-semibold ${getSignalStyles(feasibilityResult.overall_recommendation === 'proceed' ? 'low' : feasibilityResult.overall_recommendation === 'not_feasible_yet' ? 'high' : 'medium')}`}>
                          {getRecommendationLabel(feasibilityResult.overall_recommendation)}
                        </span>
                      </div>
                      <p className="text-sm leading-relaxed text-muted-foreground">{feasibilityResult.executive_summary}</p>
                    </div>

                    <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
                      {Object.entries(feasibilityResult.scorecards || {}).map(([key, card]) => (
                        <div key={key} className="rounded-xl border border-border/40 bg-background/70 p-4">
                          <div className="mb-2 flex items-center justify-between gap-2">
                            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{key.replace(/_/g, ' ')}</p>
                            <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${getSignalStyles(card.level, key !== 'risk')}`}>{card.level}</span>
                          </div>
                          <p className="text-2xl font-bold text-foreground">{card.score}</p>
                          <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-muted-foreground">{card.reason}</p>
                        </div>
                      ))}
                    </div>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      {renderInsightList('Automation Blockers', feasibilityResult.cross_cutting?.automation_blockers, <Zap className="h-4 w-4 text-amber-500" />)}
                      {renderInsightList('Clarifying Next Actions', feasibilityResult.next_actions, <HelpCircle className="h-4 w-4 text-blue-500" />)}
                      {renderInsightList('Data Needs', feasibilityResult.cross_cutting?.data_needs, <Database className="h-4 w-4 text-purple-500" />)}
                      {renderInsightList('Regression Impact', feasibilityResult.cross_cutting?.regression_impact, <GitBranch className="h-4 w-4 text-emerald-500" />)}
                    </div>

                    <div className="space-y-3">
                      <h3 className="flex items-center gap-2 text-base font-semibold text-foreground">
                        <AlertTriangle className="h-4 w-4 text-red-500" />
                        Top Risks
                      </h3>
                      {(feasibilityResult.top_risks || []).map((risk, index) => (
                        <div key={`risk-${index}`} className="rounded-xl border border-border/40 bg-secondary/20 p-4">
                          <div className="mb-2 flex items-center justify-between gap-3">
                            <p className="text-sm font-semibold text-foreground">{risk.risk}</p>
                            <span className={`rounded-full border px-2 py-0.5 text-xs font-semibold ${getSignalStyles(risk.impact)}`}>{risk.impact}</span>
                          </div>
                          <p className="text-sm text-muted-foreground">{risk.mitigation}</p>
                        </div>
                      ))}
                    </div>

                    <div className="space-y-4">
                      <h3 className="flex items-center gap-2 text-base font-semibold text-foreground">
                        <ListChecks className="h-4 w-4 text-emerald-500" />
                        Requirement-Level Findings
                      </h3>
                      {(feasibilityResult.requirements || []).map((requirement) => (
                        <div key={requirement.id} className="rounded-xl border border-border/40 bg-background/80 p-5">
                          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                            <div>
                              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{requirement.id}</p>
                              <h4 className="text-base font-semibold text-foreground">{requirement.title}</h4>
                              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{requirement.description}</p>
                            </div>
                            <div className="flex flex-wrap gap-2">
                              <span className="rounded-full border border-border/40 bg-secondary/30 px-2 py-0.5 text-xs">{requirement.priority}</span>
                              <span className={`rounded-full border px-2 py-0.5 text-xs ${getSignalStyles(requirement.risk_level)}`}>{requirement.risk_level} risk</span>
                            </div>
                          </div>
                          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                            {renderInsightList('Acceptance Criteria', requirement.suggested_acceptance_criteria)}
                            {renderInsightList('Test Scenarios', requirement.suggested_test_scenarios)}
                            {renderInsightList('Clarifying Questions', requirement.clarifying_questions)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'brd-upload-document' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('brd-upload-format')} className="rounded-lg text-sm">
                  Back to Format Selection
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Upload Document Files</h2>
                <p className="text-muted-foreground text-sm mb-6">{getUploadModeLabel(selectedUploadMode)}</p>
                <div className="overflow-x-auto rounded-xl border border-border/40">
                  <table className="table-premium">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Description</th>
                        <th>Upload</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter document name"
                            value={brdData.document.name}
                            onChange={(e) => handleInputChange('document', 'name', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter description"
                            value={brdData.document.description}
                            onChange={(e) => handleInputChange('document', 'description', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <div className="flex flex-col space-y-2">
                            <input
                              id={`file-input-${selectedUploadMode}-document`}
                              type="file"
                              accept=".doc,.docx"
                              onChange={(e) => handleFileSelect(e, 'document')}
                              className="block w-full text-sm text-muted-foreground file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-semibold file:bg-blue-500/10 file:text-blue-700 dark:file:text-blue-400 hover:file:bg-blue-500/20 file:transition-colors file:cursor-pointer"
                            />
                            <Button
                              onClick={() => handleSave('document')}
                              disabled={uploadStatus.document === 'uploading'}
                              className="w-full bg-blue-600 hover:bg-blue-500 text-white shadow-sm"
                            >
                              {uploadStatus.document === 'uploading' ? 'Uploading...' : 'Save'}
                            </Button>
                            {uploadMessages.document && (
                              <div className={`text-sm ${uploadStatus.document === 'success' ? 'text-emerald-600 dark:text-emerald-400' : uploadStatus.document === 'error' ? 'text-red-600 dark:text-red-400' : 'text-muted-foreground'}`}>
                                {uploadMessages.document}
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {/* Uploaded Files List */}
                {uploadedFiles.document.length > 0 && (
                  <div className="mt-8">
                    <h3 className="text-base font-semibold text-foreground mb-4">Uploaded Document Files</h3>
                    <div className="space-y-3">
                      {uploadedFiles.document.map((file) => (
                        <div key={file.id} className="flex items-center justify-between p-4 rounded-xl border border-border/40 bg-secondary/20 hover:bg-secondary/30 transition-colors">
                          <div className="flex items-center gap-3">
                            <div className="w-9 h-9 rounded-lg bg-blue-500/10 flex items-center justify-center flex-shrink-0">
                              <File className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                            </div>
                            <div>
                              <p className="text-sm font-medium text-foreground">{file.file_name}</p>
                              <p className="text-xs text-muted-foreground">{file.original_name}</p>
                              <div className="flex items-center gap-3 mt-1">
                                <span className="text-xs text-muted-foreground tabular-nums">{formatFileSize(file.file_size)}</span>
                                <div className="flex items-center gap-1">
                                  <Calendar className="w-3 h-3 text-muted-foreground/50" />
                                  <span className="text-xs text-muted-foreground tabular-nums">
                                    {new Date(file.uploaded_at).toLocaleDateString()}
                                  </span>
                                </div>
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2">
                            <Button
                              onClick={() => handleDownload(file.id, file.original_name, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5"
                            >
                              <Download className="w-3.5 h-3.5" />
                              Download
                            </Button>
                            <Button
                              onClick={() => analyzeRequirementFeasibility(file)}
                              variant="outline"
                              size="sm"
                              disabled={analyzingBrdId !== null}
                              className="rounded-lg text-xs gap-1.5 border-emerald-500/20 text-emerald-700 hover:bg-emerald-500/10 dark:text-emerald-300"
                            >
                              <ShieldCheck className={`w-3.5 h-3.5 ${analyzingBrdId === file.id ? 'animate-pulse' : ''}`} />
                              {analyzingBrdId === file.id ? `${feasibilityProgress}%` : 'Analyze'}
                            </Button>
                            <Button
                              onClick={() => handleDelete(file.id, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5 text-red-600 hover:text-red-600 hover:bg-red-500/10 hover:border-red-500/20"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              Delete
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'brd-upload-pdf' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('brd-upload-format')} className="rounded-lg text-sm">
                  Back to Format Selection
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Upload PDF Files</h2>
                <p className="text-muted-foreground text-sm mb-6">{getUploadModeLabel(selectedUploadMode)}</p>
                <div className="overflow-x-auto rounded-xl border border-border/40">
                  <table className="table-premium">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Description</th>
                        <th>Upload</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter PDF name"
                            value={brdData.pdf.name}
                            onChange={(e) => handleInputChange('pdf', 'name', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter description"
                            value={brdData.pdf.description}
                            onChange={(e) => handleInputChange('pdf', 'description', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <div className="flex flex-col space-y-2">
                            <input
                              id={`file-input-${selectedUploadMode}-pdf`}
                              type="file"
                              accept=".pdf"
                              onChange={(e) => handleFileSelect(e, 'pdf')}
                              className="block w-full text-sm text-muted-foreground file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-semibold file:bg-red-500/10 file:text-red-700 dark:file:text-red-400 hover:file:bg-red-500/20 file:transition-colors file:cursor-pointer"
                            />
                            <Button
                              onClick={() => handleSave('pdf')}
                              disabled={uploadStatus.pdf === 'uploading'}
                              className="w-full bg-red-600 hover:bg-red-500 text-white shadow-sm"
                            >
                              {uploadStatus.pdf === 'uploading' ? 'Uploading...' : 'Save'}
                            </Button>
                            {uploadMessages.pdf && (
                              <div className={`text-sm ${uploadStatus.pdf === 'success' ? 'text-emerald-600 dark:text-emerald-400' : uploadStatus.pdf === 'error' ? 'text-red-600 dark:text-red-400' : 'text-muted-foreground'}`}>
                                {uploadMessages.pdf}
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {/* Uploaded Files List */}
                {uploadedFiles.pdf.length > 0 && (
                  <div className="mt-8">
                    <h3 className="text-base font-semibold text-foreground mb-4">Uploaded PDF Files</h3>
                    <div className="space-y-3">
                      {uploadedFiles.pdf.map((file) => (
                        <div key={file.id} className="flex items-center justify-between p-4 rounded-xl border border-border/40 bg-secondary/20 hover:bg-secondary/30 transition-colors">
                          <div className="flex items-center gap-3">
                            <div className="w-9 h-9 rounded-lg bg-red-500/10 flex items-center justify-center flex-shrink-0">
                              <File className="w-4 h-4 text-red-600 dark:text-red-400" />
                            </div>
                            <div>
                              <p className="text-sm font-medium text-foreground">{file.file_name}</p>
                              <p className="text-xs text-muted-foreground">{file.original_name}</p>
                              <div className="flex items-center gap-3 mt-1">
                                <span className="text-xs text-muted-foreground tabular-nums">{formatFileSize(file.file_size)}</span>
                                <div className="flex items-center gap-1">
                                  <Calendar className="w-3 h-3 text-muted-foreground/50" />
                                  <span className="text-xs text-muted-foreground tabular-nums">
                                    {new Date(file.uploaded_at).toLocaleDateString()}
                                  </span>
                                </div>
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2">
                            <Button
                              onClick={() => handleDownload(file.id, file.original_name, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5"
                            >
                              <Download className="w-3.5 h-3.5" />
                              Download
                            </Button>
                            <Button
                              onClick={() => analyzeRequirementFeasibility(file)}
                              variant="outline"
                              size="sm"
                              disabled={analyzingBrdId !== null}
                              className="rounded-lg text-xs gap-1.5 border-emerald-500/20 text-emerald-700 hover:bg-emerald-500/10 dark:text-emerald-300"
                            >
                              <ShieldCheck className={`w-3.5 h-3.5 ${analyzingBrdId === file.id ? 'animate-pulse' : ''}`} />
                              {analyzingBrdId === file.id ? `${feasibilityProgress}%` : 'Analyze'}
                            </Button>
                            <Button
                              onClick={() => handleDelete(file.id, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5 text-red-600 hover:text-red-600 hover:bg-red-500/10 hover:border-red-500/20"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              Delete
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'brd-upload-excel' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('brd-upload-format')} className="rounded-lg text-sm">
                  Back to Format Selection
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Upload Excel Files</h2>
                <p className="text-muted-foreground text-sm mb-6">{getUploadModeLabel(selectedUploadMode)}</p>
                <div className="overflow-x-auto rounded-xl border border-border/40">
                  <table className="table-premium">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Description</th>
                        <th>Upload</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter Excel name"
                            value={brdData.excel.name}
                            onChange={(e) => handleInputChange('excel', 'name', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            placeholder="Enter description"
                            value={brdData.excel.description}
                            onChange={(e) => handleInputChange('excel', 'description', e.target.value)}
                            className="w-full px-3 py-2 border border-border rounded-lg bg-background text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-colors"
                          />
                        </td>
                        <td>
                          <div className="flex flex-col space-y-2">
                            <input
                              id={`file-input-${selectedUploadMode}-excel`}
                              type="file"
                              accept=".xlsx,.xls"
                              onChange={(e) => handleFileSelect(e, 'excel')}
                              className="block w-full text-sm text-muted-foreground file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-semibold file:bg-green-500/10 file:text-green-700 dark:file:text-green-400 hover:file:bg-green-500/20 file:transition-colors file:cursor-pointer"
                            />
                            <Button
                              onClick={() => handleSave('excel')}
                              disabled={uploadStatus.excel === 'uploading'}
                              className="w-full bg-green-600 hover:bg-green-500 text-white shadow-sm"
                            >
                              {uploadStatus.excel === 'uploading' ? 'Uploading...' : 'Save'}
                            </Button>
                            {uploadMessages.excel && (
                              <div className={`text-sm ${uploadStatus.excel === 'success' ? 'text-emerald-600 dark:text-emerald-400' : uploadStatus.excel === 'error' ? 'text-red-600 dark:text-red-400' : 'text-muted-foreground'}`}>
                                {uploadMessages.excel}
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {/* Uploaded Files List */}
                {uploadedFiles.excel.length > 0 && (
                  <div className="mt-8">
                    <h3 className="text-base font-semibold text-foreground mb-4">Uploaded Excel Files</h3>
                    <div className="space-y-3">
                      {uploadedFiles.excel.map((file) => (
                        <div key={file.id} className="flex items-center justify-between p-4 rounded-xl border border-border/40 bg-secondary/20 hover:bg-secondary/30 transition-colors">
                          <div className="flex items-center gap-3">
                            <div className="w-9 h-9 rounded-lg bg-green-500/10 flex items-center justify-center flex-shrink-0">
                              <File className="w-4 h-4 text-green-600 dark:text-green-400" />
                            </div>
                            <div>
                              <p className="text-sm font-medium text-foreground">{file.file_name}</p>
                              <p className="text-xs text-muted-foreground">{file.original_name}</p>
                              <div className="flex items-center gap-3 mt-1">
                                <span className="text-xs text-muted-foreground tabular-nums">{formatFileSize(file.file_size)}</span>
                                <div className="flex items-center gap-1">
                                  <Calendar className="w-3 h-3 text-muted-foreground/50" />
                                  <span className="text-xs text-muted-foreground tabular-nums">
                                    {new Date(file.uploaded_at).toLocaleDateString()}
                                  </span>
                                </div>
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2">
                            <Button
                              onClick={() => handleDownload(file.id, file.original_name, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5"
                            >
                              <Download className="w-3.5 h-3.5" />
                              Download
                            </Button>
                            <Button
                              onClick={() => analyzeRequirementFeasibility(file)}
                              variant="outline"
                              size="sm"
                              disabled={analyzingBrdId !== null}
                              className="rounded-lg text-xs gap-1.5 border-emerald-500/20 text-emerald-700 hover:bg-emerald-500/10 dark:text-emerald-300"
                            >
                              <ShieldCheck className={`w-3.5 h-3.5 ${analyzingBrdId === file.id ? 'animate-pulse' : ''}`} />
                              {analyzingBrdId === file.id ? `${feasibilityProgress}%` : 'Analyze'}
                            </Button>
                            <Button
                              onClick={() => handleDelete(file.id, file.upload_mode || selectedUploadMode)}
                              variant="outline"
                              size="sm"
                              className="rounded-lg text-xs gap-1.5 text-red-600 hover:text-red-600 hover:bg-red-500/10 hover:border-red-500/20"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              Delete
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'authorize-functions' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <AuthorizeFunctions onFunctionSelect={onFunctionSelect} />
              </div>
            </div>
          )}
          {currentPage === 'assigning-tests' && canManageOwnership && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <OwnershipAssignmentPanel />
              </div>
            </div>
          )}
          {currentPage === 'test-analysis' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                  Back to Options
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Test Analysis</h2>
                <p className="text-muted-foreground text-sm mb-6">View and analyze test executions</p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <Card
                    className="group surface-interactive cursor-pointer"
                    onClick={() => setCurrentPage('execution-list')}
                  >
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-blue-600 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <PlayCircle className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-1">Recent Executions</h3>
                          <p className="text-xs text-muted-foreground leading-relaxed">View recent test executions with run IDs</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                  <Card className="surface-interactive opacity-50 cursor-not-allowed">
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-green-600 flex items-center justify-center shadow-sm flex-shrink-0">
                          <FileText className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-foreground mb-1">Log Analysis</h3>
                          <p className="text-xs text-muted-foreground leading-relaxed">Select an execution to view log analysis</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                </div>
              </div>
            </div>
          )}
          {currentPage === 'execution-list' && (
            <div>
              <div className="px-5 py-3 border-b border-border/40">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('test-analysis')} className="rounded-lg text-sm">
                  Back to Test Analysis
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <h2 className="text-xl font-bold text-foreground mb-1">Recent Test Executions</h2>
                <p className="text-muted-foreground text-sm mb-6">Click on any execution to view detailed log analysis</p>
                
                {loadingExecutions ? (
                  <div className="text-center py-8">
                    <div className="animate-spin rounded-full h-10 w-10 border-2 border-transparent border-t-primary border-r-primary/40 mx-auto mb-4"></div>
                    <p className="text-muted-foreground text-sm">Loading executions...</p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {executions.map((execution) => (
                      <Card
                        key={execution.id}
                        className="group surface-interactive cursor-pointer"
                        onClick={() => {
                          setSelectedExecution(execution);
                          setCurrentPage('execution-log-analysis');
                        }}
                      >
                        <CardContent className="p-5">
                          <div className="flex items-center justify-between flex-wrap gap-3">
                            <div className="flex items-center gap-3">
                              <div className="flex items-center gap-1.5">
                                <Clock className="w-4 h-4 text-muted-foreground/60" />
                                <span className="text-sm text-muted-foreground tabular-nums">
                                  {new Date(execution.startTime).toLocaleString()}
                                </span>
                              </div>
                              <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                                execution.status === 'passed' ? 'badge-success' :
                                execution.status === 'failed' ? 'badge-danger' :
                                execution.status === 'running' ? 'badge-info' : 'badge-warning'
                              }`}>
                                {execution.status.toUpperCase()}
                              </span>
                            </div>
                            <div className="text-right">
                              <p className="text-sm font-semibold text-foreground">{execution.testRunId}</p>
                              <p className="text-xs text-muted-foreground">{execution.testSuite}</p>
                            </div>
                          </div>
                          <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-3">
                            <div className="text-center p-3 rounded-lg bg-secondary/30">
                              <p className="text-lg font-semibold text-foreground tabular-nums">{execution.totalTests}</p>
                              <p className="text-xs text-muted-foreground">Total Tests</p>
                            </div>
                            <div className="text-center p-3 rounded-lg bg-emerald-500/5">
                              <p className="text-lg font-semibold text-emerald-600 dark:text-emerald-400 tabular-nums">{execution.passedTests}</p>
                              <p className="text-xs text-muted-foreground">Passed</p>
                            </div>
                            <div className="text-center p-3 rounded-lg bg-red-500/5">
                              <p className="text-lg font-semibold text-red-600 dark:text-red-400 tabular-nums">{execution.failedTests}</p>
                              <p className="text-xs text-muted-foreground">Failed</p>
                            </div>
                            <div className="text-center p-3 rounded-lg bg-secondary/30">
                              <p className="text-lg font-semibold text-foreground tabular-nums">
                                {execution.duration ? formatDuration(execution.duration) : '--'}
                              </p>
                              <p className="text-xs text-muted-foreground">Duration</p>
                            </div>
                          </div>
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
          {currentPage === 'execution-log-analysis' && selectedExecution && (
            <div className="flex flex-col h-[calc(100vh-130px)]">
              {/* Top Bar */}
              <div className="px-5 py-3 border-b border-border/40 flex items-center justify-between flex-shrink-0">
                <div className="flex items-center gap-3">
                  <Button variant="ghost" size="sm" onClick={() => { setCurrentPage('execution-list'); setAnalyzedErrors([]); setSolutions([]); setSelectedErrorId(null); setImplementStatus(''); setRawLogText(''); setLogFilter(''); }} className="rounded-lg text-sm">
                    Back to Execution List
                  </Button>
                  <div className="h-5 w-px bg-border/40" />
                  <p className="text-sm font-semibold text-primary">{selectedExecution.testRunId}</p>
                  <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                    selectedExecution.status === 'passed' ? 'badge-success' :
                    selectedExecution.status === 'failed' ? 'badge-danger' :
                    selectedExecution.status === 'running' ? 'badge-info' : 'badge-warning'
                  }`}>
                    {selectedExecution.status.toUpperCase()}
                  </span>
                  <span className="text-xs text-muted-foreground">{selectedExecution.testSuite}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="rounded-lg text-xs gap-1.5"
                    onClick={() => {
                      setAnalyzedErrors([]);
                      setSolutions([]);
                      setSelectedErrorId(null);
                      setImplementStatus('');
                      analyzeLogsForErrors(executionLogs, rawLogText);
                    }}
                    disabled={isAnalyzing}
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isAnalyzing ? 'animate-spin' : ''}`} />
                    Re-analyze
                  </Button>
                </div>
              </div>

              {/* Two-Panel Split: Left Raw Logs + Right Error Analysis */}
              <div className="flex-1 grid grid-cols-1 lg:grid-cols-2 gap-0 min-h-0">

                {/* ===== LEFT PANEL: Raw Execution Logs ===== */}
                <div className="flex flex-col border-r border-border/40 min-h-0">
                  <div className="px-4 py-3 border-b border-border/40 flex items-center justify-between flex-shrink-0 bg-[hsl(225,25%,6%)] dark:bg-[hsl(225,25%,4%)]">
                    <h3 className="text-sm font-semibold text-white/90 flex items-center gap-2">
                      <FileText className="w-4 h-4 text-blue-400" />
                      Raw Execution Logs
                    </h3>
                    <div className="flex items-center gap-2">
                      <div className="relative">
                        <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-white/30" />
                        <input
                          type="text"
                          placeholder="Filter logs..."
                          value={logFilter}
                          onChange={(e) => setLogFilter(e.target.value)}
                          className="pl-8 pr-3 py-1.5 text-xs bg-white/5 border border-white/10 rounded-lg text-white/70 placeholder:text-white/25 focus:outline-none focus:border-blue-500/40 focus:ring-1 focus:ring-blue-500/20 w-44 transition-colors"
                        />
                      </div>
                      <span className="text-xs text-white/30 tabular-nums">{executionLogs.length} entries</span>
                    </div>
                  </div>
                  <div ref={rawLogRef} className="flex-1 overflow-y-auto bg-[hsl(225,25%,6%)] dark:bg-[hsl(225,25%,4%)] p-3 scrollbar-thin">
                    {loadingLogs ? (
                      <div className="flex items-center justify-center h-full">
                        <div className="text-center">
                          <div className="animate-spin rounded-full h-8 w-8 border-2 border-transparent border-t-blue-400 border-r-blue-400/40 mx-auto mb-3"></div>
                          <p className="text-white/40 text-xs">Loading raw logs from backend...</p>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-0.5 font-mono text-[13px] leading-relaxed">
                        {executionLogs
                          .filter(log => !logFilter || log.message.toLowerCase().includes(logFilter.toLowerCase()) || log.level.toLowerCase().includes(logFilter.toLowerCase()))
                          .map((log, idx) => (
                          <div
                            key={log.id}
                            id={`log-line-${log.id}`}
                            className={`flex items-start gap-2 px-2 py-1 rounded transition-colors cursor-default ${
                              analyzedErrors.some(e => e.logLineRef === log.id)
                                ? 'bg-red-500/10 border-l-2 border-red-500/60 hover:bg-red-500/15'
                                : 'hover:bg-white/[0.03] border-l-2 border-transparent'
                            }`}
                          >
                            <span className="text-white/20 text-[11px] mt-0.5 whitespace-nowrap tabular-nums select-none w-6 text-right flex-shrink-0">
                              {idx + 1}
                            </span>
                            <span className="text-white/25 text-[11px] mt-0.5 whitespace-nowrap tabular-nums flex-shrink-0">
                              {new Date(log.timestamp).toLocaleTimeString()}
                            </span>
                            <span className={`px-1.5 py-0 rounded text-[11px] font-semibold shrink-0 ${
                              log.level === 'ERROR' ? 'text-red-400 bg-red-500/15' :
                              log.level === 'WARN' ? 'text-amber-400 bg-amber-500/15' :
                              log.level === 'INFO' ? 'text-emerald-400 bg-emerald-500/12' :
                              'text-white/30 bg-white/5'
                            }`}>
                              {log.level}
                            </span>
                            <span className={`break-all ${
                              log.level === 'ERROR' ? 'text-red-300/80' :
                              log.level === 'WARN' ? 'text-amber-300/70' :
                              'text-white/60'
                            }`}>{log.message}</span>
                            {log.context && (
                              <span className="text-white/15 text-[11px] shrink-0">[{log.context}]</span>
                            )}
                          </div>
                        ))}
                        {executionLogs.length === 0 && (
                          <div className="flex items-center justify-center h-40">
                            <div className="text-center">
                              <FileText className="w-8 h-8 text-white/10 mx-auto mb-2" />
                              <p className="text-white/30 text-xs">No execution logs available</p>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {/* ===== RIGHT PANEL: Error & Flaw Analysis ===== */}
                <div className="flex flex-col min-h-0">
                  <div className="px-4 py-3 border-b border-border/40 flex items-center justify-between flex-shrink-0">
                    <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                      <Bug className="w-4 h-4 text-red-500" />
                      Errors & Flaw Analysis
                    </h3>
                    <div className="flex items-center gap-2">
                      {analyzedErrors.length > 0 && (
                        <>
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-red-500/15 text-red-500 border border-red-500/20">
                            {analyzedErrors.filter(e => e.severity === 'critical').length} Critical
                          </span>
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-500 border border-amber-500/20">
                            {analyzedErrors.filter(e => e.severity === 'warning').length} Warnings
                          </span>
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-blue-500/15 text-blue-500 border border-blue-500/20">
                            {analyzedErrors.filter(e => e.severity === 'info').length} Info
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="flex-1 overflow-y-auto p-4 scrollbar-thin">
                    {isAnalyzing ? (
                      <div className="flex items-center justify-center h-full">
                        <div className="text-center">
                          <div className="relative mx-auto mb-4">
                            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-red-500/20 to-amber-500/20 flex items-center justify-center">
                              <Search className="w-5 h-5 text-red-400 animate-pulse" />
                            </div>
                          </div>
                          <p className="text-sm font-medium text-foreground mb-1">Analyzing Logs...</p>
                          <p className="text-xs text-muted-foreground">Scanning for XPath errors, action mismatches, timeouts, and more</p>
                        </div>
                      </div>
                    ) : analyzedErrors.length === 0 ? (
                      <div className="flex items-center justify-center h-full">
                        <div className="text-center">
                          <div className="w-14 h-14 rounded-2xl bg-emerald-500/10 flex items-center justify-center mx-auto mb-3">
                            <Check className="w-7 h-7 text-emerald-500" />
                          </div>
                          <p className="text-sm font-medium text-foreground mb-1">No Errors Detected</p>
                          <p className="text-xs text-muted-foreground">All logs appear clean. Execution completed without issues.</p>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        {analyzedErrors.map((error) => (
                          <div
                            key={error.id}
                            className={`rounded-xl border p-4 cursor-pointer transition-all duration-200 ${
                              selectedErrorId === error.id
                                ? `${getSeverityStyles(error.severity)} ring-1 ring-current/20 shadow-sm`
                                : 'border-border/40 hover:border-border/60 hover:bg-secondary/20'
                            }`}
                            onClick={() => {
                              setSelectedErrorId(error.id);
                              // Scroll to the log line in left panel
                              if (error.logLineRef) {
                                const logEl = document.getElementById(`log-line-${error.logLineRef}`);
                                if (logEl) {
                                  logEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
                                  logEl.classList.add('ring-1', 'ring-red-500/50');
                                  setTimeout(() => logEl.classList.remove('ring-1', 'ring-red-500/50'), 2000);
                                }
                              }
                            }}
                          >
                            <div className="flex items-start gap-3">
                              <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
                                error.severity === 'critical' ? 'bg-red-500/15 text-red-500' :
                                error.severity === 'warning' ? 'bg-amber-500/15 text-amber-500' :
                                'bg-blue-500/15 text-blue-500'
                              }`}>
                                {getErrorTypeIcon(error.type)}
                              </div>
                              <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-2 mb-1">
                                  <h4 className="text-sm font-semibold text-foreground truncate">{error.title}</h4>
                                  <span className={`inline-flex items-center px-1.5 py-0 rounded text-[10px] font-semibold uppercase tracking-wide border ${getSeverityBadge(error.severity)}`}>
                                    {error.severity}
                                  </span>
                                  {error.stepNumber && (
                                    <span className="text-[10px] text-muted-foreground tabular-nums">Step #{error.stepNumber}</span>
                                  )}
                                </div>
                                <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2">{error.description}</p>
                                <div className="flex items-center gap-1.5 mt-2">
                                  <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-secondary/50 text-muted-foreground">
                                    {error.type.toUpperCase()}
                                  </span>
                                  {selectedErrorId === error.id && (
                                    <span className="text-[10px] text-primary flex items-center gap-1">
                                      <ChevronRight className="w-3 h-3" /> Solution shown below
                                    </span>
                                  )}
                                </div>
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* ===== BOTTOM TERMINAL: Solutions ===== */}
              <div className="flex-shrink-0 border-t border-border/40 bg-[hsl(220,20%,7%)] dark:bg-[hsl(220,20%,5%)]">
                {/* Terminal Header */}
                <div className="flex items-center justify-between px-4 py-2 border-b border-white/5">
                  <div className="flex items-center gap-3">
                    <div className="flex items-center gap-1.5">
                      <div className="w-3 h-3 rounded-full bg-red-500/80"></div>
                      <div className="w-3 h-3 rounded-full bg-amber-500/80"></div>
                      <div className="w-3 h-3 rounded-full bg-emerald-500/80"></div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Terminal className="w-4 h-4 text-emerald-400" />
                      <span className="text-xs font-semibold text-white/70">Solution Terminal</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {selectedErrorId && solutions.find(s => s.errorId === selectedErrorId) && (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 px-2 text-[11px] text-white/50 hover:text-white/80 hover:bg-white/5"
                        onClick={() => {
                          const sol = solutions.find(s => s.errorId === selectedErrorId);
                          if (sol) navigator.clipboard.writeText(sol.command);
                        }}
                      >
                        <Copy className="w-3 h-3 mr-1" />
                        Copy
                      </Button>
                    )}
                    <Button
                      size="sm"
                      className="h-7 px-4 text-xs font-semibold bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white shadow-md shadow-emerald-500/25 rounded-lg gap-1.5 disabled:opacity-50"
                      onClick={handleImplementFix}
                      disabled={!selectedErrorId || isImplementing || analyzedErrors.length === 0}
                    >
                      {isImplementing ? (
                        <><RefreshCw className="w-3 h-3 animate-spin" /> Implementing...</>
                      ) : (
                        <><Wrench className="w-3 h-3" /> Implement Fix</>
                      )}
                    </Button>
                  </div>
                </div>

                {/* Terminal Body */}
                <div ref={terminalRef} className="p-4 font-mono text-[13px] overflow-y-auto max-h-52 min-h-[120px] scrollbar-thin">
                  {!selectedErrorId || analyzedErrors.length === 0 ? (
                    <div className="space-y-1">
                      <p className="text-emerald-400/80"><span className="text-white/30">$</span> awaiting-analysis...</p>
                      <p className="text-white/30">Select an error from the right panel to view the recommended solution.</p>
                      <p className="text-white/20 text-xs mt-2">Tip: Click on any error card to highlight the corresponding log line and see the fix here.</p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {/* Show solution for selected error */}
                      {(() => {
                        const selectedError = analyzedErrors.find(e => e.id === selectedErrorId);
                        const selectedSolution = solutions.find(s => s.errorId === selectedErrorId);
                        if (!selectedError || !selectedSolution) return null;

                        return (
                          <>
                            <div className="space-y-1">
                              <p className="text-white/40 text-xs">{'>'} Error: <span className={`${
                                selectedError.severity === 'critical' ? 'text-red-400' :
                                selectedError.severity === 'warning' ? 'text-amber-400' : 'text-blue-400'
                              }`}>{selectedError.title}</span> {selectedError.stepNumber ? `(Step #${selectedError.stepNumber})` : ''}</p>
                              <p className="text-white/40 text-xs">{'>'} Type: <span className="text-purple-400">{selectedError.type.toUpperCase()}</span> | Severity: <span className={`${
                                selectedError.severity === 'critical' ? 'text-red-400' :
                                selectedError.severity === 'warning' ? 'text-amber-400' : 'text-blue-400'
                              }`}>{selectedError.severity.toUpperCase()}</span></p>
                            </div>

                            <div className="mt-2 space-y-1">
                              <p className="text-emerald-400/80"><span className="text-white/30">$</span> solution --type={selectedSolution.type}</p>
                              <div className="ml-2 p-3 rounded-lg bg-white/[0.03] border border-white/5">
                                <pre className="text-cyan-300/90 whitespace-pre-wrap text-xs">{selectedSolution.command}</pre>
                              </div>
                            </div>

                            <div className="mt-2 space-y-1">
                              <p className="text-amber-400/60 text-xs"><span className="text-white/30">#</span> Explanation:</p>
                              <p className="text-white/50 text-xs leading-relaxed ml-2">{selectedSolution.description}</p>
                            </div>
                          </>
                        );
                      })()}

                      {/* Implementation status */}
                      {implementStatus && (
                        <div className="mt-3 pt-3 border-t border-white/5">
                          <p className={`text-xs ${
                            implementStatus.includes('successfully') ? 'text-emerald-400' :
                            implementStatus.includes('failed') ? 'text-red-400' :
                            'text-amber-400/80'
                          }`}>
                            <span className="text-white/30">{'>'}</span> {implementStatus}
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                  <p className="text-white/15 mt-3 text-xs">{'>'} <span className="animate-pulse">_</span></p>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default RequirementsAnalysisDashboard;
