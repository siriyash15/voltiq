import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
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

export function AnalyticsPage() {
  const { token, profile } = useAuth();
  const runsQuery = useQuery({
    queryKey: ['optimizationRuns', profile?.orgId],
    queryFn: () => api.listOptimizationRuns(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  if (runsQuery.isPending) return <LoadingState message="Loading optimization history..." />;
  if (runsQuery.isError) {
    return <ErrorState error={runsQuery.error} onRetry={() => { void runsQuery.refetch(); }} />;
  }

  const completed = runsQuery.data.filter(
    (r) => r.status === 'COMPLETED' && (r.results ?? []).length > 0,
  );
  const latest = completed[0];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Solver Analytics"
        subtitle="Multi-objective comparison across stored optimization runs."
        badge={<DataSourceBadge source={latest?.dataSource} />}
      />

      {!latest ? (
        <EmptyState
          title="No completed optimization runs"
          description="Execute a run in Optimization Lab to compare classical, MILP, and simulated quantum-inspired metrics."
        />
      ) : (
        <>
          <section className="rounded-xl border border-slate-800 bg-surface p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold">
                  Cost vs. Peak Grid kW (Run {latest.runId})
                </h2>
                <p className="text-xs text-slate-400">
                  Evaluated across {latest.vehicleCount} vehicles, {latest.stationCount} stations,{' '}
                  {latest.numSlots} slots
                </p>
              </div>
              <DataSourceBadge source={latest.dataSource} />
            </div>

            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={(latest.results ?? [])
                    .filter((r) => r.status === 'DONE' && r.metrics !== null && r.metrics !== undefined)
                    .map((r) => ({
                      solverId: r.solverId,
                      costUsd: r.metrics?.totalEnergyCost ?? 0,
                      peakKw: r.metrics?.peakGridKw ?? 0,
                      fairnessPct: Number(((r.metrics?.jainsFairnessIndex ?? 0) * 100).toFixed(1)),
                    }))}
                >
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
                  <Legend />
                  <Bar dataKey="costUsd" name="Energy Cost ($)" fill="#3B82F6" />
                  <Bar dataKey="peakKw" name="Peak Grid (kW)" fill="#FACC15" />
                  <Bar dataKey="fairnessPct" name="Jain Fairness (%)" fill="#22C55E" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Run ID</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Problem Size</th>
                  <th className="px-4 py-3">Best Feasible Solver</th>
                  <th className="px-4 py-3">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {completed.map((run) => (
                  <tr key={run.runId}>
                    <td className="px-4 py-3 font-mono text-xs">{run.runId}</td>
                    <td className="px-4 py-3">
                      <DataSourceBadge source={run.dataSource} />
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">
                      {run.vehicleCount} EVs · {run.stationCount} st · {run.numSlots} slots
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-secondary">
                      {run.bestSolverId ?? 'None feasible'}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-400">
                      {new Date(run.createdAt).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}
