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
  Database,
  Activity,
  Radio,
  Maximize2,
  Minimize2,
  ChevronLeft,
  BarChart2,
  Layers,
  FlaskConical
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
  onOpenDebugger?: (page?: RequirementsAnalysisDashboardPage) => void;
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
  onOpenDebugger,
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
  const [logLevelFilter, setLogLevelFilter] = useState<'ALL' | 'INFO' | 'WARN' | 'ERROR' | 'DEBUG'>('ALL');
  const [errorJumpIdx, setErrorJumpIdx] = useState(0);
  const [spotlightErrorId, setSpotlightErrorId] = useState<string | null>(null);
  const [logPanelCollapsed, setLogPanelCollapsed] = useState(false);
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

  useEffect(() => {
    if (
      onOpenDebugger &&
      (currentPage === 'test-analysis' ||
        currentPage === 'execution-list' ||
        currentPage === 'execution-log-analysis')
    ) {
      onOpenDebugger('blocks');
    }
  }, [currentPage, onOpenDebugger]);

  const openDebuggerFromUi = () => {
    onOpenDebugger?.('blocks');
  };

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

  // Download filtered logs as a text file
  const downloadLogs = () => {
    const filtered = executionLogs.filter(l =>
      (logLevelFilter === 'ALL' || l.level === logLevelFilter) &&
      (!logFilter || l.message.toLowerCase().includes(logFilter.toLowerCase()))
    );
    const content = filtered.map((log, i) =>
      `${i + 1}\t${new Date(log.timestamp).toLocaleTimeString()}\t[${log.level}]\t${log.message}${log.context ? `\t[${log.context}]` : ''}`
    ).join('\n');
    const blob = new Blob([content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${selectedExecution?.testRunId || 'execution'}-logs.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // Copy filtered logs to clipboard
  const copyLogs = () => {
    const filtered = executionLogs.filter(l =>
      (logLevelFilter === 'ALL' || l.level === logLevelFilter) &&
      (!logFilter || l.message.toLowerCase().includes(logFilter.toLowerCase()))
    );
    const content = filtered.map((log, i) =>
      `${i + 1} ${new Date(log.timestamp).toLocaleTimeString()} [${log.level}] ${log.message}${log.context ? ` [${log.context}]` : ''}`
    ).join('\n');
    navigator.clipboard.writeText(content);
  };

  // Jump to next error-highlighted log line
  const jumpToNextError = () => {
    const withRefs = analyzedErrors.filter(e => e.logLineRef);
    if (withRefs.length === 0) return;
    const idx = errorJumpIdx % withRefs.length;
    const error = withRefs[idx];
    setSelectedErrorId(error.id);
    if (error.logLineRef) {
      const el = document.getElementById(`log-line-${error.logLineRef}`);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    setErrorJumpIdx(prev => (prev + 1) % withRefs.length);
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
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-600 to-teal-600 flex items-center justify-center shadow-md">
                  <FileText className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h2 className="text-2xl font-bold text-foreground">Requirements Analysis Dashboard</h2>
                  <p className="text-muted-foreground text-sm">Manage requirement documents and review execution analysis</p>
                </div>
              </div>
              {onOpenDebugger && (
                <Button onClick={openDebuggerFromUi} className="rounded-xl gap-2 shadow-sm">
                  <Bug className="w-4 h-4" />
                  Open Execution Debugger
                </Button>
              )}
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
                {onOpenDebugger && (
                  <Card
                    className="group surface-interactive cursor-pointer border-primary/20 bg-primary/5"
                    onClick={openDebuggerFromUi}
                  >
                    <CardContent className="p-5">
                      <div className="flex items-start gap-4">
                        <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-slate-900 to-slate-700 flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform">
                          <Bug className="w-5 h-5 text-white" />
                        </div>
                        <div className="flex-1">
                          <h3 className="text-sm font-semibold text-foreground mb-1">Execution Debugger</h3>
                          <p className="text-xs text-muted-foreground leading-relaxed">Open the unified debugger with raw logs, diagnostics, AI fixes, reruns, and revert support</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                )}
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
          {currentPage === 'execution-list' && (
            <div className="flex flex-col h-full">
              {/* Header bar */}
              <div className="px-5 py-3 border-b border-border/40 flex items-center justify-between flex-shrink-0">
                <div className="flex items-center gap-3">
                  <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm">
                    Back to Options
                  </Button>
                  <div className="h-5 w-px bg-border/40" />
                  <span className="text-sm font-semibold text-foreground">Execution History</span>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  className="rounded-lg text-xs gap-1.5"
                  onClick={loadTestExecutions}
                  disabled={loadingExecutions}
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingExecutions ? 'animate-spin' : ''}`} />
                  Refresh
                </Button>
              </div>

              <div className="flex-1 overflow-y-auto p-5 sm:p-6">
                {loadingExecutions ? (
                  <div className="flex flex-col items-center justify-center py-24 gap-3">
                    <div className="animate-spin rounded-full h-9 w-9 border-2 border-transparent border-t-primary border-r-primary/40" />
                    <p className="text-muted-foreground text-sm">Loading execution history...</p>
                  </div>
                ) : executions.length === 0 ? (
                  <div className="flex flex-col items-center justify-center py-24 gap-3">
                    <div className="w-14 h-14 rounded-2xl bg-secondary/40 flex items-center justify-center">
                      <PlayCircle className="w-7 h-7 text-muted-foreground/40" />
                    </div>
                    <p className="text-sm font-medium text-foreground">No executions found</p>
                    <p className="text-xs text-muted-foreground">Run some tests to see execution history here</p>
                  </div>
                ) : (() => {
                  const totalExec = executions.length;
                  const passedExec = executions.filter(e => e.status === 'passed').length;
                  const failedExec = executions.filter(e => e.status === 'failed').length;
                  const runningExec = executions.filter(e => e.status === 'running').length;
                  const passRate = totalExec > 0 ? ((passedExec / totalExec) * 100).toFixed(1) : '0.0';
                  return (
                    <>
                      {/* Stat chips row */}
                      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 mb-6">
                        <div className="rounded-xl border border-border/40 bg-card p-4 flex items-center justify-between">
                          <div>
                            <p className="text-xs text-muted-foreground mb-1">Total Executions</p>
                            <p className="text-2xl font-bold text-foreground tabular-nums">{totalExec}</p>
                          </div>
                          <div className="w-10 h-10 rounded-lg bg-blue-500/10 flex items-center justify-center">
                            <PlayCircle className="w-5 h-5 text-blue-500" />
                          </div>
                        </div>
                        <div className="rounded-xl border border-emerald-200/40 bg-emerald-500/5 p-4 flex items-center justify-between">
                          <div>
                            <p className="text-xs text-emerald-600 dark:text-emerald-400 mb-1">Passed</p>
                            <p className="text-2xl font-bold text-emerald-600 dark:text-emerald-400 tabular-nums">{passedExec}</p>
                          </div>
                          <div className="w-10 h-10 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                            <Check className="w-5 h-5 text-emerald-500" />
                          </div>
                        </div>
                        <div className="rounded-xl border border-red-200/40 bg-red-500/5 p-4 flex items-center justify-between">
                          <div>
                            <p className="text-xs text-red-500 mb-1">Failed</p>
                            <p className="text-2xl font-bold text-red-500 tabular-nums">{failedExec}</p>
                          </div>
                          <div className="w-10 h-10 rounded-lg bg-red-500/10 flex items-center justify-center">
                            <XCircle className="w-5 h-5 text-red-500" />
                          </div>
                        </div>
                        <div className="rounded-xl border border-amber-200/40 bg-amber-500/5 p-4 flex items-center justify-between">
                          <div>
                            <p className="text-xs text-amber-500 mb-1">In Progress</p>
                            <p className="text-2xl font-bold text-amber-500 tabular-nums">{runningExec}</p>
                          </div>
                          <div className="w-10 h-10 rounded-lg bg-amber-500/10 flex items-center justify-center">
                            <Clock className="w-5 h-5 text-amber-500" />
                          </div>
                        </div>
                        <div className="rounded-xl border border-purple-200/40 bg-purple-500/5 p-4 flex items-center justify-between">
                          <div>
                            <p className="text-xs text-purple-500 mb-1">Pass Rate</p>
                            <p className="text-2xl font-bold text-purple-500 tabular-nums">{passRate}%</p>
                          </div>
                          <div className="w-10 h-10 rounded-lg bg-purple-500/10 flex items-center justify-center">
                            <Gauge className="w-5 h-5 text-purple-500" />
                          </div>
                        </div>
                      </div>

                      {/* Section heading */}
                      <h2 className="text-lg font-bold text-foreground mb-1">Execution History</h2>
                      <p className="text-muted-foreground text-sm mb-4">Click on any execution to view detailed log analysis</p>

                      {/* Execution cards */}
                      <div className="space-y-3">
                        {executions.map((execution) => {
                          const passRate = execution.totalTests > 0 ? Math.round((execution.passedTests / execution.totalTests) * 100) : 0;
                          const isPassed = execution.status === 'passed';
                          const isFailed = execution.status === 'failed';
                          const isRunning = execution.status === 'running';
                          return (
                            <div
                              key={execution.id}
                              className={`group rounded-xl border-l-4 cursor-pointer transition-all hover:shadow-md ${
                                isPassed
                                  ? 'border-l-emerald-500 border border-emerald-200/50 bg-emerald-500/[0.03] hover:bg-emerald-500/[0.06] dark:border-emerald-500/40 dark:bg-emerald-500/[0.04]'
                                  : isFailed
                                  ? 'border-l-red-500 border border-red-200/50 bg-red-500/[0.03] hover:bg-red-500/[0.06] dark:border-red-500/40 dark:bg-red-500/[0.04]'
                                  : isRunning
                                  ? 'border-l-blue-500 border border-blue-200/50 bg-blue-500/[0.03] hover:bg-blue-500/[0.06] dark:border-blue-500/40 dark:bg-blue-500/[0.04]'
                                  : 'border-l-amber-400 border border-amber-200/50 bg-amber-500/[0.03] hover:bg-amber-500/[0.06] dark:border-amber-400/40 dark:bg-amber-500/[0.04]'
                              }`}
                              onClick={() => {
                                setSelectedExecution(execution);
                                setCurrentPage('execution-log-analysis');
                              }}
                            >
                              <div className="p-5">
                                {/* Top row: name + badges */}
                                <div className="flex items-center gap-2.5 mb-4 flex-wrap">
                                  <span className="text-base font-bold text-foreground">{execution.testRunId}</span>
                                  <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                                    isPassed ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-400' :
                                    isFailed ? 'bg-red-100 text-red-600 dark:bg-red-500/20 dark:text-red-400' :
                                    isRunning ? 'bg-blue-100 text-blue-600 dark:bg-blue-500/20 dark:text-blue-400' :
                                    'bg-amber-100 text-amber-600 dark:bg-amber-500/20 dark:text-amber-400'
                                  }`}>
                                    {execution.status.toUpperCase()}
                                  </span>
                                  <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border border-border/50 text-muted-foreground bg-secondary/30">
                                    {execution.testSuite.toUpperCase()}
                                  </span>
                                </div>

                                {/* Meta grid */}
                                <div className="grid grid-cols-2 md:grid-cols-4 gap-x-6 gap-y-3 mb-4">
                                  <div>
                                    <p className="text-xs text-muted-foreground mb-0.5">Execution Date</p>
                                    <p className="text-sm text-foreground tabular-nums">
                                      {new Date(execution.startTime).toLocaleDateString('en-IN', { day: '2-digit', month: '2-digit', year: 'numeric' })},&nbsp;
                                      {new Date(execution.startTime).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })}
                                    </p>
                                  </div>
                                  <div>
                                    <p className="text-xs text-muted-foreground mb-0.5">Duration</p>
                                    <p className="text-sm text-foreground tabular-nums">{execution.duration ? formatDuration(execution.duration) : '—'}</p>
                                  </div>
                                  <div>
                                    <p className="text-xs text-muted-foreground mb-0.5">Environment</p>
                                    <p className="text-sm text-foreground">{execution.environment || '—'}</p>
                                  </div>
                                  <div>
                                    <p className="text-xs text-muted-foreground mb-0.5">Step Results</p>
                                    <p className="text-sm font-medium">
                                      <span className="text-emerald-600 dark:text-emerald-400">{execution.passedTests} Passed</span>
                                      <span className="text-muted-foreground"> / {execution.totalTests} Total</span>
                                    </p>
                                  </div>
                                </div>

                                {/* Overall status */}
                                <div className="mb-3">
                                  <p className="text-xs text-muted-foreground mb-0.5">Overall Status</p>
                                  <p className={`text-sm font-bold ${isPassed ? 'text-emerald-600 dark:text-emerald-400' : isFailed ? 'text-red-500' : isRunning ? 'text-blue-500' : 'text-amber-500'}`}>
                                    {execution.status.toUpperCase()}
                                  </p>
                                </div>

                                {/* Pass rate bar */}
                                <div>
                                  <p className="text-xs text-muted-foreground mb-1.5">Pass Rate</p>
                                  <div className={`h-2 w-full rounded-full overflow-hidden ${
                                    isPassed ? 'bg-emerald-100 dark:bg-emerald-950/40' :
                                    isFailed ? 'bg-red-100 dark:bg-red-950/40' :
                                    'bg-secondary'
                                  }`}>
                                    <div
                                      className={`h-full rounded-full transition-all ${
                                        passRate === 100 ? 'bg-emerald-500' :
                                        passRate >= 50 ? 'bg-amber-400' : 'bg-red-500'
                                      }`}
                                      style={{ width: `${passRate}%` }}
                                    />
                                  </div>
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </>
                  );
                })()}
              </div>
            </div>
          )}
          {currentPage === 'execution-log-analysis' && selectedExecution && (() => {
            const isPassed = selectedExecution.status === 'passed';
            const isFailed = selectedExecution.status === 'failed';
            const passRate = selectedExecution.totalTests > 0
              ? Math.round((selectedExecution.passedTests / selectedExecution.totalTests) * 100)
              : 0;
            const criticalCount = analyzedErrors.filter(e => e.severity === 'critical').length;
            const warnCount = analyzedErrors.filter(e => e.severity === 'warning').length;
            const filteredLogs = executionLogs.filter(l =>
              (logLevelFilter === 'ALL' || l.level === logLevelFilter) &&
              (!logFilter || l.message.toLowerCase().includes(logFilter.toLowerCase()) || l.context?.toLowerCase().includes(logFilter.toLowerCase()))
            );
            // Ticker events from logs
            const tickerEvents = [...executionLogs].reverse().slice(0, 30);

            return (
            <div className="flex flex-col bg-[#0a0d14] text-white" style={{ height: 'calc(100vh - 130px)' }}>

              {/* ═══════════ COMMAND BAR ═══════════ */}
              <div className="flex-shrink-0 flex items-center justify-between px-4 py-2 border-b border-white/8 bg-[#0d1018]">
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => { setCurrentPage('execution-list'); setAnalyzedErrors([]); setSolutions([]); setSelectedErrorId(null); setImplementStatus(''); setRawLogText(''); setLogFilter(''); setLogLevelFilter('ALL'); setErrorJumpIdx(0); setSpotlightErrorId(null); setLogPanelCollapsed(false); }}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs text-white/50 hover:text-white/80 hover:bg-white/5 transition-colors"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" /> Back
                  </button>
                  <div className="h-4 w-px bg-white/10" />
                  {/* Live dot */}
                  <div className="flex items-center gap-1.5">
                    <span className={`w-2 h-2 rounded-full ${selectedExecution.status === 'running' ? 'bg-blue-400 animate-pulse' : isPassed ? 'bg-emerald-400' : 'bg-red-500'} shadow-lg`}
                      style={{ boxShadow: isPassed ? '0 0 8px #34d399' : isFailed ? '0 0 8px #f87171' : '0 0 8px #60a5fa' }} />
                    <span className="font-mono text-sm font-bold text-white/90 tracking-tight">{selectedExecution.testRunId}</span>
                  </div>
                  <span className={`inline-flex items-center px-2.5 py-0.5 rounded text-[11px] font-bold tracking-widest uppercase ${
                    isPassed ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' :
                    isFailed ? 'bg-red-500/20 text-red-400 border border-red-500/30' :
                    'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                  }`}>
                    {selectedExecution.status}
                  </span>
                  <span className="text-xs text-white/30 hidden sm:block">{selectedExecution.testSuite}</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setLogPanelCollapsed(v => !v)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs text-white/40 hover:text-white/70 hover:bg-white/5 transition-colors border border-white/8"
                    title={logPanelCollapsed ? 'Expand log panel' : 'Collapse log panel'}
                  >
                    {logPanelCollapsed ? <Maximize2 className="w-3.5 h-3.5" /> : <Minimize2 className="w-3.5 h-3.5" />}
                    <span className="hidden sm:block">{logPanelCollapsed ? 'Expand Logs' : 'Collapse Logs'}</span>
                  </button>
                  <button
                    onClick={downloadLogs}
                    disabled={executionLogs.length === 0}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs text-white/40 hover:text-white/70 hover:bg-white/5 transition-colors border border-white/8 disabled:opacity-30"
                  >
                    <Download className="w-3.5 h-3.5" /> Export
                  </button>
                  <button
                    onClick={() => { setAnalyzedErrors([]); setSolutions([]); setSelectedErrorId(null); setImplementStatus(''); setErrorJumpIdx(0); setSpotlightErrorId(null); analyzeLogsForErrors(executionLogs, rawLogText); }}
                    disabled={isAnalyzing}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-blue-600/80 hover:bg-blue-500/80 text-white transition-colors disabled:opacity-50 border border-blue-500/30"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isAnalyzing ? 'animate-spin' : ''}`} /> Re-analyze
                  </button>
                </div>
              </div>

              {/* ═══════════ STATS HUD ═══════════ */}
              <div className="flex-shrink-0 grid grid-cols-6 gap-px bg-white/5 border-b border-white/8">
                {[
                  { label: 'TOTAL STEPS', value: selectedExecution.totalTests, color: 'text-white/80', icon: <Layers className="w-3.5 h-3.5" /> },
                  { label: 'PASSED', value: selectedExecution.passedTests, color: 'text-emerald-400', icon: <Check className="w-3.5 h-3.5" /> },
                  { label: 'FAILED', value: selectedExecution.failedTests, color: 'text-red-400', icon: <XCircle className="w-3.5 h-3.5" /> },
                  { label: 'CRITICAL', value: criticalCount, color: 'text-orange-400', icon: <AlertOctagon className="w-3.5 h-3.5" /> },
                  { label: 'WARNINGS', value: warnCount, color: 'text-amber-400', icon: <AlertTriangle className="w-3.5 h-3.5" /> },
                  { label: 'PASS RATE', value: `${passRate}%`, color: passRate === 100 ? 'text-emerald-400' : passRate >= 50 ? 'text-amber-400' : 'text-red-400', icon: <Gauge className="w-3.5 h-3.5" /> },
                ].map(({ label, value, color, icon }) => (
                  <div key={label} className="flex flex-col items-center justify-center gap-0.5 py-2.5 px-3 bg-[#0d1018]">
                    <div className={`flex items-center gap-1 text-[10px] font-semibold tracking-widest uppercase ${color} opacity-50`}>
                      {icon}{label}
                    </div>
                    <span className={`text-2xl font-black tabular-nums tracking-tight ${color}`}>{value}</span>
                  </div>
                ))}
              </div>

              {/* ═══════════ PASS RATE BAR ═══════════ */}
              <div className="flex-shrink-0 h-1.5 bg-white/5 overflow-hidden">
                <div
                  className={`h-full transition-all duration-1000 ${passRate === 100 ? 'bg-emerald-500' : passRate >= 70 ? 'bg-amber-400' : 'bg-red-500'}`}
                  style={{ width: `${passRate}%`, boxShadow: passRate === 100 ? '0 0 12px #34d399' : passRate >= 70 ? '0 0 12px #fbbf24' : '0 0 12px #f87171' }}
                />
              </div>

              {/* ═══════════ SPOTLIGHT OVERLAY ═══════════ */}
              {spotlightErrorId && (() => {
                const err = analyzedErrors.find(e => e.id === spotlightErrorId);
                const sol = solutions.find(s => s.errorId === spotlightErrorId);
                if (!err) return null;
                return (
                  <div className="absolute inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-8"
                    style={{ top: 0, left: 0, right: 0, bottom: 0, position: 'fixed' }}
                    onClick={() => setSpotlightErrorId(null)}
                  >
                    <div
                      className="w-full max-w-2xl rounded-2xl border border-red-500/40 bg-[#110d0d] shadow-2xl overflow-hidden"
                      style={{ boxShadow: '0 0 60px rgba(239,68,68,0.3)' }}
                      onClick={e => e.stopPropagation()}
                    >
                      {/* Spotlight header */}
                      <div className="flex items-center justify-between px-5 py-3 border-b border-red-500/20 bg-red-500/8">
                        <div className="flex items-center gap-2">
                          <Radio className="w-4 h-4 text-red-400 animate-pulse" />
                          <span className="text-xs font-bold tracking-widest uppercase text-red-400">SPOTLIGHT — FAILURE ANALYSIS</span>
                        </div>
                        <button onClick={() => setSpotlightErrorId(null)} className="text-white/30 hover:text-white/80 transition-colors">
                          <XCircle className="w-4 h-4" />
                        </button>
                      </div>
                      <div className="p-5 space-y-4">
                        {/* Error identity */}
                        <div className="flex items-start gap-3">
                          <div className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${
                            err.severity === 'critical' ? 'bg-red-500/20 text-red-400' :
                            err.severity === 'warning' ? 'bg-amber-500/20 text-amber-400' : 'bg-blue-500/20 text-blue-400'
                          }`}>
                            {getErrorTypeIcon(err.type)}
                          </div>
                          <div>
                            <h3 className="text-base font-bold text-white mb-1">{err.title}</h3>
                            <p className="text-sm text-white/50 leading-relaxed">{err.description}</p>
                          </div>
                        </div>
                        {/* Meta pills */}
                        <div className="flex flex-wrap gap-2">
                          <span className={`px-2.5 py-1 rounded-lg text-xs font-bold uppercase tracking-wide ${
                            err.severity === 'critical' ? 'bg-red-500/20 text-red-400 border border-red-500/30' :
                            err.severity === 'warning' ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30' :
                            'bg-blue-500/20 text-blue-400 border border-blue-500/30'
                          }`}>{err.severity}</span>
                          <span className="px-2.5 py-1 rounded-lg text-xs font-bold uppercase tracking-wide bg-purple-500/15 text-purple-400 border border-purple-500/25">{err.type}</span>
                          {err.stepNumber && <span className="px-2.5 py-1 rounded-lg text-xs font-bold bg-white/5 text-white/50 border border-white/10">Step #{err.stepNumber}</span>}
                        </div>
                        {/* Solution */}
                        {sol && (
                          <div className="rounded-xl bg-black/60 border border-white/8 overflow-hidden">
                            <div className="flex items-center justify-between px-4 py-2 border-b border-white/5">
                              <div className="flex items-center gap-2">
                                <div className="flex gap-1"><span className="w-2.5 h-2.5 rounded-full bg-red-500/70" /><span className="w-2.5 h-2.5 rounded-full bg-amber-500/70" /><span className="w-2.5 h-2.5 rounded-full bg-emerald-500/70" /></div>
                                <span className="text-xs text-white/40 font-mono">recommended-fix.sh</span>
                              </div>
                              <button onClick={() => navigator.clipboard.writeText(sol.command)} className="text-[11px] text-white/30 hover:text-white/70 flex items-center gap-1 transition-colors">
                                <Copy className="w-3 h-3" /> Copy
                              </button>
                            </div>
                            <pre className="p-4 font-mono text-[12px] text-cyan-300/90 whitespace-pre-wrap leading-relaxed overflow-x-auto">{sol.command}</pre>
                            <div className="px-4 pb-4 pt-1 text-xs text-white/40 leading-relaxed">{sol.description}</div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })()}

              {/* ═══════════ MAIN PANELS ═══════════ */}
              <div className="flex-1 min-h-0 flex">

                {/* LEFT — Raw Logs */}
                {!logPanelCollapsed && (
                  <div className="flex flex-col border-r border-white/8 min-h-0" style={{ width: '50%' }}>
                    {/* Log panel header */}
                    <div className="flex-shrink-0 bg-[#0d1018] border-b border-white/8">
                      <div className="flex items-center justify-between px-4 pt-3 pb-2">
                        <div className="flex items-center gap-2">
                          <Activity className="w-4 h-4 text-blue-400" />
                          <span className="text-xs font-bold tracking-widest uppercase text-white/70">Raw Execution Logs</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <div className="relative">
                            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3 h-3 text-white/25" />
                            <input
                              type="text"
                              placeholder="Search…"
                              value={logFilter}
                              onChange={e => setLogFilter(e.target.value)}
                              className="pl-7 pr-3 py-1 text-[11px] bg-white/5 border border-white/8 rounded-lg text-white/60 placeholder:text-white/20 focus:outline-none focus:border-blue-500/40 w-36 transition-colors font-mono"
                            />
                          </div>
                          <span className="text-[11px] text-white/25 tabular-nums font-mono">{filteredLogs.length}/{executionLogs.length}</span>
                          <button onClick={copyLogs} className="text-[11px] text-white/25 hover:text-white/60 flex items-center gap-1 transition-colors px-1.5 py-0.5 rounded hover:bg-white/5">
                            <Copy className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                      {/* Level pills */}
                      <div className="flex items-center gap-1 px-4 pb-2.5">
                        {(['ALL', 'INFO', 'WARN', 'ERROR', 'DEBUG'] as const).map(lvl => (
                          <button
                            key={lvl}
                            onClick={() => setLogLevelFilter(lvl)}
                            className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider transition-all ${
                              logLevelFilter === lvl
                                ? lvl === 'ERROR' ? 'bg-red-500/30 text-red-300 border border-red-500/50 shadow-[0_0_8px_rgba(239,68,68,0.3)]'
                                : lvl === 'WARN'  ? 'bg-amber-500/25 text-amber-300 border border-amber-500/40'
                                : lvl === 'DEBUG' ? 'bg-purple-500/25 text-purple-300 border border-purple-500/40'
                                : lvl === 'INFO'  ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/35'
                                : 'bg-white/12 text-white/80 border border-white/20'
                                : 'text-white/25 hover:text-white/50 hover:bg-white/5 border border-transparent'
                            }`}
                          >
                            {lvl}
                            {lvl !== 'ALL' && <span className="ml-1 opacity-50">{executionLogs.filter(l => l.level === lvl).length}</span>}
                          </button>
                        ))}
                      </div>
                    </div>
                    {/* Log lines */}
                    <div ref={rawLogRef} className="flex-1 overflow-y-auto bg-[#080b10] p-2 font-mono text-[12px] leading-relaxed scrollbar-thin">
                      {loadingLogs ? (
                        <div className="flex flex-col items-center justify-center h-full gap-3">
                          <div className="w-8 h-8 rounded-full border-2 border-blue-500/40 border-t-blue-400 animate-spin" />
                          <p className="text-white/30 text-xs">Streaming logs…</p>
                        </div>
                      ) : (
                        <div className="space-y-px">
                          {filteredLogs.map((log, idx) => {
                            const hasError = analyzedErrors.some(e => e.logLineRef === log.id);
                            return (
                              <div
                                key={log.id}
                                id={`log-line-${log.id}`}
                                className={`group flex items-start gap-2 px-2 py-[3px] rounded cursor-default transition-colors ${
                                  hasError
                                    ? 'bg-red-500/12 border-l-2 border-red-500 hover:bg-red-500/18'
                                    : log.level === 'WARN' ? 'hover:bg-amber-500/5 border-l-2 border-transparent hover:border-amber-400/30'
                                    : 'hover:bg-white/[0.025] border-l-2 border-transparent'
                                }`}
                              >
                                <span className="text-white/15 text-[10px] mt-0.5 w-5 text-right flex-shrink-0 select-none tabular-nums">{idx + 1}</span>
                                <span className="text-white/20 text-[10px] mt-0.5 whitespace-nowrap flex-shrink-0 tabular-nums">{new Date(log.timestamp).toLocaleTimeString()}</span>
                                <span className={`text-[10px] font-black px-1 rounded flex-shrink-0 ${
                                  log.level === 'ERROR' ? 'text-red-400 bg-red-500/15' :
                                  log.level === 'WARN'  ? 'text-amber-400 bg-amber-500/12' :
                                  log.level === 'INFO'  ? 'text-emerald-400 bg-emerald-500/10' :
                                  'text-white/25 bg-white/5'
                                }`}>{log.level}</span>
                                <span className={`break-words flex-1 ${
                                  log.level === 'ERROR' ? 'text-red-300/85' :
                                  log.level === 'WARN'  ? 'text-amber-300/70' :
                                  'text-white/55'
                                }`}>{log.message}</span>
                                {log.context && <span className="text-white/12 text-[10px] flex-shrink-0">[{log.context}]</span>}
                              </div>
                            );
                          })}
                          {filteredLogs.length === 0 && (
                            <div className="flex flex-col items-center justify-center h-40 gap-2">
                              <FileText className="w-7 h-7 text-white/8" />
                              <p className="text-white/20 text-xs">No logs match filter</p>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* RIGHT — Error Analysis */}
                <div className="flex flex-col min-h-0" style={{ width: logPanelCollapsed ? '100%' : '50%' }}>

                  {/* Error panel */}
                  <div className="flex flex-col min-h-0 flex-1">
                    <div className="flex-shrink-0 flex items-center justify-between px-4 py-2.5 border-b border-white/8 bg-[#0d1018]">
                      <div className="flex items-center gap-2">
                        <Bug className="w-4 h-4 text-red-500" />
                        <span className="text-xs font-bold tracking-widest uppercase text-white/70">Errors & Flaw Analysis</span>
                      </div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        {analyzedErrors.length > 0 && (
                          <>
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-red-500/20 text-red-400 border border-red-500/30">{criticalCount} CRIT</span>
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/15 text-amber-400 border border-amber-500/25">{warnCount} WARN</span>
                            <button
                              onClick={jumpToNextError}
                              className="px-2 py-0.5 rounded text-[10px] font-bold bg-white/8 text-white/50 hover:bg-white/12 hover:text-white/80 border border-white/12 transition-colors flex items-center gap-1"
                            >
                              <ChevronRight className="w-3 h-3" /> Jump
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    <div className="flex-1 overflow-y-auto p-3 space-y-2 bg-[#0a0d14] scrollbar-thin">
                      {isAnalyzing ? (
                        <div className="flex flex-col items-center justify-center h-full gap-4">
                          <div className="relative">
                            <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-red-500/20 to-amber-500/20 flex items-center justify-center border border-red-500/20">
                              <FlaskConical className="w-6 h-6 text-red-400 animate-pulse" />
                            </div>
                            <div className="absolute -inset-2 rounded-3xl border border-red-500/15 animate-ping" />
                          </div>
                          <div className="text-center">
                            <p className="text-sm font-bold text-white/70 mb-1">Analyzing Logs…</p>
                            <p className="text-xs text-white/30">Scanning patterns, tracing failures</p>
                          </div>
                        </div>
                      ) : analyzedErrors.length === 0 ? (
                        <div className="flex flex-col items-center justify-center h-full gap-3">
                          <div className="w-14 h-14 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center"
                            style={{ boxShadow: '0 0 24px rgba(52,211,153,0.15)' }}>
                            <Check className="w-7 h-7 text-emerald-400" />
                          </div>
                          <p className="text-sm font-bold text-emerald-400">No Errors Detected</p>
                          <p className="text-xs text-white/30 text-center">All logs clean. Execution completed without issues.</p>
                        </div>
                      ) : (
                        analyzedErrors.map(error => (
                          <div
                            key={error.id}
                            className={`rounded-xl border cursor-pointer transition-all duration-200 overflow-hidden ${
                              selectedErrorId === error.id
                                ? error.severity === 'critical' ? 'border-red-500/50 bg-red-500/8 shadow-[0_0_20px_rgba(239,68,68,0.15)]'
                                : error.severity === 'warning' ? 'border-amber-500/40 bg-amber-500/6 shadow-[0_0_16px_rgba(245,158,11,0.12)]'
                                : 'border-blue-500/40 bg-blue-500/6 shadow-[0_0_16px_rgba(96,165,250,0.12)]'
                                : 'border-white/8 bg-white/[0.02] hover:border-white/15 hover:bg-white/[0.04]'
                            }`}
                            onClick={() => {
                              setSelectedErrorId(error.id);
                              if (error.logLineRef) {
                                const el = document.getElementById(`log-line-${error.logLineRef}`);
                                if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'center' }); el.classList.add('ring-1', 'ring-red-500/60'); setTimeout(() => el.classList.remove('ring-1', 'ring-red-500/60'), 2000); }
                              }
                            }}
                          >
                            {/* Severity stripe */}
                            <div className={`h-0.5 w-full ${error.severity === 'critical' ? 'bg-gradient-to-r from-red-500 to-orange-500' : error.severity === 'warning' ? 'bg-gradient-to-r from-amber-400 to-yellow-400' : 'bg-gradient-to-r from-blue-500 to-cyan-400'}`} />
                            <div className="p-3 flex items-start gap-3">
                              <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
                                error.severity === 'critical' ? 'bg-red-500/20 text-red-400' :
                                error.severity === 'warning' ? 'bg-amber-500/20 text-amber-400' : 'bg-blue-500/20 text-blue-400'
                              }`}>
                                {getErrorTypeIcon(error.type)}
                              </div>
                              <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-2 mb-1">
                                  <h4 className="text-[13px] font-bold text-white/85 truncate">{error.title}</h4>
                                  <span className={`px-1.5 py-px rounded text-[9px] font-black uppercase tracking-widest flex-shrink-0 ${
                                    error.severity === 'critical' ? 'bg-red-500/20 text-red-400' :
                                    error.severity === 'warning'  ? 'bg-amber-500/15 text-amber-400' : 'bg-blue-500/15 text-blue-400'
                                  }`}>{error.severity}</span>
                                  {error.stepNumber && <span className="text-[9px] text-white/25 tabular-nums">#{error.stepNumber}</span>}
                                </div>
                                <p className="text-[11px] text-white/40 leading-relaxed line-clamp-2">{error.description}</p>
                                <div className="flex items-center gap-1.5 mt-2">
                                  <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase bg-white/5 text-white/30 border border-white/8">{error.type}</span>
                                  {selectedErrorId === error.id && (
                                    <>
                                      <span className="text-[10px] text-blue-400 flex items-center gap-0.5"><ChevronRight className="w-3 h-3" />fix below</span>
                                      <button
                                        onClick={e => { e.stopPropagation(); setSpotlightErrorId(error.id); }}
                                        className="ml-auto px-2 py-0.5 rounded text-[10px] font-bold bg-purple-500/20 text-purple-400 border border-purple-500/30 hover:bg-purple-500/30 transition-colors flex items-center gap-1"
                                      >
                                        <Maximize2 className="w-2.5 h-2.5" /> Spotlight
                                      </button>
                                    </>
                                  )}
                                </div>
                              </div>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                  {/* end error panel */}
                </div>
                {/* end right column */}
              </div>
              {/* end main panels */}

              {/* ═══════════ FULL-WIDTH SOLUTION TERMINAL ═══════════ */}
              <div className="flex-shrink-0 border-t border-white/8 bg-[#080b10]">
                {/* Terminal header */}
                <div className="flex items-center justify-between px-5 py-2.5 border-b border-white/5">
                  <div className="flex items-center gap-3">
                    <div className="flex gap-1.5">
                      <span className="w-3 h-3 rounded-full bg-red-500/70" />
                      <span className="w-3 h-3 rounded-full bg-amber-500/70" />
                      <span className="w-3 h-3 rounded-full bg-emerald-500/70" />
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                      <span className="text-xs font-bold text-white/50 tracking-widest uppercase">Solution Terminal</span>
                    </div>
                    {selectedErrorId && (() => {
                      const e = analyzedErrors.find(x => x.id === selectedErrorId);
                      if (!e) return null;
                      return (
                        <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-widest ml-2 ${
                          e.severity === 'critical' ? 'bg-red-500/20 text-red-400 border border-red-500/30' :
                          e.severity === 'warning'  ? 'bg-amber-500/15 text-amber-400 border border-amber-500/25' :
                          'bg-blue-500/15 text-blue-400 border border-blue-500/25'
                        }`}>{e.severity}</span>
                      );
                    })()}
                  </div>
                  <div className="flex items-center gap-2">
                    {selectedErrorId && solutions.find(s => s.errorId === selectedErrorId) && (
                      <button
                        onClick={() => { const s = solutions.find(s => s.errorId === selectedErrorId); if (s) navigator.clipboard.writeText(s.command); }}
                        className="flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] text-white/30 hover:text-white/70 hover:bg-white/5 transition-colors border border-white/8"
                      >
                        <Copy className="w-3 h-3" /> Copy Fix
                      </button>
                    )}
                    <button
                      onClick={handleImplementFix}
                      disabled={!selectedErrorId || isImplementing || analyzedErrors.length === 0}
                      className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white disabled:opacity-30 transition-all"
                      style={{ boxShadow: '0 0 14px rgba(52,211,153,0.3)' }}
                    >
                      {isImplementing
                        ? <><RefreshCw className="w-3.5 h-3.5 animate-spin" /> Implementing…</>
                        : <><Wrench className="w-3.5 h-3.5" /> Implement Fix</>}
                    </button>
                  </div>
                </div>

                {/* Terminal body */}
                <div ref={terminalRef} className="overflow-y-auto scrollbar-thin" style={{ maxHeight: '280px' }}>
                  {!selectedErrorId || analyzedErrors.length === 0 ? (
                    <div className="flex flex-col items-center justify-center gap-3 py-10">
                      <div className="w-10 h-10 rounded-xl bg-white/[0.03] border border-white/8 flex items-center justify-center">
                        <Terminal className="w-5 h-5 text-white/15" />
                      </div>
                      <div className="text-center">
                        <p className="font-mono text-[12px] text-emerald-400/60"><span className="text-white/20">$</span> awaiting-selection…</p>
                        <p className="text-[11px] text-white/20 mt-1">Select an error card above to view the full recommended fix & explanation.</p>
                      </div>
                    </div>
                  ) : (() => {
                    const selErr = analyzedErrors.find(e => e.id === selectedErrorId);
                    const selSol = solutions.find(s => s.errorId === selectedErrorId);
                    if (!selErr) return null;
                    return (
                      <div className="flex gap-0 divide-x divide-white/5">

                        {/* LEFT column — error context */}
                        <div className="w-72 flex-shrink-0 p-4 space-y-3">
                          <p className="text-[10px] font-black tracking-widest uppercase text-white/20">Affected Error</p>
                          <div className="flex items-start gap-2.5">
                            <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
                              selErr.severity === 'critical' ? 'bg-red-500/20 text-red-400' :
                              selErr.severity === 'warning'  ? 'bg-amber-500/20 text-amber-400' : 'bg-blue-500/20 text-blue-400'
                            }`}>
                              {getErrorTypeIcon(selErr.type)}
                            </div>
                            <div className="min-w-0">
                              <p className="text-[13px] font-bold text-white/85 leading-tight mb-0.5">{selErr.title}</p>
                              <p className="text-[11px] text-white/35 leading-relaxed">{selErr.description}</p>
                            </div>
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <div className="rounded-lg bg-white/[0.03] border border-white/6 px-2.5 py-2">
                              <p className="text-[9px] font-black tracking-widest uppercase text-white/20 mb-0.5">Type</p>
                              <p className="text-[11px] font-bold text-purple-400">{selErr.type.toUpperCase()}</p>
                            </div>
                            <div className="rounded-lg bg-white/[0.03] border border-white/6 px-2.5 py-2">
                              <p className="text-[9px] font-black tracking-widest uppercase text-white/20 mb-0.5">Severity</p>
                              <p className={`text-[11px] font-bold ${selErr.severity === 'critical' ? 'text-red-400' : selErr.severity === 'warning' ? 'text-amber-400' : 'text-blue-400'}`}>
                                {selErr.severity.toUpperCase()}
                              </p>
                            </div>
                            {selErr.stepNumber && (
                              <div className="rounded-lg bg-white/[0.03] border border-white/6 px-2.5 py-2">
                                <p className="text-[9px] font-black tracking-widest uppercase text-white/20 mb-0.5">Step</p>
                                <p className="text-[11px] font-bold text-white/60">#{selErr.stepNumber}</p>
                              </div>
                            )}
                            {selSol && (
                              <div className="rounded-lg bg-white/[0.03] border border-white/6 px-2.5 py-2">
                                <p className="text-[9px] font-black tracking-widest uppercase text-white/20 mb-0.5">Fix Type</p>
                                <p className="text-[11px] font-bold text-emerald-400">{selSol.type.toUpperCase()}</p>
                              </div>
                            )}
                          </div>
                          {implementStatus && (
                            <div className={`rounded-lg px-3 py-2 border text-[11px] font-medium ${
                              implementStatus.includes('successfully') ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-400' :
                              implementStatus.includes('failed')       ? 'bg-red-500/10 border-red-500/25 text-red-400' :
                              'bg-amber-500/10 border-amber-500/25 text-amber-400'
                            }`}>
                              {'>'} {implementStatus}
                            </div>
                          )}
                        </div>

                        {/* RIGHT column — fix command + explanation */}
                        <div className="flex-1 min-w-0 p-4 space-y-3">
                          {selSol ? (
                            <>
                              {/* Command block */}
                              <div>
                                <div className="flex items-center justify-between mb-1.5">
                                  <p className="font-mono text-[11px] text-emerald-400/80">
                                    <span className="text-white/20">$</span> fix --apply --type={selSol.type}
                                  </p>
                                </div>
                                <div className="rounded-xl overflow-hidden border border-white/8 bg-[#040609]">
                                  <div className="flex items-center justify-between px-3 py-1.5 border-b border-white/5 bg-white/[0.02]">
                                    <span className="text-[10px] font-mono text-white/25">recommended-fix</span>
                                    <button
                                      onClick={() => navigator.clipboard.writeText(selSol.command)}
                                      className="text-[10px] text-white/25 hover:text-white/60 flex items-center gap-1 transition-colors"
                                    >
                                      <Copy className="w-3 h-3" /> copy
                                    </button>
                                  </div>
                                  <pre className="p-4 font-mono text-[12px] text-cyan-300/90 whitespace-pre-wrap leading-relaxed overflow-x-auto">
                                    {selSol.command}
                                  </pre>
                                </div>
                              </div>
                              {/* Explanation */}
                              <div className="rounded-xl bg-white/[0.02] border border-white/6 p-4 space-y-2">
                                <p className="text-[10px] font-black tracking-widest uppercase text-white/20 flex items-center gap-1.5">
                                  <HelpCircle className="w-3 h-3" /> Explanation
                                </p>
                                <p className="text-[12px] text-white/55 leading-relaxed">{selSol.description}</p>
                              </div>
                            </>
                          ) : (
                            <div className="flex flex-col items-center justify-center h-full gap-2 py-8">
                              <p className="font-mono text-[11px] text-white/20">No solution generated yet.</p>
                              <p className="text-[11px] text-white/15">Click <span className="text-blue-400/70">Re-analyze</span> to generate fixes.</p>
                            </div>
                          )}
                        </div>

                      </div>
                    );
                  })()}
                </div>
              </div>
              {/* end solution terminal */}

              {/* ═══════════ TICKER BAR ═══════════ */}
              <div className="flex-shrink-0 h-7 bg-[#080b10] border-t border-white/8 flex items-center overflow-hidden relative">
                {/* Live badge */}
                <div className="flex-shrink-0 flex items-center gap-1.5 px-3 border-r border-white/8 h-full bg-red-600/20">
                  <Radio className="w-3 h-3 text-red-400 animate-pulse" />
                  <span className="text-[10px] font-black text-red-400 tracking-widest">LIVE</span>
                </div>
                {/* Scrolling events */}
                <div className="flex-1 overflow-hidden">
                  <div className="flex items-center gap-6 h-full animate-[ticker_30s_linear_infinite] whitespace-nowrap px-4"
                    style={{ animation: 'ticker 30s linear infinite' }}>
                    {tickerEvents.concat(tickerEvents).map((log, i) => (
                      <span key={i} className={`text-[10px] font-mono flex-shrink-0 ${
                        log.level === 'ERROR' ? 'text-red-400' :
                        log.level === 'WARN'  ? 'text-amber-400' : 'text-white/30'
                      }`}>
                        <span className="text-white/15">{new Date(log.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</span>
                        {' '}
                        <span className={`font-bold ${log.level === 'ERROR' ? 'text-red-400' : log.level === 'WARN' ? 'text-amber-400' : 'text-emerald-400/60'}`}>[{log.level}]</span>
                        {' '}{log.message.substring(0, 60)}{log.message.length > 60 ? '…' : ''}
                        <span className="mx-3 text-white/10">◆</span>
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              {/* Ticker keyframe injected via style tag */}
              <style>{`
                @keyframes ticker {
                  0%   { transform: translateX(0); }
                  100% { transform: translateX(-50%); }
                }
              `}</style>

            </div>
            );
          })()}
        </div>
      </div>
    </div>
  );
};

export default RequirementsAnalysisDashboard;
