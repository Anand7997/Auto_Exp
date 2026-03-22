import React, { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Progress } from '@/components/ui/progress';
import { Slider } from '@/components/ui/slider';
import { Switch } from '@/components/ui/switch';
import {
  ClipboardList,
  Shield,
  Lightbulb,
  Code2,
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
} from 'lucide-react';

// Import existing components that will be used in each tab
import AutomationPlanningDashboard from './AutomationPlanningDashboard';
import AutomationDevelopmentDashboard from './AutomationDevelopmentDashboard';
import TestExecutionDashboard from './TestExecutionDashboard';
import ReportingDashboard from './ReportingDashboard';
import RequirementsAnalysisDashboard from './RequirementsAnalysisDashboard';
import AuthDashboard from './AuthDashboard';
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

type TabType = 'Home' | 'auth' | 'requirements' | 'planning' | 'development' | 'execution' | 'reporting' | 'maintenance';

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
      case 'reporting':
        if (!reportingAuth.authorized && !reportingAuth.loading) {
          return renderUnauthorizedContent('Reporting');
        }
        return <ReportingDashboard />;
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
        desc: 'Execute test suites and monitor test runs in real-time',
        authorized: testLabAuth.authorized, loading: testLabAuth.loading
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
      <div className="space-y-8">
        {/* Hero Section */}
        <div className="relative overflow-hidden rounded-2xl glass-card p-8 animate-slide-up">
          <div className="absolute inset-0 bg-gradient-to-r from-purple-600/10 via-transparent to-cyan-600/10" />
          <div className="absolute top-0 right-0 w-64 h-64 bg-purple-600/10 rounded-full blur-[80px]" />
          <div className="absolute bottom-0 left-0 w-48 h-48 bg-cyan-600/10 rounded-full blur-[60px]" />
          
          <div className="relative z-10 flex items-center justify-between flex-wrap gap-6">
            <div className="space-y-3">
              <div className="flex items-center gap-3">
                <div className="relative">
                  <div className="absolute inset-0 bg-purple-600/30 rounded-xl blur-md animate-pulse-glow" />
                  <div className="relative w-12 h-12 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-xl flex items-center justify-center">
                    <Rocket className="w-6 h-6 text-white" />
                  </div>
                </div>
                <div>
                  <h1 className="text-3xl md:text-4xl font-black gradient-text tracking-tight">
                    Automation Pro Suite
                  </h1>
                  <p className="text-muted-foreground text-sm mt-1">
                    Comprehensive Test Automation Lifecycle Management
                  </p>
                </div>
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
        </div>

        {/* Phase Navigation Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {phases.map((phase, index) => {
            const Icon = phase.icon;
            const isDisabled = phase.loading || !phase.authorized;
            
            return (
              <div 
                key={phase.key}
                className={`animate-slide-up stagger-${index + 1}`}
              >
                <Card
                  className={`group relative overflow-hidden transition-all duration-500 border ${phase.borderColor} bg-card/50 backdrop-blur-sm hover-lift card-shine cursor-pointer ${
                    isDisabled ? 'opacity-40 cursor-not-allowed' : ''
                  } ${phase.glow} shadow-lg hover:shadow-xl`}
                  onClick={() => {
                    if (!isDisabled) {
                      setActiveTab(phase.key as TabType);
                    }
                  }}
                >
                  {/* Gradient top line */}
                  <div className={`h-[2px] bg-gradient-to-r ${phase.gradient}`} />
                  
                  {/* Hover glow effect */}
                  <div className={`absolute inset-0 bg-gradient-to-br ${phase.gradient} opacity-0 group-hover:opacity-[0.04] transition-opacity duration-500`} />
                  
                  <CardHeader className="pb-3 relative z-10">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-3">
                        <div className={`relative w-11 h-11 ${phase.iconBg} rounded-xl flex items-center justify-center shadow-lg group-hover:scale-110 transition-transform duration-300`}>
                          <Icon className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <CardTitle className="text-base font-bold text-foreground group-hover:text-foreground transition-colors">{phase.label}</CardTitle>
                        </div>
                      </div>
                      {!phase.authorized && !phase.loading && (
                        <Lock className="w-4 h-4 text-muted-foreground/50" />
                      )}
                    </div>
                  </CardHeader>
                  <CardContent className="relative z-10">
                    <p className="text-muted-foreground text-sm mb-4 leading-relaxed">
                      {phase.desc}
                    </p>
                    <div className="flex items-center justify-between">
                      <Badge variant="outline" className={`text-xs font-medium ${phase.badgeColor} border`}>
                        {phase.badge}
                      </Badge>
                      <ChevronRight className={`w-4 h-4 text-muted-foreground group-hover:translate-x-1 group-hover:text-foreground transition-all duration-300`} />
                    </div>
                  </CardContent>
                </Card>
              </div>
            );
          })}
        </div>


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
    <div className="space-y-6 animate-scale-in">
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
    </div>
  );

  return (
    <div className="min-h-screen mesh-gradient">
      <div className="container mx-auto px-6 py-8">
        {/* Top Navigation Tabs */}
        <div className="mb-8 animate-slide-down">
          <div className="flex flex-wrap gap-2 glass-card p-2 rounded-xl">
            {[
              { key: 'Home', label: 'Home', icon: Target },
              { key: 'auth', label: 'AUTH', icon: Shield },
              { key: 'requirements', label: 'Requirements & Feasibility', icon: ClipboardList },
              { key: 'planning', label: 'Automation Planning', icon: Lightbulb },
              { key: 'development', label: 'Automation Development', icon: Code2 },
              { key: 'execution', label: 'Test Execution', icon: Play },
              { key: 'reporting', label: 'Reporting', icon: BarChart3 },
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
              } else if (key === 'reporting') {
                isAuthorized = reportingAuth.authorized;
                isLoading = reportingAuth.loading;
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
                  className={`flex items-center space-x-2 text-sm rounded-lg transition-all duration-300 ${
                    activeTab === key
                      ? 'bg-gradient-to-r from-purple-600 to-violet-600 text-white shadow-lg shadow-purple-500/25 hover:shadow-purple-500/40'
                      : isLoading
                        ? 'text-muted-foreground cursor-wait'
                        : !isAuthorized
                          ? 'text-red-500/60 cursor-not-allowed'
                          : 'text-muted-foreground hover:text-foreground hover:bg-secondary/50'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span className="hidden sm:inline">{label}</span>
                  {!isAuthorized && !isLoading && <Lock className="w-3.5 h-3.5" />}
                </Button>
              );
            })}
          </div>
        </div>

        {/* Tab Content */}
        <div className="w-full">
          {renderTabContent()}
        </div>
      </div>
    </div>
  );
};

export default MainDashboard;
