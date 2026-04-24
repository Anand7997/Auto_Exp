import React, { useState } from 'react';
import { SidebarProvider, SidebarInset, SidebarTrigger } from '@/components/ui/sidebar';
import { ProfessionalSidebar } from '@/components/ProfessionalSidebar';
import MainDashboard from '@/components/MainDashboard';
import RecentResults from '@/components/RecentResults';
import PerformanceDashboard from '@/components/PerformanceDashboard';
import ProjectDashboard from '@/components/ProjectDashboard';
import ModulesDashboard from '@/components/ModulesDashboard';
import TestSuiteDashboard from '@/components/TestSuiteDashboard';
import { TestSuite } from '@/components/TestSuite';
import TestCaseDashboard from '@/components/TestCaseDashboard';
import TestExecutionDashboard from '@/components/TestExecutionDashboard';
import ReportingDashboard from '@/components/ReportingDashboard';
import AnalyticsDashboard from '@/components/AnalyticsDashboard';
import CoverageDashboard from '@/components/CoverageDashboard';
import AIAssistPanel from '@/components/AIAssistPanel';
import AutomationPlanningDashboard from '@/components/AutomationPlanningDashboard';
import AutomationDevelopmentDashboard from '@/components/AutomationDevelopmentDashboard';
import AuthDashboard, { type AuthDashboardPage } from '@/components/AuthDashboard';
import RequirementsAnalysisDashboard, { type RequirementsAnalysisDashboardPage } from '@/components/RequirementsAnalysisDashboard';
import { UserManagement } from '@/components/UserManagement';
import QueuedLabDashboard from '@/components/QueuedLabDashboard';
import AIWorkflowGeneration from '@/components/AIWorkflowGeneration';
import ExecutionDebugger from '@/components/ExecutionDebugger';
import { Database, Sun, Moon, Brain } from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { buildApiUrl } from '@/config/api';
import { useAuthorization } from '@/hooks/useAuthorization';
import { useTheme } from 'next-themes';
import LogoImage from '@/qa-talyst-logo.svg';
import { motion, AnimatePresence } from '@/components/ui/motion';
import { openAuthenticatedAllureReport } from '@/lib/allure';
 
const Index = () => {
  const [currentView, setCurrentView] = useState('main');
  const [currentSection, setCurrentSection] = useState('');
  const [navigationFlow, setNavigationFlow] = useState({
    currentStep: 0,
    sectionId: '',
    steps: ['projects', 'modules', 'test-cases', 'test-steps']
  });
 
  // Initial subview for Automation Development dashboard (for sidebar quick actions)
  const [devInitialView, setDevInitialView] = useState<'overview' | 'projects' | 'modules' | 'testcases' | 'steps'>('overview');
  const [authInitialPage, setAuthInitialPage] = useState<AuthDashboardPage>('blocks');
  const [requirementsInitialPage, setRequirementsInitialPage] = useState<RequirementsAnalysisDashboardPage>('blocks');
  const [debuggerReturnView, setDebuggerReturnView] = useState<'main' | 'requirements-analysis'>('main');
 
  // State for selected items across different views
  const [selectedProject, setSelectedProject] = useState(null);
  const [selectedModule, setSelectedModule] = useState(null);
  const [selectedTestSuite, setSelectedTestSuite] = useState(null);
  const [selectedTestCase, setSelectedTestCase] = useState(null);
  const [selectedFunction, setSelectedFunction] = useState(null);
 
  const { toast } = useToast();
  const { theme, setTheme } = useTheme();
 
  // Authorization checks for different functions
  const adminUsersAuth = useAuthorization('admin_users');
  const adminPermissionsAuth = useAuthorization('admin_permissions');
  const requirementsAuth = useAuthorization('requirements');
  const planningAuth = useAuthorization('planning');
  const developmentAuth = useAuthorization('development');
  const testLabAuth = useAuthorization('test_lab');
  const reportingAuth = useAuthorization('reporting');
  const authAuthorized = adminUsersAuth.authorized || adminPermissionsAuth.authorized;
  const authLoading = adminUsersAuth.loading || adminPermissionsAuth.loading;
 
  const handleSectionAction = (sectionId: string, actionId: string) => {
    console.log(`Section: ${sectionId}, Action: ${actionId}`);
    setCurrentSection(sectionId);
 
    // Check authorization for different sections
    if (sectionId === 'requirements' && !requirementsAuth.authorized && !requirementsAuth.loading) {
      toast({
        title: "Access Denied",
        description: "You are not authorized to access Requirements & Feasibility Analysis. Please contact your administrator.",
        variant: "destructive"
      });
      return;
    }

    if (sectionId === 'auth' && !authAuthorized && !authLoading) {
      toast({
        title: "Access Denied",
        description: "You are not authorized to access AUTH. Please contact your administrator.",
        variant: "destructive"
      });
      return;
    }
 
    if (sectionId === 'planning' && !planningAuth.authorized && !planningAuth.loading) {
      toast({
        title: "Access Denied",
        description: "You are not authorized to access Automation Planning. Please contact your administrator.",
        variant: "destructive"
      });
      return;
    }
 
    if (sectionId === 'development' && !developmentAuth.authorized && !developmentAuth.loading) {
      toast({
        title: "Access Denied",
        description: "You are not authorized to access Automation Development. Please contact your administrator.",
        variant: "destructive"
      });
      return;
    }
 
    // Handle navigation flow for planning and development sections
    if (sectionId === 'planning' || sectionId === 'development') {
      const flowSteps = ['projects', 'modules', 'test-cases', 'test-steps'];
      const devFlowSteps = ['dev-projects', 'dev-modules', 'dev-test-cases', 'dev-test-steps'];
 
      let currentStepIndex = 0;
      let targetView = '';
 
      // Determine current step and target view
      if (sectionId === 'planning') {
        currentStepIndex = flowSteps.indexOf(actionId);
        switch (actionId) {
          case 'projects':
            targetView = 'projects';
            break;
          case 'modules':
            targetView = 'modules';
            break;
          case 'test-cases':
            targetView = 'test-cases';
            break;
          case 'test-steps':
            targetView = 'test-cases'; // Test steps are part of test cases view
            break;
        }
      } else if (sectionId === 'development') {
        currentStepIndex = devFlowSteps.indexOf(actionId);
        // Map dev actions to AutomationDevelopmentDashboard subviews
        if (actionId === 'dev-projects') setDevInitialView('projects');
        else if (actionId === 'dev-modules') setDevInitialView('modules');
        else if (actionId === 'dev-test-cases') setDevInitialView('testcases');
        else if (actionId === 'dev-test-steps') setDevInitialView('steps');
        targetView = 'automation-development';
      }
 
      if (currentStepIndex !== -1 && targetView) {
        setNavigationFlow({
          currentStep: currentStepIndex,
          sectionId: sectionId,
          steps: sectionId === 'planning' ? flowSteps : devFlowSteps
        });
        setCurrentView(targetView);
        return;
      }
    }
   
    // Handle other section actions
    switch (actionId) {
      // AUTH actions
      case 'authorize-users':
        if (!adminUsersAuth.authorized && !adminUsersAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to manage user approvals. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentSection('auth');
        setAuthInitialPage('authorize-users');
        setCurrentView('auth-dashboard');
        break;
      case 'authorize-functions':
        if (!adminPermissionsAuth.authorized && !adminPermissionsAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to manage function permissions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentSection('auth');
        setAuthInitialPage('authorize-functions');
        setCurrentView('auth-dashboard');
        break;
      case 'assigning-tests':
        if (!adminPermissionsAuth.authorized && !adminPermissionsAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to assign legacy ownership. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentSection('auth');
        setAuthInitialPage('assigning-tests');
        setCurrentView('auth-dashboard');
        break;

      // Requirements Analysis actions
      case 'brd-upload':
        if (!requirementsAuth.authorized && !requirementsAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Requirements & Feasibility Analysis. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentSection('requirements');
        setRequirementsInitialPage('brd-upload');
        setCurrentView('requirements-analysis');
        break;
      case 'feasibility-analysis':
        if (!requirementsAuth.authorized && !requirementsAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Requirements & Feasibility Analysis. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentSection('requirements');
        setRequirementsInitialPage('feasibility-analysis');
        setCurrentView('requirements-analysis');
        break;
      case 'test-analysis':
        if (!requirementsAuth.authorized && !requirementsAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Requirements & Feasibility Analysis. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setRequirementsInitialPage('blocks');
        setDebuggerReturnView('requirements-analysis');
        setCurrentSection('debugging');
        setCurrentView('execution-debugger');
        break;
 
      // Automation Development (match main tab behavior)
      case 'dev-projects':
      case 'dev-modules':
      case 'dev-test-cases':
      case 'dev-test-steps':
        setCurrentView('automation-development');
        break;
 
      // Test Execution actions
      case 'test-suite':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Test Lab functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('test-suite-management');
        break;
      case 'suite-selection':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Test Lab functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('test-suites');
        break;
      case 'test-cases-exec':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Test Lab functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('test-cases');
        break;
      case 'run-execution':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Test Lab functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('test-execution');
        break;
      case 'queued-lab':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Test Lab functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('queued-lab');
        break;
 
      // Reporting actions
      case 'execution-history':
        if (!reportingAuth.authorized && !reportingAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Reporting functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        setCurrentView('reporting');
        break;
      case 'allure-reports':
        if (!reportingAuth.authorized && !reportingAuth.loading) {
          toast({
            title: "Access Denied",
            description: "You are not authorized to access Reporting functions. Please contact your administrator.",
            variant: "destructive"
          });
          return;
        }
        // Directly trigger Allure report functionality
        handleIntegrationAction('allure-reports');
        break;
     
      // Legacy actions for backward compatibility
      case 'projects':
        setCurrentView('projects');
        break;
      case 'modules':
        setCurrentView('modules');
        break;
      case 'test-cases':
        setCurrentView('test-cases');
        break;
      case 'test-steps':
        setCurrentView('test-cases');
        break;
      case 'strategy':
      case 'timeline':
      case 'req-analysis':
      case 'feasibility':
      case 'roi-calc':
      case 'risk-assessment':
        setCurrentView('automation-planning');
        break;
      case 'test-suites':
        setCurrentView('test-suites');
        break;
      case 'run-tests':
      case 'monitor':
      case 'parallel-exec':
      case 'debug':
        setCurrentView('test-execution');
        break;
      case 'analytics':
        setCurrentView('analytics');
        break;
      case 'coverage-stability':
        if (!reportingAuth.authorized && !reportingAuth.loading) {
          toast({ title: 'Access Denied', description: 'You are not authorized to access Reporting.', variant: 'destructive' });
          return;
        }
        setCurrentView('coverage-stability');
        break;
      case 'ai-assist':
        setCurrentView('ai-assist');
        break;
      case 'ai-generate':
        setCurrentView('ai-workflow');
        break;
      case 'export':
        setCurrentView('reporting');
        break;
      case 'recent-results':
        setCurrentView('reporting');
        break;
      case 'performance':
        setCurrentView('performance');
        break;
      case 'debug-analysis':
        setDebuggerReturnView('main');
        setCurrentSection('debugging');
        setCurrentView('execution-debugger');
        break;
     
      default:
        console.log(`Unhandled action: ${actionId}`);
        toast({
          title: "Feature Coming Soon",
          description: `${actionId} functionality will be available soon.`,
        });
    }
  };
 
  const handleQuickAction = (actionId: string) => {
    // Handle direct quick actions
    handleSectionAction('quick', actionId);
  };

  const openAIAssist = () => {
    setCurrentSection('reporting');
    setCurrentView('ai-assist');
  };
 
  // Handler functions for selection callbacks
  const handleProjectSelect = (project: any) => {
    setSelectedProject(project);
    // Clear downstream selections when project changes
    setSelectedModule(null);
    setSelectedTestSuite(null);
    setSelectedTestCase(null);
  };
 
  const handleModuleSelect = (module: any) => {
    setSelectedModule(module);
    // Clear downstream selections when module changes
    setSelectedTestSuite(null);
    setSelectedTestCase(null);
  };
 
  const handleTestSuiteSelect = (testSuite: any) => {
    setSelectedTestSuite(testSuite);
    // Clear downstream selections when test suite changes
    setSelectedTestCase(null);
  };
 
  const handleTestCaseSelect = (testCase: any) => {
    setSelectedTestCase(testCase);
  };
 
  const handleFunctionSelect = (func: any) => {
    setSelectedFunction(func);
    setCurrentView('user-management');
  };
 
  const handleNext = () => {
    // Handle navigation flow progression
    if (navigationFlow.currentStep < navigationFlow.steps.length - 1) {
      const nextStep = navigationFlow.currentStep + 1;
      const nextStepId = navigationFlow.steps[nextStep];
     
      setNavigationFlow(prev => ({
        ...prev,
        currentStep: nextStep
      }));
     
      // Navigate to the appropriate view based on the next step
      switch (nextStepId) {
        case 'modules':
        case 'dev-modules':
          setCurrentView('modules');
          break;
        case 'test-cases':
        case 'dev-test-cases':
          setCurrentView('test-cases');
          break;
        case 'test-steps':
        case 'dev-test-steps':
          setCurrentView('test-cases'); // Test steps are part of test cases view
          break;
        default:
          break;
      }
    }
  };
 
  const handleIntegrationAction = async (action: string) => {
    switch (action) {
      case 'allure-reports':
        try {
          // Show loading notification
          toast({
            title: "Loading Allure Report",
            description: "Checking report status...",
          });
 
          // First check if Allure report is already available
          const statusResponse = await fetch(buildApiUrl('/api/allure/status'));
         
          if (!statusResponse.ok) {
            throw new Error('Backend not responding');
          }
         
          const statusResult = await statusResponse.json();
         
          if (statusResult.report_ready && statusResult.report_url) {
            // Report is already ready, open it directly
            toast({
              title: "Opening Allure Report",
              description: "Report is ready and opening in new tab",
            });
            openAuthenticatedAllureReport();
          } else if (statusResult.available) {
            // Results are available but report needs to be generated
            toast({
              title: "Generating Allure Report",
              description: "Test results found, generating report...",
            });
           
            const generateResponse = await fetch(buildApiUrl('/api/allure/generate'), {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
              },
            });
           
            const generateResult = await generateResponse.json();
           
            if (generateResult.success) {
              // Open the newly generated report
              toast({
                title: "Report Generated",
                description: "Allure report opened in new tab",
              });
              openAuthenticatedAllureReport();
            } else {
              toast({
                title: "Generation Failed",
                description: generateResult.error || "Failed to generate Allure report",
                variant: "destructive"
              });
            }
          } else {
            toast({
              title: "No Test Results",
              description: "Please run a test first to generate Allure results",
              variant: "destructive"
            });
          }
        } catch (error) {
          console.error('Failed to access Allure report:', error);
          toast({
            title: "Connection Error",
            description: error instanceof Error && error.message === 'Authentication required'
              ? "Your session has expired. Please sign in again."
              : "Failed to access Allure report. Please ensure the backend is running.",
            variant: "destructive"
          });
        }
        break;
      case 'cicd-integration':
        // Handle CI/CD integration setup
        console.log('Opening CI/CD integration setup...');
        break;
      default:
        console.log(`Unknown integration action: ${action}`);
    }
  };
 
  const renderCurrentContent = () => {
    const handleBack = () => {
      setDebuggerReturnView('main');
      setCurrentView('main');
      setCurrentSection('');
    };

    const handleDebuggerBack = () => {
      if (debuggerReturnView === 'requirements-analysis') {
        setCurrentSection('requirements');
        setCurrentView('requirements-analysis');
        return;
      }
      handleBack();
    };

    const handleOpenDebuggerFromRequirements = (page: RequirementsAnalysisDashboardPage = 'blocks') => {
      const returnPage =
        page === 'test-analysis' || page === 'execution-list' || page === 'execution-log-analysis'
          ? 'blocks'
          : page;
      setRequirementsInitialPage(returnPage);
      setDebuggerReturnView('requirements-analysis');
      setCurrentSection('debugging');
      setCurrentView('execution-debugger');
    };
 
    switch (currentView) {
      case 'automation-planning':
        return <AutomationPlanningDashboard onBack={handleBack} />;
     
      case 'projects':
        return (
          <ProjectDashboard
            onBack={handleBack}
            onProjectSelect={handleProjectSelect}
            onNext={handleNext}
          />
        );
     
      case 'modules':
        return (
          <ModulesDashboard
            selectedProject={selectedProject}
            onBack={handleBack}
            onModuleSelect={handleModuleSelect}
            onNext={handleNext}
            readOnlyMode={currentSection === 'development'}
          />
        );
     
      case 'test-suites':
        return (
          <TestSuiteDashboard
            selectedModule={selectedModule}
            onBack={handleBack}
            onNext={handleNext}
            onSuiteSelect={handleTestSuiteSelect}
          />
        );
     
      case 'test-cases':
        return (
          <TestCaseDashboard
            selectedProject={selectedProject}
            selectedModule={selectedModule}
            selectedTestSuite={selectedTestSuite}
            onBack={handleBack}
            onTestCaseSelect={handleTestCaseSelect}
            onNext={handleNext}
            readOnlyMode={currentSection === 'development'}
          />
        );
     
      case 'test-execution':
        return <TestExecutionDashboard onBack={handleBack} />;
 
      case 'queued-lab':
        return <QueuedLabDashboard onBack={handleBack} />;
 
      case 'test-suite-management':
        return <TestSuite onBack={handleBack} />;
     
      case 'reporting':
        return <ReportingDashboard onBack={handleBack} />;
     
      case 'analytics':
        return <AnalyticsDashboard onBack={handleBack} />;

      case 'coverage-stability':
        return <CoverageDashboard onBack={handleBack} />;

      case 'ai-assist':
        return <AIAssistPanel onBack={handleBack} />;

      case 'ai-workflow':
        return <AIWorkflowGeneration onBack={handleBack} />;

      case 'execution-debugger':
        return <ExecutionDebugger onBack={handleDebuggerBack} />;
     
      case 'recent-results':
        return <RecentResults onBack={handleBack} />;
     
      case 'performance':
        return <PerformanceDashboard onBack={handleBack} />;
 
      case 'automation-development':
        return <AutomationDevelopmentDashboard onBack={handleBack} initialView={devInitialView} />;

      case 'auth-dashboard':
        return (
          <AuthDashboard
            onBack={handleBack}
            onFunctionSelect={handleFunctionSelect}
            initialPage={authInitialPage}
          />
        );

      case 'requirements-analysis':
        return (
          <RequirementsAnalysisDashboard
            onBack={handleBack}
            initialPage={requirementsInitialPage}
            onOpenDebugger={handleOpenDebuggerFromRequirements}
          />
        );
 
      case 'user-management':
        return (
          <UserManagement
            selectedFunction={selectedFunction}
            onBack={handleBack}
          />
        );
 
      default:
        return <MainDashboard onFunctionSelect={handleFunctionSelect} />;
    }
  };
 
  return (
    <SidebarProvider>
      <div className="mesh-gradient min-h-screen flex w-full">
        <ProfessionalSidebar
          onSectionAction={handleSectionAction}
          onQuickAction={handleQuickAction}
          navigationFlow={navigationFlow}
          onSectionSelect={(sectionId) => {
            // Navigate to section overview when header is clicked
            if (sectionId === 'auth') {
              if (!authAuthorized && !authLoading) {
                toast({
                  title: "Access Denied",
                  description: "You are not authorized to access AUTH. Please contact your administrator.",
                  variant: "destructive"
                });
                return;
              }
              setCurrentSection('auth');
              setAuthInitialPage('blocks');
              setCurrentView('auth-dashboard');
            } else if (sectionId === 'requirements') {
              if (!requirementsAuth.authorized && !requirementsAuth.loading) {
                toast({
                  title: "Access Denied",
                  description: "You are not authorized to access Requirements & Feasibility Analysis. Please contact your administrator.",
                  variant: "destructive"
                });
                return;
              }
              setCurrentSection('requirements');
              setRequirementsInitialPage('blocks');
              setCurrentView('requirements-analysis');
            } else if (sectionId === 'planning') {
              if (!planningAuth.authorized && !planningAuth.loading) {
                toast({
                  title: "Access Denied",
                  description: "You are not authorized to access Automation Planning. Please contact your administrator.",
                  variant: "destructive"
                });
                return;
              }
              setCurrentSection('planning');
              setCurrentView('automation-planning');
            } else if (sectionId === 'development') {
              if (!developmentAuth.authorized && !developmentAuth.loading) {
                toast({
                  title: "Access Denied",
                  description: "You are not authorized to access Automation Development. Please contact your administrator.",
                  variant: "destructive"
                });
                return;
              }
              setCurrentSection('development');
              setDevInitialView('overview');
              setCurrentView('automation-development');
            } else if (sectionId === 'ai-workflow') {
              setCurrentSection('ai-workflow');
              setCurrentView('ai-workflow');
            } else if (sectionId === 'debugging') {
              setDebuggerReturnView('main');
              setCurrentSection('debugging');
              setCurrentView('execution-debugger');
            }
          }}
          onHomeClick={() => {
            setDebuggerReturnView('main');
            setCurrentView('main');
            setCurrentSection('');
            setAuthInitialPage('blocks');
            setRequirementsInitialPage('blocks');
            // Reset navigation flow
            setNavigationFlow({
              currentStep: 0,
              sectionId: '',
              steps: ['projects', 'modules', 'test-cases', 'test-steps']
            });
            // Clear selections
            setSelectedProject(null);
            setSelectedModule(null);
            setSelectedTestSuite(null);
            setSelectedTestCase(null);
          }}
        />
       
        <SidebarInset className="flex-1 min-w-0">
          <motion.div
            className="sticky top-0 z-20 border-b border-border/40 glass-effect"
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ type: 'spring', stiffness: 120, damping: 14 }}
          >
            <div className="px-4 sm:px-6 py-2.5">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <SidebarTrigger className="hover:bg-secondary/50 transition-colors rounded-lg flex-shrink-0" />
                  <div className="flex items-center min-w-0">
                    <img
                      src={LogoImage}
                      alt="QA-talyst Logo"
                      className="h-10 w-auto max-w-[50vw] object-contain md:h-12 md:max-w-[320px] lg:max-w-[360px]"
                    />
                  </div>
                </div>
                <div className="flex items-center gap-2.5 flex-shrink-0">
                  <div className="glass-card px-3 py-1.5 rounded-lg hidden lg:flex items-center gap-2 text-xs text-muted-foreground">
                    <Database className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400" />
                    <span className="font-medium">Automation DB</span>
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-50" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-green-500" />
                    </span>
                  </div>
                  <button
                    onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
                    className="p-2 rounded-lg hover:bg-secondary/60 transition-colors border border-border/30"
                    title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
                    aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
                  >
                    {theme === 'dark' ? (
                      <Sun className="w-4 h-4 text-amber-500" />
                    ) : (
                      <Moon className="w-4 h-4 text-indigo-500" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          </motion.div>
 
          {/* Main Content */}
          <AnimatePresence mode="wait">
            <motion.div
              key={currentView}
              className="w-full"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            >
              {renderCurrentContent()}
            </motion.div>
          </AnimatePresence>

          {currentView !== 'ai-assist' && (
            <button
              type="button"
              onClick={openAIAssist}
              className="fixed bottom-6 right-6 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-gradient-to-br from-purple-600 to-cyan-500 text-white shadow-xl shadow-purple-500/25 ring-1 ring-white/20 transition-all duration-200 hover:scale-105 hover:shadow-2xl hover:shadow-cyan-500/25 focus:outline-none focus:ring-2 focus:ring-cyan-400 focus:ring-offset-2 focus:ring-offset-background"
              title="Open AI Assist"
              aria-label="Open AI Assist"
            >
              <Brain className="h-6 w-6" />
            </button>
          )}
        </SidebarInset>
      </div>
    </SidebarProvider>
  );
};
 
export default Index;
