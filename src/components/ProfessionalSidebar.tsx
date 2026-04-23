import React, { useState } from 'react';
import { motion, AnimatePresence } from '@/components/ui/motion';
import {
  Sidebar,
  SidebarContent,
  SidebarHeader,
  SidebarFooter,
  SidebarRail,
  useSidebar,
} from '@/components/ui/sidebar';
import {
  ChevronRight,
  FileSearch,
  Target,
  Code,
  Play,
  BarChart3,
  Settings,
  Database,
  TestTube,
  FolderOpen,
  CheckCircle,
  PlayCircle,
  Activity,
  TrendingUp,
  FileText,
  Clock,
  Users,
  Shield,
  Zap,
  Bug,
  RefreshCw,
  Sparkles,
  List,
  History,
  BarChart,
  Home,
  PanelLeftClose,
  PanelLeft,
  ShieldCheck,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { ThemeToggle } from '@/components/ThemeToggle';

// â”€â”€ Section Definitions â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
const automationSections = [
  {
    id: 'auth',
    title: 'Access Control and Authorization',
    shortTitle: 'Access Control',
    icon: Shield,
    color: 'indigo',
    isPlaceholder: false,
    quickActions: [
      { id: 'authorize-users', title: 'Authorize Users', icon: Users },
      { id: 'authorize-functions', title: 'Authorize Functions', icon: Settings },
      { id: 'assigning-tests', title: 'Assign Tests', icon: CheckCircle },
    ],
  },
  {
    id: 'requirements',
    title: 'Requirement and Feasibility Analysis',
    shortTitle: 'Requirements',
    icon: FileSearch,
    color: 'emerald',
    isPlaceholder: false,
    quickActions: [
      { id: 'brd-upload', title: 'Upload Document', icon: FileText },
      { id: 'feasibility-analysis', title: 'Feasibility', icon: FileSearch },
      { id: 'test-analysis', title: 'Test Analysis', icon: Activity },
    ],
  },
  {
    id: 'planning',
    title: 'Automation Planning',
    shortTitle: 'Planning',
    icon: Target,
    color: 'blue',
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
    shortTitle: 'Development',
    icon: Code,
    color: 'purple',
    isPlaceholder: false,
    quickActions: [
      { id: 'dev-projects', title: 'Projects', icon: Database },
      { id: 'dev-modules', title: 'Modules', icon: TestTube },
      { id: 'dev-test-cases', title: 'Test Cases', icon: FileText },
      { id: 'dev-test-steps', title: 'Test Steps', icon: List },
    ],
  },
  {
    id: 'execution',
    title: 'Test Lab',
    shortTitle: 'Test Lab',
    icon: Play,
    color: 'orange',
    isPlaceholder: false,
    quickActions: [
      { id: 'test-suite', title: 'Test Suite', icon: TestTube },
      { id: 'run-execution', title: 'Execute Tests', icon: PlayCircle },
      { id: 'queued-lab', title: 'Queued Lab', icon: Clock },
    ],
  },
  {
    id: 'reporting',
    title: 'Reporting',
    shortTitle: 'Reports',
    icon: BarChart3,
    color: 'cyan',
    isPlaceholder: false,
    quickActions: [
            { id: 'execution-history', title: 'Execution History', icon: History },
      { id: 'allure-reports', title: 'Allure Reports', icon: BarChart },
      { id: 'analytics', title: 'Analytics', icon: TrendingUp },
      { id: 'coverage-stability', title: 'Coverage & Stability', icon: ShieldCheck },
    ],
  },
  {
    id: 'maintenance',
    title: 'Maintenance',
    shortTitle: 'Maintenance',
    icon: Settings,
    color: 'rose',
    isPlaceholder: false,
    quickActions: [
      { id: 'system-health', title: 'System Health', icon: Activity },
      { id: 'asset-management', title: 'Asset Mgmt', icon: FolderOpen },
      { id: 'optimization', title: 'Optimization', icon: Zap },
      { id: 'scheduling', title: 'Scheduling', icon: Clock },
      { id: 'security', title: 'Security', icon: Shield },
      { id: 'troubleshooting', title: 'Diagnostics', icon: Bug },
      { id: 'cleanup', title: 'Cleanup', icon: RefreshCw },
      { id: 'backup', title: 'Backup', icon: Shield },
    ],
  },
];

// â”€â”€ Color palette for light & dark â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
const palette: Record<string, {
  icon: string; iconActive: string;
  bgActive: string; bgExpanded: string; hover: string;
  sub: string; subActive: string;
}> = {
  indigo: {
    icon: 'text-indigo-500 dark:text-indigo-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md shadow-indigo-500/25',
    bgExpanded: 'bg-indigo-50/70 dark:bg-indigo-500/10',
    hover: 'hover:bg-indigo-50/50 dark:hover:bg-indigo-500/8',
    sub: 'hover:bg-indigo-50 dark:hover:bg-indigo-500/10 hover:text-indigo-700 dark:hover:text-indigo-300',
    subActive: 'bg-indigo-100/80 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 font-semibold',
  },
  emerald: {
    icon: 'text-emerald-500 dark:text-emerald-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-emerald-600 to-teal-500 text-white shadow-md shadow-emerald-500/25',
    bgExpanded: 'bg-emerald-50/70 dark:bg-emerald-500/10',
    hover: 'hover:bg-emerald-50/50 dark:hover:bg-emerald-500/8',
    sub: 'hover:bg-emerald-50 dark:hover:bg-emerald-500/10 hover:text-emerald-700 dark:hover:text-emerald-300',
    subActive: 'bg-emerald-100/80 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-semibold',
  },
  blue: {
    icon: 'text-blue-500 dark:text-blue-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-blue-600 to-blue-500 text-white shadow-md shadow-blue-500/25',
    bgExpanded: 'bg-blue-50/70 dark:bg-blue-500/10',
    hover: 'hover:bg-blue-50/50 dark:hover:bg-blue-500/8',
    sub: 'hover:bg-blue-50 dark:hover:bg-blue-500/10 hover:text-blue-700 dark:hover:text-blue-300',
    subActive: 'bg-blue-100/80 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 font-semibold',
  },
  purple: {
    icon: 'text-purple-500 dark:text-purple-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-purple-600 to-violet-500 text-white shadow-md shadow-purple-500/25',
    bgExpanded: 'bg-purple-50/70 dark:bg-purple-500/10',
    hover: 'hover:bg-purple-50/50 dark:hover:bg-purple-500/8',
    sub: 'hover:bg-purple-50 dark:hover:bg-purple-500/10 hover:text-purple-700 dark:hover:text-purple-300',
    subActive: 'bg-purple-100/80 dark:bg-purple-500/15 text-purple-700 dark:text-purple-300 font-semibold',
  },
  orange: {
    icon: 'text-orange-500 dark:text-orange-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-orange-600 to-amber-500 text-white shadow-md shadow-orange-500/25',
    bgExpanded: 'bg-orange-50/70 dark:bg-orange-500/10',
    hover: 'hover:bg-orange-50/50 dark:hover:bg-orange-500/8',
    sub: 'hover:bg-orange-50 dark:hover:bg-orange-500/10 hover:text-orange-700 dark:hover:text-orange-300',
    subActive: 'bg-orange-100/80 dark:bg-orange-500/15 text-orange-700 dark:text-orange-300 font-semibold',
  },
  cyan: {
    icon: 'text-cyan-500 dark:text-cyan-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-cyan-600 to-sky-500 text-white shadow-md shadow-cyan-500/25',
    bgExpanded: 'bg-cyan-50/70 dark:bg-cyan-500/10',
    hover: 'hover:bg-cyan-50/50 dark:hover:bg-cyan-500/8',
    sub: 'hover:bg-cyan-50 dark:hover:bg-cyan-500/10 hover:text-cyan-700 dark:hover:text-cyan-300',
    subActive: 'bg-cyan-100/80 dark:bg-cyan-500/15 text-cyan-700 dark:text-cyan-300 font-semibold',
  },
  rose: {
    icon: 'text-rose-500 dark:text-rose-400',
    iconActive: 'text-white',
    bgActive: 'bg-gradient-to-r from-rose-600 to-pink-500 text-white shadow-md shadow-rose-500/25',
    bgExpanded: 'bg-rose-50/70 dark:bg-rose-500/10',
    hover: 'hover:bg-rose-50/50 dark:hover:bg-rose-500/8',
    sub: 'hover:bg-rose-50 dark:hover:bg-rose-500/10 hover:text-rose-700 dark:hover:text-rose-300',
    subActive: 'bg-rose-100/80 dark:bg-rose-500/15 text-rose-700 dark:text-rose-300 font-semibold',
  },
};

// â”€â”€ Types â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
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

// â”€â”€ Component â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
export function ProfessionalSidebar({
  onSectionAction,
  onQuickAction,
  navigationFlow,
  onSectionSelect,
  onHomeClick,
}: ProfessionalSidebarProps) {
  const { state, toggleSidebar } = useSidebar();
  const isCollapsed = state === 'collapsed';
  const [expandedSections, setExpandedSections] = useState<string[]>([]);
  const [activeSections, setActiveSections] = useState<string[]>([]);
  const [activeAction, setActiveAction] = useState<string | null>(null);

  const toggleSection = (sectionId: string) => {
    setExpandedSections((prev) =>
      prev.includes(sectionId)
        ? prev.filter((id) => id !== sectionId)
        : [...prev, sectionId]
    );
  };

  const handleSectionClick = (sectionId: string) => {
    if (isCollapsed) {
      setExpandedSections((prev) =>
        prev.includes(sectionId) ? prev : [...prev, sectionId]
      );
    }
    setActiveSections((prev) =>
      prev.includes(sectionId)
        ? prev.filter((id) => id !== sectionId)
        : [...prev, sectionId]
    );
    onSectionSelect?.(sectionId);
  };

  const handleQuickActionClick = (sectionId: string, actionId: string) => {
    setActiveAction(actionId);
    onSectionAction?.(sectionId, actionId);
    onQuickAction?.(actionId);
  };

  // â”€â”€ Render â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  return (
    <Sidebar variant="inset" className="border-r border-border/40 bg-sidebar">
      {/* â•â•â• Header â•â•â• */}
      <SidebarHeader className="px-4 py-4 border-b border-border/40">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 min-w-0">
            {/* Logo mark */}
            <div className="relative flex-shrink-0">
              <div className="absolute -inset-1 bg-gradient-to-br from-purple-500/30 to-cyan-500/30 rounded-xl blur-md" />
              <div className="relative w-9 h-9 bg-gradient-to-br from-purple-600 to-cyan-500 rounded-xl flex items-center justify-center shadow-lg shadow-purple-500/25">
                <Sparkles className="w-[18px] h-[18px] text-white" />
              </div>
            </div>
            {!isCollapsed && (
              <div className="min-w-0">
                <h2 className="text-[15px] font-bold text-foreground tracking-tight leading-tight truncate">
                  QA-talyst
                </h2>
                <p className="text-[11px] text-muted-foreground/70 leading-none mt-0.5 truncate">
                  Automation Suite
                </p>
              </div>
            )}
          </div>
          <button
            onClick={toggleSidebar}
            className="p-1.5 rounded-lg hover:bg-secondary/60 transition-colors text-muted-foreground hover:text-foreground flex-shrink-0"
            title={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {isCollapsed ? <PanelLeft className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
        </div>
      </SidebarHeader>

      {/* â•â•â• Scrollable nav â•â•â• */}
      <SidebarContent className="px-3 py-3 overflow-y-auto scrollbar-thin">
        {/* Home / Dashboard */}
        <button
          className={cn(
            'group flex items-center gap-3 w-full rounded-xl px-3 py-2.5 mb-2 transition-all duration-200',
            'active:scale-[0.98]',
            activeAction === null && !activeSections.length
              ? 'bg-gradient-to-r from-purple-600/10 to-cyan-600/10 dark:from-purple-500/15 dark:to-cyan-500/15 text-foreground font-medium ring-1 ring-purple-500/15 dark:ring-purple-500/20'
              : 'text-muted-foreground hover:text-foreground hover:bg-secondary/50',
          )}
          onClick={() => {
            setActiveAction(null);
            setActiveSections([]);
            setExpandedSections([]);
            onHomeClick?.();
          }}
        >
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-purple-500/15 to-cyan-500/15 dark:from-purple-500/25 dark:to-cyan-500/25 flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
            <Home className="w-4 h-4 text-purple-600 dark:text-purple-400" />
          </div>
          {!isCollapsed && <span className="text-sm">Dashboard</span>}
        </button>

        {/* Label */}
        {!isCollapsed && (
          <div className="flex items-center gap-2 px-3 pt-1 pb-2">
            <span className="text-[10px] font-semibold uppercase tracking-[0.1em] text-muted-foreground/50 select-none">
              Modules
            </span>
            <div className="flex-1 h-px bg-border/40" />
          </div>
        )}

        {/* Section list */}
        <nav className="space-y-0.5">
          {automationSections.map((section) => {
            const isExpanded = expandedSections.includes(section.id);
            const isActive = activeSections.includes(section.id);
            const c = palette[section.color] || palette.blue;

            return (
              <div key={section.id} className="space-y-0.5">
                {/* Section header button */}
                <button
                  className={cn(
                    'group flex items-center gap-3 w-full rounded-xl px-3 py-2.5 transition-all duration-200',
                    'active:scale-[0.98]',
                    isActive
                      ? c.bgActive
                      : isExpanded
                        ? cn(c.bgExpanded, 'text-foreground')
                        : cn('text-muted-foreground hover:text-foreground', c.hover),
                    section.isPlaceholder && 'opacity-40 cursor-not-allowed',
                  )}
                  onClick={() => {
                    if (!section.isPlaceholder) {
                      handleSectionClick(section.id);
                      if (!isCollapsed) toggleSection(section.id);
                    }
                  }}
                  disabled={section.isPlaceholder}
                  title={isCollapsed ? section.title : undefined}
                >
                  {/* Icon */}
                  <div
                    className={cn(
                      'w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 transition-all duration-200 group-hover:scale-105',
                      isActive ? 'bg-white/20' : 'bg-secondary/50 dark:bg-secondary/30',
                    )}
                  >
                    <section.icon
                      className={cn('w-4 h-4', isActive ? c.iconActive : c.icon)}
                    />
                  </div>

                  {!isCollapsed && (
                    <>
                      <span
                        className={cn(
                          'flex-1 text-left text-[13px] font-medium truncate',
                          isActive && 'text-white',
                        )}
                      >
                        {section.shortTitle}
                      </span>

                      {/* Chevron */}
                      {!section.isPlaceholder && (
                        <ChevronRight
                          className={cn(
                            'w-3.5 h-3.5 flex-shrink-0 transition-transform duration-200',
                            isExpanded && 'rotate-90',
                            isActive ? 'text-white/60' : 'text-muted-foreground/40',
                          )}
                        />
                      )}
                    </>
                  )}
                </button>

                {/* Sub-actions */}
                <AnimatePresence initial={false}>
                  {isExpanded && !isCollapsed && !section.isPlaceholder && (
                    <motion.div
                      key={`sub-${section.id}`}
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      exit={{ opacity: 0, height: 0 }}
                      transition={{ type: 'spring', stiffness: 300, damping: 28 }}
                      style={{ overflow: 'hidden' }}
                    >
                      <div className="relative ml-[22px] pl-3 mt-0.5 mb-1 space-y-px">
                    {/* Vertical connector line */}
                    <div className="absolute left-0 top-0 bottom-0 w-px bg-border/50 dark:bg-border/30" />

                    {section.quickActions.map((action, index) => {
                      const isCurrentStep =
                        navigationFlow &&
                        navigationFlow.sectionId === section.id &&
                        navigationFlow.currentStep === index;
                      const isCompleted =
                        navigationFlow &&
                        navigationFlow.sectionId === section.id &&
                        navigationFlow.currentStep > index;
                      const isActionActive = activeAction === action.id;

                      return (
                        <button
                          key={action.id}
                          className={cn(
                            'relative group flex items-center gap-2.5 w-full rounded-lg px-2.5 py-[7px] text-[13px] transition-all duration-150',
                            'active:scale-[0.98]',
                            isActionActive || isCurrentStep
                              ? c.subActive
                              : isCompleted
                                ? 'text-green-600 dark:text-green-400 bg-green-50/60 dark:bg-green-500/10'
                                : cn('text-muted-foreground', c.sub),
                          )}
                          onClick={() => handleQuickActionClick(section.id, action.id)}
                        >
                          {/* Horizontal tick mark on the connector line */}
                          <div className="absolute -left-3 top-1/2 -translate-y-1/2 w-2 h-px bg-border/60 dark:bg-border/30" />

                          {/* Icon */}
                          {isCompleted ? (
                            <CheckCircle className="w-3.5 h-3.5 text-green-500 flex-shrink-0" />
                          ) : (
                            <action.icon className="w-3.5 h-3.5 flex-shrink-0 opacity-60 group-hover:opacity-100 transition-opacity" />
                          )}

                          <span className="truncate font-medium">{action.title}</span>
                        </button>
                      );
                    })}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            );
          })}
        </nav>
      </SidebarContent>

      {/* â•â•â• Footer â•â•â• */}
      <SidebarFooter className="border-t border-border/40 p-3 space-y-2.5">
        {/* System status pill */}
        {!isCollapsed ? (
          <div className="flex items-center justify-between px-2 py-1">
            <div className="flex items-center gap-2">
              <span className="relative flex h-2.5 w-2.5">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-50" />
                <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-green-500" />
              </span>
              <span className="text-xs font-medium text-green-600 dark:text-green-400">
                All systems go
              </span>
            </div>
            <Activity className="w-3.5 h-3.5 text-muted-foreground/30" />
          </div>
        ) : (
          <div className="flex justify-center py-0.5" title="System Online">
            <span className="relative flex h-2.5 w-2.5">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-50" />
              <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-green-500" />
            </span>
          </div>
        )}

        {/* Theme toggle */}
        <div className={cn('flex', isCollapsed ? 'justify-center' : '')}>
          <ThemeToggle collapsed={isCollapsed} />
        </div>
      </SidebarFooter>

      <SidebarRail />
    </Sidebar>
  );
}
