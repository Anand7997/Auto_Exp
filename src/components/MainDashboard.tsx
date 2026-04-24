import React, { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Progress } from '@/components/ui/progress';
import { Slider } from '@/components/ui/slider';
import { Switch } from '@/components/ui/switch';
import { motion, AnimatePresence } from '@/components/ui/motion';
import {
  ClipboardList,
  Shield,
  Lightbulb,
  Code2,
  Bug,
  Play,
  BarChart3,
  Settings,
  ArrowRight,
  Target,
  Users,
  AlertTriangle,
  Lock,
  Zap,
  Sparkles,
  Activity,
  TrendingUp,
  Cpu,
  Globe,
  Rocket,
  ChevronRight,
  Wand2,
} from 'lucide-react';

// Import existing components that will be used in each tab
import AutomationPlanningDashboard from './AutomationPlanningDashboard';
import AutomationDevelopmentDashboard from './AutomationDevelopmentDashboard';
import TestExecutionDashboard from './TestExecutionDashboard';
import ReportingDashboard from './ReportingDashboard';
import RequirementsAnalysisDashboard from './RequirementsAnalysisDashboard';
import AuthDashboard from './AuthDashboard';
import AIWorkflowGeneration from './AIWorkflowGeneration';
import ExecutionDebugger from './ExecutionDebugger';
import { MaintenanceDashboard } from './MaintenanceDashboard';
import { useAuthorization } from '@/hooks/useAuthorization';
import { getStoredUser } from '@/auth/session';


interface User {
  id: number;
  username: string;
  email: string;
  role?: string;
  status?: string;
  last_login?: string;
}

interface MainDashboardProps {
  onFunctionSelect?: (func: any) => void;
}

type TabType =
  | 'Home'
  | 'auth'
  | 'requirements'
  | 'planning'
  | 'development'
  | 'ai-workflow'
  | 'execution'
  | 'debugging'
  | 'reporting'
  | 'maintenance';

const MainDashboard: React.FC<MainDashboardProps> = ({ onFunctionSelect }) => {
  const [activeTab, setActiveTab] = useState<TabType>('Home');
  const [navigationData, setNavigationData] = useState<any>(null);
  const [currentUser, setCurrentUser] = useState<User | null>(null);

  // Authorization checks for each function
  const adminUsersAuth = useAuthorization('admin_users');
  const adminPermissionsAuth = useAuthorization('admin_permissions');
  const requirementsAuth = useAuthorization('requirements');
  const planningAuth = useAuthorization('planning');
  const developmentAuth = useAuthorization('development');
  const testLabAuth = useAuthorization('test_lab');
  const reportingAuth = useAuthorization('reporting');
  const maintenanceAuth = useAuthorization('maintenance');
  const authAuthorized = adminUsersAuth.authorized || adminPermissionsAuth.authorized;
  const authLoading = adminUsersAuth.loading || adminPermissionsAuth.loading;

  // Load current user from session
  useEffect(() => {
    const storedUser = getStoredUser();
    if (storedUser) {
      setCurrentUser(storedUser);
    }
  }, []);

  // Listen for navigation events from development dashboard
  React.useEffect(() => {
    const handleNavigateToPlanning = (event: any) => {
      setActiveTab('planning');
      if (event.detail) {
        setNavigationData(event.detail);
      }
    };

    window.addEventListener('navigateToPlanning', handleNavigateToPlanning);
    return () => {
      window.removeEventListener('navigateToPlanning', handleNavigateToPlanning);
    };
  }, []);

  const renderTabContent = () => {
    switch (activeTab) {
      case 'Home':
        return renderHomeContent();
      case 'auth':
        if (!authAuthorized && !authLoading) {
          return renderUnauthorizedContent('AUTH');
        }
        return renderAuthContent();
      case 'requirements':
        if (!requirementsAuth.authorized && !requirementsAuth.loading) {
          return renderUnauthorizedContent('Requirements & Feasibility Analysis');
        }
        return renderRequirementsContent();
      case 'planning':
        if (!planningAuth.authorized && !planningAuth.loading) {
          return renderUnauthorizedContent('Automation Planning');
        }
        return <AutomationPlanningDashboard onBack={() => setActiveTab('Home')} navigationData={navigationData} />;
      case 'development':
        if (!developmentAuth.authorized && !developmentAuth.loading) {
          return renderUnauthorizedContent('Automation Development');
        }
        return <AutomationDevelopmentDashboard onBack={() => setActiveTab('Home')} />;
      case 'execution':
        if (!testLabAuth.authorized && !testLabAuth.loading) {
          return renderUnauthorizedContent('Test Lab');
        }
        return <TestExecutionDashboard />;
      case 'debugging':
        return <ExecutionDebugger onBack={() => setActiveTab('Home')} />;
      case 'reporting':
        if (!reportingAuth.authorized && !reportingAuth.loading) {
          return renderUnauthorizedContent('Reporting');
        }
        return <ReportingDashboard />;
      case 'ai-workflow':
        return <AIWorkflowGeneration onBack={() => setActiveTab('Home')} />;
      case 'maintenance':
        if (!maintenanceAuth.authorized && !maintenanceAuth.loading) {
          return renderUnauthorizedContent('Maintenance');
        }
        return renderMaintenanceContent();
      default:
        return renderHomeContent();
    }
  };

  const renderHomeContent = () => {
    const phases = [
      { 
        key: 'auth', label: 'AUTH', icon: Shield, 
        gradient: 'from-indigo-600 via-purple-600 to-violet-600',
        glow: 'shadow-indigo-500/20 hover:shadow-indigo-500/40',
        borderColor: 'border-indigo-500/30',
        iconBg: 'bg-indigo-600',
        badge: 'Admin', badgeColor: 'bg-indigo-500/15 text-indigo-700 border-indigo-500/30',
        desc: 'Manage user access, permissions, and ownership controls',
        authorized: authAuthorized, loading: authLoading
      },
      {
        key: 'requirements', label: 'Requirements & Feasibility', icon: ClipboardList,
        gradient: 'from-blue-600 via-cyan-600 to-teal-600',
        glow: 'shadow-cyan-500/20 hover:shadow-cyan-500/40',
        borderColor: 'border-cyan-500/30',
        iconBg: 'bg-cyan-600',
        badge: 'Phase 1', badgeColor: 'bg-cyan-500/15 text-cyan-700 border-cyan-500/30',
        desc: 'Define requirements and assess automation feasibility',
        authorized: requirementsAuth.authorized, loading: requirementsAuth.loading
      },
      {
        key: 'planning', label: 'Automation Planning', icon: Lightbulb,
        gradient: 'from-emerald-600 via-green-600 to-teal-600',
        glow: 'shadow-emerald-500/20 hover:shadow-emerald-500/40',
        borderColor: 'border-emerald-500/30',
        iconBg: 'bg-emerald-600',
        badge: 'Phase 2', badgeColor: 'bg-emerald-500/15 text-emerald-700 border-emerald-500/30',
        desc: 'Create projects, define modules, and organize test structures',
        authorized: planningAuth.authorized, loading: planningAuth.loading
      },
      {
        key: 'development', label: 'Automation Development', icon: Code2,
        gradient: 'from-violet-600 via-purple-600 to-fuchsia-600',
        glow: 'shadow-violet-500/20 hover:shadow-violet-500/40',
        borderColor: 'border-violet-500/30',
        iconBg: 'bg-violet-600',
        badge: 'Phase 3', badgeColor: 'bg-violet-500/15 text-violet-700 border-violet-500/30',
        desc: 'Build test steps, create scripts, and develop test cases',
        authorized: developmentAuth.authorized, loading: developmentAuth.loading
      },
      {
        key: 'execution', label: 'Test Lab', icon: Play,
        gradient: 'from-orange-600 via-amber-600 to-yellow-600',
        glow: 'shadow-orange-500/20 hover:shadow-orange-500/40',
        borderColor: 'border-orange-500/30',
        iconBg: 'bg-orange-600',
        badge: 'Phase 4', badgeColor: 'bg-orange-500/15 text-orange-700 border-orange-500/30',
        desc: 'Queue test suites and manage execution-lab capacity',
        authorized: testLabAuth.authorized, loading: testLabAuth.loading
      },
      {
        key: 'debugging', label: 'Debug Analysis', icon: Bug,
        gradient: 'from-slate-900 via-slate-700 to-slate-500',
        glow: 'shadow-slate-500/20 hover:shadow-slate-500/40',
        borderColor: 'border-slate-500/30',
        iconBg: 'bg-slate-800',
        badge: 'Debugger', badgeColor: 'bg-slate-500/15 text-slate-700 border-slate-500/30',
        desc: 'Inspect raw logs, trace failures, preview code fixes, apply patches, and rerun failed steps',
        authorized: true, loading: false
      },
      {
        key: 'reporting', label: 'Reporting', icon: BarChart3,
        gradient: 'from-cyan-600 via-sky-600 to-blue-600',
        glow: 'shadow-sky-500/20 hover:shadow-sky-500/40',
        borderColor: 'border-sky-500/30',
        iconBg: 'bg-sky-600',
        badge: 'Phase 5', badgeColor: 'bg-sky-500/15 text-sky-700 border-sky-500/30',
        desc: 'View results, generate reports, and analyze outcomes',
        authorized: reportingAuth.authorized, loading: reportingAuth.loading
      },
      {
        key: 'ai-workflow', label: 'AI Workflow Generation', icon: Wand2,
        gradient: 'from-pink-600 via-fuchsia-600 to-purple-600',
        glow: 'shadow-fuchsia-500/20 hover:shadow-fuchsia-500/40',
        borderColor: 'border-fuchsia-500/30',
        iconBg: 'bg-fuchsia-600',
        badge: 'AI', badgeColor: 'bg-fuchsia-500/15 text-fuchsia-700 border-fuchsia-500/30',
        desc: 'AI-powered test case and step generation from natural language or BRD documents',
        authorized: true, loading: false
      },
      {
        key: 'maintenance', label: 'Maintenance', icon: Settings,
        gradient: 'from-rose-600 via-pink-600 to-fuchsia-600',
        glow: 'shadow-rose-500/20 hover:shadow-rose-500/40',
        borderColor: 'border-rose-500/30',
        iconBg: 'bg-rose-600',
        badge: 'Phase 6', badgeColor: 'bg-rose-500/15 text-rose-700 border-rose-500/30',
        desc: 'Update tests, maintain scripts, and optimize framework',
        authorized: maintenanceAuth.authorized, loading: maintenanceAuth.loading
      }
    ];

    return (
      <div className="space-y-6">
        {/* Hero Section */}
        <motion.div
          className="relative overflow-hidden rounded-2xl glass-card p-6 md:p-8"
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: 'spring', stiffness: 120, damping: 14 }}
        >
          <div className="absolute inset-0 bg-gradient-to-br from-purple-600/8 via-transparent to-cyan-600/8" />
          <div className="absolute -top-20 -right-20 w-64 h-64 bg-purple-600/8 rounded-full blur-[80px]" />
          <div className="absolute -bottom-20 -left-20 w-48 h-48 bg-cyan-600/8 rounded-full blur-[60px]" />
          
          <div className="relative z-10 flex items-center justify-between flex-wrap gap-4">
            <div className="flex items-center gap-4">
              <div className="relative flex-shrink-0">
                <div className="absolute -inset-1 bg-purple-600/20 rounded-xl blur-lg" />
                <div className="relative w-12 h-12 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-xl flex items-center justify-center shadow-lg shadow-purple-500/20">
                  <Rocket className="w-6 h-6 text-white" />
                </div>
              </div>
              <div>
                <h1 className="text-2xl md:text-3xl font-extrabold gradient-text tracking-tight leading-tight">
                  Automation Pro Suite
                </h1>
                <p className="text-muted-foreground text-sm mt-0.5">
                  Comprehensive Test Automation Lifecycle Management
                </p>
              </div>
            </div>

            {/* User dashboard link */}
            {currentUser && (
              <Button
                onClick={() => window.location.href = `${window.location.origin}/dashboard`}
                className="bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/25 hover:shadow-purple-500/40 transition-all duration-300 rounded-xl px-6"
              >
                <Users className="w-4 h-4 mr-2" />
                My Dashboard
              </Button>
            )}
          </div>
        </motion.div>

        {/* Phase Navigation Cards */}
        <motion.div
          className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4"
          initial="hidden"
          animate="visible"
          variants={{ hidden: {}, visible: { transition: { staggerChildren: 0.06, delayChildren: 0.15 } } }}
        >
          {phases.map((phase, index) => {
            const Icon = phase.icon;
            const isDisabled = phase.loading || !phase.authorized;
            
            return (
              <motion.div
                key={phase.key}
                variants={{ hidden: { opacity: 0, y: 20 }, visible: { opacity: 1, y: 0 } }}
                transition={{ type: 'spring', stiffness: 180, damping: 18 }}
                whileHover={!isDisabled ? { y: -4, scale: 1.015 } : undefined}
                whileTap={!isDisabled ? { scale: 0.98 } : undefined}
              >
                <Card
                  className={`group relative overflow-hidden transition-all duration-300 border ${phase.borderColor} bg-card/80 backdrop-blur-sm cursor-pointer ${
                    isDisabled ? 'opacity-40 cursor-not-allowed' : 'hover:shadow-lg hover:-translate-y-0.5'
                  } shadow-sm`}
                  onClick={() => {
                    if (!isDisabled) {
                      setActiveTab(phase.key as TabType);
                    }
                  }}
                >
                  {/* Gradient top line */}
                  <div className={`h-[2px] bg-gradient-to-r ${phase.gradient}`} />
                  
                  {/* Subtle hover background */}
                  <div className={`absolute inset-0 bg-gradient-to-br ${phase.gradient} opacity-0 group-hover:opacity-[0.03] transition-opacity duration-300`} />
                  
                  <CardHeader className="pb-2 relative z-10">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className={`relative w-10 h-10 ${phase.iconBg} rounded-xl flex items-center justify-center shadow-md group-hover:scale-105 transition-transform duration-200`}>
                          <Icon className="w-[18px] h-[18px] text-white" />
                        </div>
                        <CardTitle className="text-sm font-bold text-foreground">{phase.label}</CardTitle>
                      </div>
                      {!phase.authorized && !phase.loading && (
                        <Lock className="w-3.5 h-3.5 text-muted-foreground/40" />
                      )}
                    </div>
                  </CardHeader>
                  <CardContent className="relative z-10 pt-0">
                    <p className="text-muted-foreground text-xs mb-3 leading-relaxed line-clamp-2">
                      {phase.desc}
                    </p>
                    <div className="flex items-center justify-between">
                      <Badge variant="outline" className={`text-[10px] font-medium ${phase.badgeColor} border px-2 py-0`}>
                        {phase.badge}
                      </Badge>
                      <ChevronRight className="w-3.5 h-3.5 text-muted-foreground/40 group-hover:translate-x-0.5 group-hover:text-muted-foreground transition-all duration-200" />
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            );
          })}
        </motion.div>


      </div>
    );
  };

  const renderAuthContent = () => (
    <div className="space-y-6">
      <AuthDashboard onBack={() => setActiveTab('Home')} onFunctionSelect={onFunctionSelect} />
    </div>
  );

  const renderRequirementsContent = () => (
    <div className="space-y-6">
      <RequirementsAnalysisDashboard onBack={() => setActiveTab('Home')} />
    </div>
  );

  const renderMaintenanceContent = () => (
    <div className="space-y-6">
      <MaintenanceDashboard />
    </div>
  );

  const renderUnauthorizedContent = (functionName: string) => (
    <motion.div
      className="space-y-6"
      initial={{ opacity: 0, scale: 0.96 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ type: 'spring', stiffness: 200, damping: 20 }}
    >
      <Card className="glass-card border-red-500/20 overflow-hidden">
        <div className="h-[2px] bg-gradient-to-r from-red-600 to-orange-600" />
        <CardHeader>
          <CardTitle className="text-2xl text-red-600 flex items-center">
            <AlertTriangle className="w-6 h-6 mr-2" />
            Access Denied
          </CardTitle>
          <p className="text-red-500/80">You do not have permission to access this function</p>
        </CardHeader>
        <CardContent className="space-y-6">
          <Alert variant="destructive" className="border-red-500/30 bg-red-500/10">
            <AlertTriangle className="h-4 w-4" />
            <AlertDescription>
              You are not authorized to access the <strong>{functionName}</strong> function.
              Please contact your administrator to request access.
            </AlertDescription>
          </Alert>
          <div className="text-center py-8">
            <p className="text-muted-foreground mb-4">
              Only users assigned to this function by an administrator can access it.
            </p>
            <Button
              onClick={() => setActiveTab('Home')}
              className="bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/25 rounded-xl"
            >
              Back to Home
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );

  return (
    <div className="min-h-screen">
      <div className="container mx-auto px-4 sm:px-6 py-6">
        {/* Top Navigation Tabs */}
        <motion.div
          className="mb-6"
          initial={{ opacity: 0, y: -16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: 'spring', stiffness: 120, damping: 14 }}
        >
          <div className="flex flex-wrap gap-1.5 glass-card p-1.5 rounded-xl overflow-x-auto scrollbar-hide">
            {[
              { key: 'Home', label: 'Home', icon: Target },
              { key: 'auth', label: 'AUTH', icon: Shield },
              { key: 'requirements', label: 'Requirements', icon: ClipboardList },
              { key: 'planning', label: 'Planning', icon: Lightbulb },
              { key: 'development', label: 'Development', icon: Code2 },
              { key: 'execution', label: 'Test Lab', icon: Play },
              { key: 'debugging', label: 'Debug Analysis', icon: Bug },
              { key: 'reporting', label: 'Reports', icon: BarChart3 },
              { key: 'ai-workflow', label: 'AI Workflow', icon: Wand2 },
              { key: 'maintenance', label: 'Maintenance', icon: Settings }
            ].map(({ key, label, icon: Icon }) => {
              // Check authorization for each tab
              let isAuthorized = true;
              let isLoading = false;

              if (key === 'auth') {
                isAuthorized = authAuthorized;
                isLoading = authLoading;
              } else if (key === 'requirements') {
                isAuthorized = requirementsAuth.authorized;
                isLoading = requirementsAuth.loading;
              } else if (key === 'planning') {
                isAuthorized = planningAuth.authorized;
                isLoading = planningAuth.loading;
              } else if (key === 'development') {
                isAuthorized = developmentAuth.authorized;
                isLoading = developmentAuth.loading;
              } else if (key === 'execution') {
                isAuthorized = testLabAuth.authorized;
                isLoading = testLabAuth.loading;
              } else if (key === 'debugging') {
                isAuthorized = true;
                isLoading = false;
              } else if (key === 'reporting') {
                isAuthorized = reportingAuth.authorized;
                isLoading = reportingAuth.loading;
              } else if (key === 'ai-workflow') {
                isAuthorized = true;
                isLoading = false;
              } else if (key === 'maintenance') {
                isAuthorized = maintenanceAuth.authorized;
                isLoading = maintenanceAuth.loading;
              }

              return (
                <Button
                  key={key}
                  variant={activeTab === key ? 'default' : 'ghost'}
                  onClick={() => {
                    if (!isLoading && isAuthorized) {
                      setActiveTab(key as TabType);
                    }
                  }}
                  disabled={isLoading || !isAuthorized}
                  className={`flex items-center gap-1.5 text-xs sm:text-sm rounded-lg transition-all duration-200 h-8 px-3 ${
                    activeTab === key
                      ? 'bg-gradient-to-r from-purple-600 to-violet-600 text-white shadow-md shadow-purple-500/20'
                      : isLoading
                        ? 'text-muted-foreground cursor-wait'
                        : !isAuthorized
                          ? 'text-muted-foreground/40 cursor-not-allowed'
                          : 'text-muted-foreground hover:text-foreground hover:bg-secondary/50'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 flex-shrink-0" />
                  <span className="hidden sm:inline whitespace-nowrap">{label}</span>
                  {!isAuthorized && !isLoading && <Lock className="w-3 h-3 opacity-50" />}
                </Button>
              );
            })}
          </div>
        </motion.div>

        {/* Tab Content */}
        <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            className="w-full"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ type: 'spring', stiffness: 200, damping: 22 }}
          >
            {renderTabContent()}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
};

export default MainDashboard;
