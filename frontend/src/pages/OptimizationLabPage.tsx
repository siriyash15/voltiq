import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Sparkles } from 'lucide-react';
import { useState } from 'react';
import { api, type SolverId } from '../api/client.ts';
import { DatasetImportPanel } from '../components/DatasetImportPanel.tsx';
import {
  DataSourceBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

const ALL_SOLVERS: SolverId[] = [
  'greedy_edf',
  'priority',
  'genetic_algorithm',
  'pso',
  'milp_highs',
  'qubo_sa',
  'qubo_qaoa',
];

export function OptimizationLabPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [selectedSolvers, setSelectedSolvers] = useState<SolverId[]>(ALL_SOLVERS);
  const [seed, setSeed] = useState('42');
  const [numSlots, setNumSlots] = useState('40');
  const [allowRepair, setAllowRepair] = useState(true);
  const [useForecastHeadroom, setUseForecastHeadroom] = useState(true);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);

  const runsQuery = useQuery({
    queryKey: ['optimizationRuns', profile?.orgId],
    queryFn: () => api.listOptimizationRuns(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const latestRunId = activeRunId ?? runsQuery.data?.[0]?.runId ?? null;

  const activeRunQuery = useQuery({
    queryKey: ['optimizationRun', profile?.orgId, latestRunId],
    queryFn: () => api.getOptimizationRun(token ?? '', latestRunId ?? ''),
    enabled: Boolean(token && latestRunId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === 'QUEUED' || status === 'RUNNING' ? 1500 : false;
    },
  });

  const explanationQuery = useQuery({
    queryKey: ['explanation', profile?.orgId, latestRunId],
    queryFn: () => api.getExplanation(token ?? '', latestRunId ?? ''),
    enabled: Boolean(token && latestRunId && activeRunQuery.data?.status === 'COMPLETED'),
    retry: false,
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api.createOptimizationRun(token ?? '', {
        solvers: selectedSolvers,
        seed: Number(seed),
        numSlots: Number(numSlots),
        allowRepair,
        useForecastHeadroom,
      }),
    onSuccess: (created) => {
      setActiveRunId(created.runId);
      void queryClient.invalidateQueries({ queryKey: ['optimizationRuns'] });
    },
  });

  const explainMutation = useMutation({
    mutationFn: (runId: string) => api.generateExplanation(token ?? '', runId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['explanation', profile?.orgId, latestRunId] });
    },
  });

  const toggleSolver = (sid: SolverId) => {
    setSelectedSolvers((prev) =>
      prev.includes(sid) ? prev.filter((x) => x !== sid) : [...prev, sid],
    );
  };

  const currentRun = activeRunQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Optimization Lab"
        subtitle="Submit async multi-solver comparisons validated independently by validate_schedule()."
        badge={<DataSourceBadge source={currentRun?.dataSource} />}
      />

      <DatasetImportPanel />

      <section className="rounded-xl border border-slate-800 bg-surface p-6 space-y-4">
        <div className="flex flex-wrap gap-2">
          {ALL_SOLVERS.map((sid) => {
            const active = selectedSolvers.includes(sid);
            return (
              <button
                key={sid}
                type="button"
                onClick={() => { toggleSolver(sid); }}
                className={`rounded-lg border px-3 py-1.5 font-mono text-xs transition ${
                  active
                    ? 'border-primary bg-primary/20 text-primary'
                    : 'border-slate-700 bg-bg text-slate-400'
                }`}
              >
                {sid}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-end gap-4">
          <label className="text-xs text-slate-300">
            Seed
            <input
              type="number"
              min="0"
              value={seed}
              onChange={(e) => { setSeed(e.target.value); }}
              className="mt-1 block w-24 rounded-lg border border-slate-700 bg-bg px-3 py-1.5 text-sm"
            />
          </label>
          <label className="text-xs text-slate-300">
            Slots (15m)
            <input
              type="number"
              min="4"
              max="96"
              value={numSlots}
              onChange={(e) => { setNumSlots(e.target.value); }}
              className="mt-1 block w-24 rounded-lg border border-slate-700 bg-bg px-3 py-1.5 text-sm"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={allowRepair}
              onChange={(e) => { setAllowRepair(e.target.checked); }}
            />
            Allow explicit repair (reports raw + repaired)
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={useForecastHeadroom}
              onChange={(e) => { setUseForecastHeadroom(e.target.checked); }}
            />
            Consume XGBoost demand headroom
          </label>
          <button
            type="button"
            disabled={selectedSolvers.length === 0 || runMutation.isPending}
            onClick={() => { runMutation.mutate(); }}
            className="ml-auto inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2 text-sm font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {runMutation.isPending ? 'Submitting...' : 'Run Comparison'}
          </button>
        </div>

        {runMutation.isError && <ErrorState error={runMutation.error} />}
      </section>

      {runsQuery.isPending && <LoadingState message="Loading optimization runs..." />}
      {activeRunQuery.isError && <ErrorState error={activeRunQuery.error} />}

      {!currentRun && !runsQuery.isPending ? (
        <EmptyState
          title="No optimization runs yet"
          description="Ensure at least one charger and one EV exist, then click Run Comparison."
        />
      ) : null}

      {currentRun && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-surface/70 px-5 py-3 text-sm">
            <div>
              Run <span className="font-mono font-bold">{currentRun.runId}</span> · Status:{' '}
              <span className="font-mono text-accent">{currentRun.status}</span> · Best:{' '}
              <span className="font-mono text-secondary">
                {currentRun.bestSolverId ?? 'None'}
              </span>
            </div>
            {currentRun.status === 'COMPLETED' && (
              <button
                type="button"
                disabled={explainMutation.isPending}
                onClick={() => { explainMutation.mutate(currentRun.runId); }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/15 px-3 py-1.5 text-xs font-semibold text-primary hover:bg-primary/25"
              >
                <Sparkles className="h-3.5 w-3.5" />
                {explainMutation.isPending ? 'Explaining...' : 'Explain Run'}
              </button>
            )}
          </div>

          {currentRun.status === 'FAILED' && (
            <ErrorState
              title="Optimization run failed"
              error={new Error(currentRun.errorMessage ?? 'Run failed')}
            />
          )}

          {(currentRun.results ?? []).length > 0 && (
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 uppercase text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Solver</th>
                    <th className="px-4 py-3">Feasible</th>
                    <th className="px-4 py-3">Repaired (Raw → Final)</th>
                    <th className="px-4 py-3">Score</th>
                    <th className="px-4 py-3">Cost ($)</th>
                    <th className="px-4 py-3">Peak (kW)</th>
                    <th className="px-4 py-3">Solar %</th>
                    <th className="px-4 py-3">Jain</th>
                    <th className="px-4 py-3">Wall (ms)</th>
                    <th className="px-4 py-3">Quantum Telemetry</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800 font-mono">
                  {(currentRun.results ?? []).map((r) => (
                    <tr key={r.solverId}>
                      <td className="px-4 py-3 font-semibold text-slate-100">{r.solverId}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded px-2 py-0.5 ${
                            r.feasible
                              ? 'bg-secondary/15 text-secondary'
                              : 'bg-rose-500/20 text-rose-300'
                          }`}
                        >
                          {r.feasible ? 'PASS' : `FAIL (${String(r.violationCount)})`}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {r.repaired && r.rawMetrics
                          ? `Yes (${r.rawMetrics.weightedScore.toFixed(3)} → ${r.metrics.weightedScore.toFixed(3)})`
                          : 'No'}
                      </td>
                      <td className="px-4 py-3">{r.metrics.weightedScore.toFixed(4)}</td>
                      <td className="px-4 py-3">{r.metrics.totalEnergyCost.toFixed(2)}</td>
                      <td className="px-4 py-3">{r.metrics.peakGridKw.toFixed(1)}</td>
                      <td className="px-4 py-3">
                        {(r.metrics.renewableUtilization * 100).toFixed(1)}%
                      </td>
                      <td className="px-4 py-3">{r.metrics.jainsFairnessIndex.toFixed(3)}</td>
                      <td className="px-4 py-3">{r.wallTimeMs.toFixed(1)}</td>
                      <td className="px-4 py-3 text-slate-400">
                        {r.quantumTelemetry
                          ? `SIMULATED · max ${String(r.quantumTelemetry.maxSubproblemQubits)}q · depth ${String(r.quantumTelemetry.circuitDepth)} · ${String(r.quantumTelemetry.shots)} shots`
                          : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {explanationQuery.isSuccess && (
            <div className="rounded-xl border border-slate-800 bg-surface p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-primary">
                  Grounded Explanation ({explanationQuery.data.provider})
                </h3>
                <span className="rounded-full border border-secondary/40 bg-secondary/10 px-2.5 py-0.5 font-mono text-[10px] text-secondary">
                  {explanationQuery.data.grounded ? 'NUMERICALLY GROUNDED' : 'FALLBACK'}
                </span>
              </div>
              <p className="text-sm text-slate-200 leading-relaxed">
                {explanationQuery.data.summary}
              </p>
              <details className="rounded-lg border border-slate-800 bg-bg/60 p-3">
                <summary className="cursor-pointer font-mono text-xs text-slate-300">
                  Structured Facts ({String(explanationQuery.data.facts.length)})
                </summary>
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  {explanationQuery.data.facts.map((fact, idx) => (
                    <div
                      key={`${fact.category}-${fact.label}-${String(idx)}`}
                      className="rounded border border-slate-800 bg-surface/60 px-3 py-2 text-xs"
                    >
                      <div className="font-mono text-[10px] uppercase text-slate-400">
                        {fact.category} · {fact.label}
                      </div>
                      <div className="mt-0.5 font-mono text-slate-200 break-words">
                        {fact.value}
                      </div>
                    </div>
                  ))}
                </div>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
