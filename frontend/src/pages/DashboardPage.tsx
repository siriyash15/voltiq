import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client.ts';
import {
  DataSourceBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function DashboardPage() {
  const { token, profile } = useAuth();
  const query = useQuery({
    queryKey: ['dashboardAnalytics', profile?.orgId],
    queryFn: () => api.getDashboardAnalytics(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: 15000,
  });

  if (query.isPending) {
    return <LoadingState message="Computing dashboard analytics from stored Firestore data..." />;
  }
  if (query.isError) {
    return <ErrorState error={query.error} onRetry={() => { void query.refetch(); }} />;
  }

  const data = query.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Operations Dashboard"
        subtitle="All KPIs computed live from stored Firestore stations, telemetry, sessions, and optimization runs."
        badge={<DataSourceBadge source={data.dataSource} />}
      />

      {!data.hasData ? (
        <EmptyState
          title="No site activity recorded yet"
          description="Provision charging stations, add vehicles, stream telemetry, or run an optimization comparison. No placeholder numbers are displayed."
          action={
            <div className="flex flex-wrap justify-center gap-3">
              <Link
                to="/chargers"
                className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-white"
              >
                Add Chargers
              </Link>
              <Link
                to="/employees"
                className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-semibold text-slate-200"
              >
                Add Fleet Vehicles
              </Link>
            </div>
          }
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Chargers Active / Total"
              value={`${String(data.activeChargingStations)} / ${String(data.stationCount)}`}
              sub={`Live Power: ${data.latestLivePowerKw.toFixed(2)} kW`}
            />
            <KpiCard
              label="Fleet & Sessions"
              value={`${String(data.vehicleCount)} EVs`}
              sub={`${String(data.activeSessions)} active / ${String(data.totalSessions)} total sessions`}
            />
            <KpiCard
              label="Session Energy Delivered"
              value={`${data.totalEnergyDeliveredKwh.toFixed(2)} kWh`}
              sub={`${String(data.completedOptimizationRuns)} completed optimization runs`}
            />
            <KpiCard
              label="Latest Best Solver"
              value={data.latestBestSolverId ?? 'None feasible'}
              sub={
                data.latestBestScore !== null && data.latestBestScore !== undefined
                  ? `Score ${data.latestBestScore.toFixed(4)} · Peak ${(data.latestPeakGridKw ?? 0).toFixed(1)} kW`
                  : 'Run optimization to score'
              }
            />
          </div>

          {(data.solverComparison ?? []).length > 0 ? (
            <section className="rounded-xl border border-slate-800 bg-surface p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold">Latest Multi-Solver Comparison</h2>
                  <p className="text-xs text-slate-400">
                    Weighted objective score (lower is better) from latest completed run
                  </p>
                </div>
                <DataSourceBadge source={data.dataSource} />
              </div>
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.solverComparison}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                    <XAxis dataKey="solverId" stroke="#94A3B8" fontSize={12} />
                    <YAxis stroke="#94A3B8" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0F172A',
                        borderColor: '#334155',
                        color: '#F8FAFC',
                      }}
                    />
                    <Bar dataKey="weightedScore" name="Weighted Score" fill="#3B82F6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          ) : (
            <EmptyState
              title="No completed optimization runs yet"
              description="Run a solver comparison in the Optimization Lab to populate solver KPIs and charts."
              action={
                <Link
                  to="/optimization"
                  className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-white"
                >
                  Open Optimization Lab
                </Link>
              }
            />
          )}
        </>
      )}
    </div>
  );
}

function KpiCard({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-surface p-5">
      <div className="text-xs font-medium text-slate-400">{label}</div>
      <div className="mt-2 font-mono text-2xl font-bold text-slate-50">{value}</div>
      <div className="mt-1 text-xs text-slate-400">{sub}</div>
    </div>
  );
}
