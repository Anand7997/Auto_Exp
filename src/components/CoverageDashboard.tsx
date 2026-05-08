/**
 * Phase 4A – Coverage, Traceability, Flaky Detection & Failure Clustering dashboard.
 *
 * Fetches data from:
 *   /api/reporting/traceability
 *   /api/reporting/flaky-tests
 *   /api/reporting/failure-clusters
 *   /api/reporting/coverage-dashboard
 */

import React, { useState, useEffect, useCallback } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import {
  ArrowLeft,
  RefreshCw,
  ShieldCheck,
  AlertTriangle,
  Layers,
  Target,
  Activity,
  CheckCircle,
  XCircle,
  TrendingUp,
  TrendingDown,
  Zap,
  Bug,
  Clock,
} from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { Skeleton } from '@/components/ui/skeleton';
import EmptyState from '@/components/EmptyState';
import {
  fetchCoverageDashboard,
  fetchFlakyTests,
  fetchFailureClusters,
  fetchTraceabilityMatrix,
} from '@/services/phase4Service';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  LineChart,
  Line,
  Legend,
  PieChart as RechartsPie,
  Pie,
  Cell,
} from 'recharts';

interface CoverageDashboardProps {
  onBack?: () => void;
}

const CoverageDashboard: React.FC<CoverageDashboardProps> = ({ onBack }) => {
  const [coverageData, setCoverageData] = useState<any>(null);
  const [flakyData, setFlakyData] = useState<any>(null);
  const [clusterData, setClusterData] = useState<any>(null);
  const [traceData, setTraceData] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(true);
  const { toast } = useToast();

  const loadData = useCallback(async () => {
    try {
      setIsLoading(true);
      const [coverage, flaky, clusters, trace] = await Promise.all([
        fetchCoverageDashboard().catch(() => null),
        fetchFlakyTests().catch(() => null),
        fetchFailureClusters().catch(() => null),
        fetchTraceabilityMatrix().catch(() => null),
      ]);
      setCoverageData(coverage);
      setFlakyData(flaky);
      setClusterData(clusters);
      setTraceData(trace);
    } catch (e: any) {
      toast({ title: 'Error', description: e.message, variant: 'destructive' });
    } finally {
      setIsLoading(false);
    }
  }, [toast]);

  useEffect(() => { loadData(); }, [loadData]);

  /* ── Derived values ────────────────────────────────────────────── */

  const stabilityScore = coverageData?.overall_stability_score ?? 0;
  const coveragePct = coverageData?.coverage_percentage ?? 0;
  const totalTc = coverageData?.total_testcases ?? 0;
  const executedTc = coverageData?.executed_testcases ?? 0;
  const neverExecuted = coverageData?.never_executed ?? 0;
  const flakyCount = flakyData?.flaky_count ?? 0;
  const clusterCount = clusterData?.unique_clusters ?? 0;

  const trendData = (coverageData?.daily_trend || []).map((d: any) => ({
    ...d,
    passRate: Number(d.pass_rate),
  }));

  const suitePie = (coverageData?.suite_breakdown || []).map((s: any) => ({
    name: s.suite,
    value: s.total,
  }));
  const PIE_COLORS = [
    'hsl(var(--chart-success))',
    'hsl(var(--chart-info))',
    'hsl(var(--chart-warning))',
    'hsl(var(--chart-purple))',
    'hsl(var(--chart-danger))',
  ];

  const topUnstable = coverageData?.top_unstable || [];
  const topStable = coverageData?.top_stable || [];

  if (isLoading) {
    return (
      <div className="space-y-6 p-4">
        <div className="flex items-center gap-3 mb-2">
          <Skeleton className="h-12 w-12 rounded-lg" />
          <div className="space-y-1.5">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-4 w-64" />
          </div>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
        </div>
        <Skeleton className="h-8 w-full rounded-lg" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <Card className="glass-card border-border/30">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="w-12 h-12 bg-gradient-to-br from-teal-500 to-emerald-600 rounded-lg flex items-center justify-center">
                <ShieldCheck className="w-6 h-6 text-white" />
              </div>
              <div>
                <CardTitle className="text-2xl text-foreground">Coverage &amp; Stability</CardTitle>
                <p className="text-muted-foreground">Traceability, flaky detection, failure clusters</p>
              </div>
            </div>
            <div className="flex items-center space-x-2">
              <Button variant="outline" size="sm" onClick={loadData}>
                <RefreshCw className="w-4 h-4 mr-2" /> Refresh
              </Button>
              {onBack && (
                <Button variant="outline" size="sm" onClick={onBack}>
                  <ArrowLeft className="w-4 h-4 mr-2" /> Back
                </Button>
              )}
            </div>
          </div>
        </CardHeader>
      </Card>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <KpiCard label="Coverage" value={`${coveragePct}%`} icon={<Target className="w-5 h-5 text-teal-600" />} color="teal" />
        <KpiCard label="Stability" value={`${(stabilityScore * 100).toFixed(0)}%`} icon={<ShieldCheck className="w-5 h-5 text-blue-600" />} color="blue" />
        <KpiCard label="Executed" value={`${executedTc}/${totalTc}`} icon={<CheckCircle className="w-5 h-5 text-green-600" />} color="green" />
        <KpiCard label="Flaky Tests" value={flakyCount} icon={<AlertTriangle className="w-5 h-5 text-orange-600" />} color="orange" />
        <KpiCard label="Failure Clusters" value={clusterCount} icon={<Bug className="w-5 h-5 text-red-600" />} color="red" />
      </div>

      {/* Tabs */}
      <Tabs defaultValue="coverage" className="space-y-6">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="coverage">Coverage</TabsTrigger>
          <TabsTrigger value="flaky">Flaky Tests</TabsTrigger>
          <TabsTrigger value="clusters">Failure Clusters</TabsTrigger>
          <TabsTrigger value="traceability">Traceability</TabsTrigger>
        </TabsList>

        {/* ── Coverage Tab ─────────────────────────────────────────── */}
        <TabsContent value="coverage" className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Trend chart */}
            <Card>
              <CardHeader><CardTitle className="text-base">Daily Pass Rate (30d)</CardTitle></CardHeader>
              <CardContent>
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={trendData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                    <YAxis domain={[0, 100]} />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="passRate" name="Pass Rate %" stroke="#10B981" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            {/* Suite breakdown pie */}
            <Card>
              <CardHeader><CardTitle className="text-base">Suite Breakdown</CardTitle></CardHeader>
              <CardContent>
                <ResponsiveContainer width="100%" height={280}>
                  <RechartsPie>
                    <Pie data={suitePie} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={90}
                      label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}>
                      {suitePie.map((_: any, i: number) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </RechartsPie>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          {/* Top Unstable / Stable */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <RankingList title="Most Unstable Tests" items={topUnstable} icon={<TrendingDown className="w-4 h-4 text-red-500" />} scoreColor="text-red-600" />
            <RankingList title="Most Stable Tests" items={topStable} icon={<TrendingUp className="w-4 h-4 text-green-500" />} scoreColor="text-green-600" />
          </div>
        </TabsContent>

        {/* ── Flaky Tests Tab ──────────────────────────────────────── */}
        <TabsContent value="flaky" className="space-y-4">
          {!flakyData?.flaky_tests?.length ? (
            <EmptyState
              icon={Zap}
              title="No flaky tests detected"
              description="All tests are running consistently. Great job!"
              compact
            />
          ) : (
            (flakyData.flaky_tests as any[]).map((ft, idx) => {
              const statuses: string[] = (ft.recent_statuses || []).slice(-10);
              return (
                <Card key={idx} className="glass-card border-l-4 border-[hsl(var(--chart-warning))]">
                  <CardContent className="p-4">
                    <div className="flex items-start justify-between gap-4">
                      <div className="min-w-0 flex-1">
                        <h4 className="font-semibold text-foreground truncate">{ft.testcase_name}</h4>
                        <p className="text-sm text-muted-foreground mt-0.5">
                          Toggle rate: <strong>{(ft.toggle_rate * 100).toFixed(0)}%</strong> &nbsp;·&nbsp;
                          Pass rate: <strong>{(ft.pass_rate * 100).toFixed(0)}%</strong> &nbsp;·&nbsp;
                          Last {statuses.length} runs
                        </p>
                      </div>
                      {/* Sparkline — last 10 runs */}
                      <div className="flex items-center gap-0.5 shrink-0" title="Last 10 run results">
                        {statuses.map((s, i) => (
                          <span
                            key={i}
                            className={`inline-block w-2.5 rounded-sm transition-all ${
                              s === 'PASS'
                                ? 'h-4 bg-[hsl(var(--chart-success))]'
                                : 'h-2 bg-[hsl(var(--chart-danger))]'
                            }`}
                          />
                        ))}
                      </div>
                    </div>
                  </CardContent>
                </Card>
              );
            })
          )}
        </TabsContent>

        {/* ── Failure Clusters Tab ─────────────────────────────────── */}
        <TabsContent value="clusters" className="space-y-4">
          {clusterData?.clusters?.length === 0 ? (
            <Card><CardContent className="p-6 text-center text-gray-500">No failure clusters found.</CardContent></Card>
          ) : (
            (clusterData?.clusters || []).map((cl: any, idx: number) => (
              <Card key={idx} className="border-l-4 border-red-400">
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <Badge variant="destructive">{cl.count} failures</Badge>
                    <span className="text-xs text-gray-400">Cluster {cl.signature}</span>
                  </div>
                  <p className="text-sm text-gray-700 font-mono truncate">{cl.representative_error}</p>
                  <div className="flex flex-wrap gap-1">
                    {(cl.testcases || []).slice(0, 5).map((tc: string, i: number) => (
                      <Badge key={i} variant="outline" className="text-xs">{tc}</Badge>
                    ))}
                    {(cl.testcases?.length || 0) > 5 && (
                      <Badge variant="outline" className="text-xs">+{cl.testcases.length - 5} more</Badge>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        {/* ── Traceability Tab ─────────────────────────────────────── */}
        <TabsContent value="traceability" className="space-y-4">
          {/* Summary */}
          {traceData && (
            <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
              <MiniStat label="Requirements" value={traceData.summary?.total_requirements ?? 0} />
              <MiniStat label="Trace Links" value={traceData.summary?.traceability_links ?? 0} />
              <MiniStat label="Test Cases" value={traceData.summary?.total_testcases ?? 0} />
              <MiniStat label="Linked Tests" value={traceData.summary?.linked_testcases ?? 0} />
              <MiniStat label="Traceability" value={`${traceData.summary?.traceability_percentage ?? 0}%`} />
            </div>
          )}

          {/* Matrix list */}
          <Card>
            <CardHeader><CardTitle className="text-base">Traceability Matrix</CardTitle></CardHeader>
            <CardContent>
              <div className="max-h-96 overflow-y-auto space-y-2">
                {(traceData?.matrix || []).slice(0, 50).map((row: any, idx: number) => (
                  <div key={idx} className="flex items-center justify-between gap-3 px-3 py-2 rounded bg-gray-50 text-sm">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-medium truncate">{row.testcase?.name || 'Missing testcase'}</span>
                        <Badge variant={row.traceability_status === 'linked' ? 'default' : 'outline'} className="text-xs flex-shrink-0">
                          {row.traceability_status === 'linked' ? 'linked' : 'gap'}
                        </Badge>
                      </div>
                      <div className="flex flex-wrap gap-x-2 text-xs text-gray-400">
                        <span>{row.testcase?.project_name}/{row.testcase?.module_name}</span>
                        {row.requirement ? (
                          <span className="truncate">
                            {row.requirement.requirement_ref}: {row.requirement.requirement_title}
                          </span>
                        ) : (
                          <span>No source requirement linked</span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center space-x-3 flex-shrink-0 ml-4">
                      <span className="text-green-600 text-xs font-medium">{row.pass_count}P</span>
                      <span className="text-red-600 text-xs font-medium">{row.fail_count}F</span>
                      <Badge variant={
                        row.last_status === 'PASS' ? 'default'
                        : row.last_status === 'FAIL' ? 'destructive'
                        : 'outline'
                      } className="text-xs">
                        {row.last_status}
                      </Badge>
                      <StabilityPill score={row.stability_score} />
                    </div>
                  </div>
                ))}
                {(!traceData?.matrix || traceData.matrix.length === 0) && (
                  <p className="text-center text-gray-400 py-6">No traceability data available.</p>
                )}
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
};

export default CoverageDashboard;

/* ── Micro-components ────────────────────────────────────────────── */

function KpiCard({ label, value, icon, color }: { label: string; value: any; icon: React.ReactNode; color: string }) {
  return (
    <Card className={`bg-gradient-to-br from-${color}-500/10 to-${color}-600/10 border-${color}-500/20`}>
      <CardContent className="p-4">
        <div className="flex items-center justify-between">
          <div>
            <p className={`text-${color}-600 text-xs font-medium`}>{label}</p>
            <p className="text-xl font-bold text-gray-900">{value}</p>
          </div>
          <div className={`w-10 h-10 bg-${color}-500/20 rounded-full flex items-center justify-center`}>{icon}</div>
        </div>
      </CardContent>
    </Card>
  );
}

function RankingList({ title, items, icon, scoreColor }: { title: string; items: any[]; icon: React.ReactNode; scoreColor: string }) {
  return (
    <Card>
      <CardHeader><CardTitle className="text-base flex items-center gap-2">{icon}{title}</CardTitle></CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-center text-gray-400 text-sm py-4">No data</p>
        ) : (
          <div className="space-y-2">
            {items.map((item: any, idx: number) => (
              <div key={idx} className="flex items-center justify-between text-sm px-2 py-1.5 rounded bg-gray-50">
                <span className="truncate">{item.testcase_name}</span>
                <span className={`font-semibold ${scoreColor}`}>{(item.stability_score * 100).toFixed(0)}%</span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function MiniStat({ label, value }: { label: string; value: number | string }) {
  return (
    <Card>
      <CardContent className="p-4 text-center">
        <p className="text-xl font-bold text-gray-900">{value}</p>
        <p className="text-xs text-gray-500">{label}</p>
      </CardContent>
    </Card>
  );
}

function StabilityPill({ score }: { score: number }) {
  const pct = Math.round(score * 100);
  const color = pct >= 80 ? 'bg-green-100 text-green-700' : pct >= 50 ? 'bg-yellow-100 text-yellow-700' : 'bg-red-100 text-red-700';
  return <span className={`text-xs px-1.5 py-0.5 rounded-full font-medium ${color}`}>{pct}%</span>;
}
