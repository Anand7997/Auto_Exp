import React, { useMemo, useState, useEffect } from 'react';
import {
  Sidebar,
  SidebarContent,
  SidebarHeader,
  SidebarRail,
  useSidebar,
} from '@/components/ui/sidebar';
import {
  Activity,
  BarChart,
  BarChart3,
  Bug,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Code,
  Database,
  FileSearch,
  FileText,
  FolderOpen,
  History,
  Home,
  LayoutDashboard,
  List,
  Moon,
  Play,
  RefreshCw,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Sparkles,
  Sun,
  Target,
  TestTube,
  TrendingUp,
  Upload,
  UserCircle2,
  Users,
  Wand2,
  Zap,
  type LucideIcon,
} from 'lucide-react';
import { useTheme } from 'next-themes';
import { cn } from '@/lib/utils';
import { buildApiUrl } from '@/config/api';
import { getAccessToken } from '@/auth/session';
import SettingsPanel from './SettingsPanel';

interface SidebarAction {
  id: string;
  title: string;
  icon: LucideIcon;
}

interface SidebarSection {
  id: string;
  title: string;
  shortTitle: string;
  group: string;
  icon: LucideIcon;
  railIcon: LucideIcon;
  isPlaceholder: boolean;
  quickActions: SidebarAction[];
}

const automationSections: SidebarSection[] = [
  {
    id: 'auth',
    title: 'Access Control and Authorization',
    shortTitle: 'Access Control',
    group: 'Dashboard Types',
    icon: Shield,
    railIcon: Shield,
    isPlaceholder: false,
    quickActions: [
      { id: 'authorize-users', title: 'Authorize Users', icon: Users },
      { id: 'authorize-functions', title: 'Authorize Functions', icon: Settings },
      { id: 'assigning-tests', title: 'Assign Tests', icon: ShieldCheck },
    ],
  },
  {
    id: 'requirements',
    title: 'Requirement and Feasibility Analysis',
    shortTitle: 'Requirements & Feasibility',
    group: 'Dashboard Types',
    icon: FileSearch,
    railIcon: LayoutDashboard,
    isPlaceholder: false,
    quickActions: [
      { id: 'brd-upload', title: 'Upload Document', icon: Upload },
      { id: 'feasibility-analysis', title: 'Feasibility Analysis', icon: ShieldCheck },
    ],
  },
  {
    id: 'planning',
    title: 'Automation Planning',
    shortTitle: 'Automation Planning',
    group: 'Dashboard Types',
    icon: Target,
    railIcon: Database,
    isPlaceholder: false,
    quickActions: [
      { id: 'projects', title: 'Projects', icon: Database },
      { id: 'modules', title: 'Modules', icon: TestTube },
      { id: 'test-cases', title: 'Test Cases', icon: FileText },
      { id: 'test-steps', title: 'Test Steps', icon: List },
    ],
  },
  {
    id: 'development',
    title: 'Automation Development',
    shortTitle: 'Automation Development',
    group: 'Dashboard Types',
    icon: Code,
    railIcon: Code,
    isPlaceholder: false,
    quickActions: [
      { id: 'dev-projects', title: 'Projects', icon: Database },
      { id: 'dev-modules', title: 'Modules', icon: TestTube },
      { id: 'dev-test-cases', title: 'Test Cases', icon: FileText },
      { id: 'dev-test-steps', title: 'Test Steps', icon: List },
    ],
  },
  {
    id: 'artificial-intelligence',
    title: 'Artificial Intelligence',
    shortTitle: 'AI',
    group: 'Dashboard Types',
    icon: Sparkles,
    railIcon: Sparkles,
    isPlaceholder: false,
    quickActions: [
      { id: 'ai-generate', title: 'AI Workflow Generation', icon: Wand2 },
      { id: 'debug-analysis', title: 'Debug Analysis', icon: Bug },
    ],
  },
  {
    id: 'execution',
    title: 'Test Lab',
    shortTitle: 'Test Lab',
    group: 'Report Summaries',
    icon: Play,
    railIcon: Play,
    isPlaceholder: false,
    quickActions: [
      { id: 'test-suite', title: 'Test Suite', icon: TestTube },
      { id: 'run-execution', title: 'Execute Tests', icon: Activity },
      { id: 'queued-lab', title: 'Queued Lab', icon: Clock },
    ],
  },
  {
    id: 'reporting',
    title: 'Reporting',
    shortTitle: 'Reporting',
    group: 'Report Summaries',
    icon: BarChart3,
    railIcon: BarChart,
    isPlaceholder: false,
    quickActions: [
      { id: 'execution-history', title: 'Execution History', icon: History },
      { id: 'allure-reports', title: 'Allure Reports', icon: FileText },
      { id: 'analytics', title: 'Analytics', icon: TrendingUp },
      { id: 'coverage-stability', title: 'Coverage & Stability', icon: ShieldCheck },
    ],
  },
  {
    id: 'maintenance',
    title: 'Maintenance',
    shortTitle: 'Maintenance',
    group: 'Business Intelligence',
    icon: Settings,
    railIcon: Settings,
    isPlaceholder: false,
    quickActions: [
      { id: 'system-health', title: 'System Health', icon: Activity },
      { id: 'asset-management', title: 'Asset Management', icon: FolderOpen },
      { id: 'optimization', title: 'Optimization', icon: Zap },
      { id: 'scheduling', title: 'Maintenance Scheduling', icon: Clock },
      { id: 'security', title: 'Security & Compliance', icon: Shield },
      { id: 'troubleshooting', title: 'Diagnostics', icon: Bug },
      { id: 'cleanup', title: 'Cleanup Tools', icon: RefreshCw },
      { id: 'backup', title: 'Backup & Recovery', icon: Database },
    ],
  },
];

interface NavigationFlow {
  currentStep: number;
  sectionId: string;
  steps: string[];
}

interface ProfessionalSidebarProps {
  onSectionAction?: (sectionId: string, actionId: string) => void;
  onQuickAction?: (actionId: string) => void;
  navigationFlow?: NavigationFlow;
  onSectionSelect?: (sectionId: string) => void;
  onHomeClick?: () => void;
}

export function ProfessionalSidebar({
  onSectionAction,
  onQuickAction,
  navigationFlow,
  onSectionSelect,
  onHomeClick,
}: ProfessionalSidebarProps) {
  const { state, toggleSidebar, isMobile } = useSidebar();
  const { resolvedTheme, setTheme } = useTheme();
  const isCollapsed = state === 'collapsed' && !isMobile;
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedSections, setExpandedSections] = useState<string[]>([]);
  const [activeSectionId, setActiveSectionId] = useState<string>('');
  const [activeActionId, setActiveActionId] = useState<string>('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [pendingUserCount, setPendingUserCount] = useState(0);
  const [queuedTestCount, setQueuedTestCount] = useState(0);

  useEffect(() => {
    const fetchBadges = async () => {
      try {
        const token = getAccessToken();
        const headers: Record<string, string> = {};
        if (token) headers['Authorization'] = `Bearer ${token}`;

        const [usersRes, queueRes] = await Promise.all([
          fetch(buildApiUrl('/api/users?status=Pending'), { headers }).catch(() => null),
          fetch(buildApiUrl('/api/execution/lab/queued-testcases'), { headers }).catch(() => null),
        ]);

        if (usersRes?.ok) {
          const data = await usersRes.json();
          setPendingUserCount(Array.isArray(data) ? data.filter((u: any) => u.status === 'Pending').length : 0);
        }
        if (queueRes?.ok) {
          const data = await queueRes.json();
          const items = data?.queued_testcases ?? data ?? [];
          setQueuedTestCount(Array.isArray(items) ? items.length : 0);
        }
      } catch { /* ignore */ }
    };

    void fetchBadges();
    const id = setInterval(() => void fetchBadges(), 60_000);
    return () => clearInterval(id);
  }, []);

  const groupedSections = useMemo(() => {
    const normalizedQuery = searchQuery.trim().toLowerCase();

    const filteredSections = automationSections.filter((section) => {
      if (!normalizedQuery) {
        return true;
      }

      return (
        section.title.toLowerCase().includes(normalizedQuery) ||
        section.shortTitle.toLowerCase().includes(normalizedQuery) ||
        section.quickActions.some((action) => action.title.toLowerCase().includes(normalizedQuery))
      );
    });

    return filteredSections.reduce<Record<string, SidebarSection[]>>((groups, section) => {
      if (!groups[section.group]) {
        groups[section.group] = [];
      }

      groups[section.group].push(section);
      return groups;
    }, {});
  }, [searchQuery]);

  const handleHomeClick = () => {
    setActiveSectionId('');
    setActiveActionId('');
    setExpandedSections([]);
    onHomeClick?.();
  };

  const toggleSection = (sectionId: string) => {
    setExpandedSections((previous) =>
      previous.includes(sectionId)
        ? previous.filter((id) => id !== sectionId)
        : [...previous, sectionId]
    );
  };

  const handleSectionClick = (sectionId: string) => {
    setActiveSectionId(sectionId);
    setActiveActionId('');
    onSectionSelect?.(sectionId);
  };

  const handleQuickActionClick = (sectionId: string, actionId: string) => {
    setActiveSectionId(sectionId);
    setActiveActionId(actionId);
    onSectionAction?.(sectionId, actionId);
    onQuickAction?.(actionId);
  };

  const toggleTheme = () => {
    setTheme(resolvedTheme === 'dark' ? 'light' : 'dark');
  };

  const railItems = automationSections.map((section) => ({
    id: section.id,
    icon: section.railIcon,
    label: section.shortTitle,
    active: activeSectionId === section.id,
    onClick: () => {
      handleSectionClick(section.id);
      if (!isCollapsed) {
        setExpandedSections((previous) =>
          previous.includes(section.id) ? previous : [...previous, section.id]
        );
      }
    },
  }));

  return (
    <Sidebar
      variant="inset"
      collapsible="icon"
      style={
        {
          '--sidebar-width': '22rem',
          '--sidebar-width-icon': '4.75rem',
        } as React.CSSProperties
      }
      className="border-r-0 p-0 [&_[data-sidebar=sidebar]]:overflow-hidden [&_[data-sidebar=sidebar]]:rounded-none [&_[data-sidebar=sidebar]]:bg-sidebar"
    >
      <div className="flex h-full w-full bg-sidebar text-sidebar-foreground">
        <div className="flex h-full w-[72px] flex-col items-center border-r border-sidebar-border bg-sidebar py-4">
          <button
            className="mb-5 flex h-11 w-11 items-center justify-center rounded-xl border border-sidebar-border bg-sidebar-accent text-sidebar-foreground transition hover:bg-sidebar-accent/80"
            onClick={handleHomeClick}
            title="Dashboard home"
          >
            <Home className="h-5 w-5" />
          </button>

          <div className="flex flex-1 flex-col items-center gap-3">
            {railItems.map((item) => (
              <button
                key={item.id}
                className={cn(
                  'flex h-10 w-10 items-center justify-center rounded-xl text-sidebar-foreground/65 transition',
                  'hover:bg-sidebar-accent hover:text-sidebar-foreground',
                  item.active && 'bg-sidebar-accent text-sidebar-foreground'
                )}
                onClick={item.onClick}
                title={item.label}
              >
                <item.icon className="h-[18px] w-[18px]" />
              </button>
            ))}
          </div>

          <div className="flex flex-col items-center gap-3">
            <button
              className="flex h-10 w-10 items-center justify-center rounded-xl text-sidebar-foreground/65 transition hover:bg-sidebar-accent hover:text-sidebar-foreground"
              onClick={toggleTheme}
              title={resolvedTheme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            >
              {resolvedTheme === 'dark' ? (
                <Sun className="h-[18px] w-[18px]" />
              ) : (
                <Moon className="h-[18px] w-[18px]" />
              )}
            </button>
            <button
              className="flex h-10 w-10 items-center justify-center rounded-xl text-sidebar-foreground/65 transition hover:bg-sidebar-accent hover:text-sidebar-foreground"
              title="Settings"
              onClick={() => setSettingsOpen(true)}
            >
              <Settings className="h-[18px] w-[18px]" />
            </button>
            <button
              className="flex h-10 w-10 items-center justify-center rounded-full border border-sidebar-border bg-sidebar-accent text-sidebar-foreground"
              onClick={() => {
                window.location.href = `${window.location.origin}/dashboard`;
              }}
              title="Profile"
              aria-label="Profile"
            >
              <UserCircle2 className="h-5 w-5" />
            </button>
          </div>
        </div>

        {!isCollapsed && (
          <div className="flex flex-1 bg-sidebar p-3">
            <div className="flex h-full w-full flex-col overflow-hidden rounded-[24px] border border-sidebar-border bg-sidebar shadow-[0_0_0_1px_hsl(var(--sidebar-border)/0.35)]">
              <SidebarHeader className="border-b border-sidebar-border bg-sidebar px-5 py-5">
                <div className="mb-4 flex items-center justify-between">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-sidebar-foreground">QA-talyst</div>
                    <div className="text-xs text-sidebar-foreground/55">Automation workspace</div>
                  </div>
                  <button
                    onClick={toggleSidebar}
                    className="flex h-9 w-9 items-center justify-center rounded-lg text-sidebar-foreground/50 transition hover:bg-sidebar-accent hover:text-sidebar-foreground"
                    title={isMobile ? 'Close sidebar' : 'Collapse sidebar'}
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                </div>

                <div className="relative">
                  <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-sidebar-foreground/40" />
                  <input
                    value={searchQuery}
                    onChange={(event) => setSearchQuery(event.target.value)}
                    placeholder="Search tasks, projects..."
                    className="h-12 w-full rounded-xl border border-sidebar-border bg-sidebar-accent pl-11 pr-4 text-sm text-sidebar-foreground outline-none placeholder:text-sidebar-foreground/45 focus:border-sidebar-ring"
                  />
                </div>
              </SidebarHeader>

              <SidebarContent className="space-y-8 overflow-y-auto bg-sidebar px-4 py-5">
                {Object.entries(groupedSections).map(([groupName, sections]) => (
                  <div key={groupName}>
                    <div className="px-3 text-sm font-medium text-sidebar-foreground/55">{groupName}</div>

                    <div className="mt-3 space-y-1.5">
                      {sections.map((section) => {
                        const isExpanded = expandedSections.includes(section.id);
                        const isActive = activeSectionId === section.id;

                        return (
                          <div key={section.id}>
                            <button
                              className={cn(
                                'flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left transition',
                                isActive
                                  ? 'bg-sidebar-accent text-sidebar-foreground'
                                  : 'text-sidebar-foreground/90 hover:bg-sidebar-accent/70 hover:text-sidebar-foreground'
                              )}
                              onClick={() => {
                                if (!section.isPlaceholder) {
                                  handleSectionClick(section.id);
                                  toggleSection(section.id);
                                }
                              }}
                              disabled={section.isPlaceholder}
                            >
                              <div
                                className={cn(
                                  'flex h-8 w-8 items-center justify-center rounded-lg',
                                  isActive
                                    ? 'bg-sidebar-background text-sidebar-foreground'
                                    : 'bg-transparent text-sidebar-foreground/70'
                                )}
                              >
                                <section.icon className="h-4 w-4" />
                              </div>
                              <div className="min-w-0 flex-1 pr-2 text-[1rem] font-semibold leading-5 flex items-center gap-2">
                                {section.shortTitle}
                                {section.id === 'auth' && pendingUserCount > 0 && (
                                  <span className="ml-auto flex h-4 min-w-[1rem] items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
                                    {pendingUserCount}
                                  </span>
                                )}
                                {section.id === 'execution' && queuedTestCount > 0 && (
                                  <span className="ml-auto flex h-4 min-w-[1rem] items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-primary-foreground">
                                    {queuedTestCount}
                                  </span>
                                )}
                              </div>
                              {section.quickActions.length > 0 &&
                                (isExpanded ? (
                                  <ChevronDown className="h-4 w-4 text-sidebar-foreground/55" />
                                ) : (
                                  <ChevronRight className="h-4 w-4 text-sidebar-foreground/55" />
                                ))}
                            </button>

                            {isExpanded && section.quickActions.length > 0 && (
                              <div className="ml-5 mt-1 space-y-1 border-l border-sidebar-border pl-4">
                                {section.quickActions.map((action, index) => {
                                  const isCurrentStep =
                                    navigationFlow?.sectionId === section.id &&
                                    navigationFlow.currentStep === index;
                                  const isCompleted =
                                    navigationFlow?.sectionId === section.id &&
                                    navigationFlow.currentStep > index;
                                  const isActionActive = activeActionId === action.id;

                                  return (
                                    <button
                                      key={action.id}
                                      className={cn(
                                        'flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm transition',
                                        isActionActive || isCurrentStep
                                          ? 'bg-sidebar-accent text-sidebar-foreground'
                                          : 'text-sidebar-foreground/70 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground',
                                        isCompleted && !isActionActive && 'text-sidebar-foreground/90'
                                      )}
                                      onClick={() => handleQuickActionClick(section.id, action.id)}
                                    >
                                      <div
                                        className={cn(
                                          'flex h-7 w-7 items-center justify-center rounded-md',
                                          isActionActive || isCurrentStep
                                            ? 'bg-sidebar-background'
                                            : 'bg-sidebar-background/70'
                                        )}
                                      >
                                        <action.icon className="h-3.5 w-3.5" />
                                      </div>
                                      <span className="truncate font-medium">{action.title}</span>
                                    </button>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}

                {Object.keys(groupedSections).length === 0 && (
                  <div className="rounded-xl border border-sidebar-border bg-sidebar-accent px-4 py-5 text-sm text-sidebar-foreground/60">
                    No matching sections found.
                  </div>
                )}
              </SidebarContent>
            </div>
          </div>
        )}
      </div>

      {isCollapsed && (
        <button
          onClick={toggleSidebar}
          className="absolute left-[84px] top-6 z-20 flex h-9 w-9 items-center justify-center rounded-xl border border-sidebar-border bg-sidebar text-sidebar-foreground/70 transition hover:bg-sidebar-accent hover:text-sidebar-foreground"
          title="Expand sidebar"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      )}

      <SidebarRail className="hidden" />
      <SettingsPanel open={settingsOpen} onOpenChange={setSettingsOpen} />
    </Sidebar>
  );
}
