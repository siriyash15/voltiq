import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Award, Clock, Play, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import {
  api,
  type SolverExecutionStatus,
  type SolverId,
  type SolverProgressItem,
} from '../api/client.ts';
import { DatasetImportPanel } from '../components/DatasetImportPanel.tsx';
import { OptimizationComparisonCharts } from '../components/OptimizationComparisonCharts.tsx';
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

const PROGRESS_BADGE: Record<SolverExecutionStatus, string> = {
  QUEUED: 'border-slate-700 bg-slate-800/80 text-slate-300',
  RUNNING: 'border-primary/50 bg-primary/20 text-primary',
  DONE: 'border-secondary/50 bg-secondary/15 text-secondary',
  SKIPPED: 'border-accent/50 bg-accent/15 text-accent',
  TIMED_OUT: 'border-amber-500/50 bg-amber-500/20 text-amber-300',
  FAILED: 'border-rose-500/50 bg-rose-500/20 text-rose-300',
};

function formatElapsed(item: SolverProgressItem, nowMs: number): string {
  if (item.elapsedMs !== null && item.elapsedMs !== undefined) {
    return `${(item.elapsedMs / 1000).toFixed(2)}s`;
  }
  if (item.status === 'RUNNING' && item.startedAt) {
    const delta = Math.max(0, (nowMs - Date.parse(item.startedAt)) / 1000);
    return `${delta.toFixed(1)}s`;
  }
  return '—';
}

export function OptimizationLabPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [selectedSolvers, setSelectedSolvers] = useState<SolverId[]>(ALL_SOLVERS);
  const [seed, setSeed] = useState('42');
  const [numSlots, setNumSlots] = useState('40');
  const [solverTimeoutSec, setSolverTimeoutSec] = useState('25');
  const [allowRepair, setAllowRepair] = useState(true);
  const [useForecastHeadroom, setUseForecastHeadroom] = useState(true);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const stationsQuery = useQuery({
    queryKey: ['stations', profile?.orgId],
    queryFn: () => api.listStations(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const runsQuery = useQuery({
    queryKey: ['optimizationRuns', profile?.orgId],
    queryFn: () => api.listOptimizationRuns(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: (q) => {
      const list = q.state.data ?? [];
      const anyActive = list.some((r) => r.status === 'QUEUED' || r.status === 'RUNNING');
      return anyActive ? 2000 : false;
    },
  });

  const latestRunId = activeRunId ?? runsQuery.data?.[0]?.runId ?? null;

  const activeRunQuery = useQuery({
    queryKey: ['optimizationRun', profile?.orgId, latestRunId],
    queryFn: () => api.getOptimizationRun(token ?? '', latestRunId ?? ''),
    enabled: Boolean(token && latestRunId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === 'QUEUED' || status === 'RUNNING' ? 2000 : false;
    },
  });

  const currentRun = activeRunQuery.data;
  const isRunActive = currentRun?.status === 'QUEUED' || currentRun?.status === 'RUNNING';

  useEffect(() => {
    if (!isRunActive) return;
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 500);
    return () => {
      window.clearInterval(timer);
    };
  }, [isRunActive]);

  const explanationQuery = useQuery({
    queryKey: ['explanation', profile?.orgId, latestRunId],
    queryFn: () => api.getExplanation(token ?? '', latestRunId ?? ''),
    enabled: Boolean(token && latestRunId && currentRun?.status === 'COMPLETED'),
    retry: false,
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api.createOptimizationRun(token ?? '', {
        solvers: selectedSolvers,
        seed: Number(seed),
        numSlots: Number(numSlots),
        solverTimeoutSeconds: Number(solverTimeoutSec),
        maxQaoaQubits: 400,
        allowRepair,
        useForecastHeadroom,
      }),
    onSuccess: (created) => {
      setActiveRunId(created.runId);
      void queryClient.invalidateQueries({ queryKey: ['optimizationRuns'] });
      void queryClient.invalidateQueries({
        queryKey: ['optimizationRun', profile?.orgId, created.runId],
      });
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

  const progressItems: SolverProgressItem[] =
    currentRun?.solverProgress && currentRun.solverProgress.length > 0
      ? currentRun.solverProgress
      : (currentRun?.requestedSolvers ?? []).map((sid) => {
          const match = (currentRun?.results ?? []).find((r) => r.solverId === sid);
          return {
            solverId: sid,
            status: match ? match.status : currentRun?.status === 'FAILED' ? 'FAILED' : 'QUEUED',
            elapsedMs: match?.wallTimeMs ?? null,
            errorMessage: match?.errorMessage ?? null,
            skipReason: match?.skipReason ?? null,
            estimatedQubits: match?.estimatedQubits ?? null,
          };
        });

  const stationIds = (stationsQuery.data ?? []).map((s) => s.stationId);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Optimization Lab"
        subtitle="Submit async multi-solver comparisons with isolated timeouts, partial live results, and full schedule visualizations."
        badge={<DataSourceBadge source={currentRun?.dataSource} />}
      />

      <DatasetImportPanel />

      {/* Dispatch Controls */}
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
          <label className="text-xs text-slate-300">
            Timeout (s)
            <input
              type="number"
              min="2"
              max="120"
              value={solverTimeoutSec}
              onChange={(e) => { setSolverTimeoutSec(e.target.value); }}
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

      {/* Run History Selector (COMPLETED, RUNNING, QUEUED, FAILED) */}
      {runsQuery.isError && (
        <ErrorState error={runsQuery.error} onRetry={() => { void runsQuery.refetch(); }} />
      )}
      {(runsQuery.data ?? []).length > 0 && (
        <section className="rounded-xl border border-slate-800 bg-surface p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="font-semibold uppercase tracking-wide">
              Optimization Runs ({String(runsQuery.data?.length ?? 0)})
            </span>
            <span>Click any run to inspect progress, charts &amp; errors</span>
          </div>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {(runsQuery.data ?? []).slice(0, 12).map((run) => {
              const selected = run.runId === latestRunId;
              return (
                <button
                  key={run.runId}
                  type="button"
                  onClick={() => { setActiveRunId(run.runId); }}
                  className={`shrink-0 rounded-lg border px-3 py-2 text-left text-xs transition ${
                    selected
                      ? 'border-primary bg-primary/15 text-slate-100'
                      : 'border-slate-800 bg-bg/70 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-2 font-mono">
                    <span className="font-semibold">{run.runId}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] ${
                        run.status === 'COMPLETED'
                          ? 'bg-secondary/15 text-secondary'
                          : run.status === 'FAILED'
                            ? 'bg-rose-500/20 text-rose-300'
                            : 'bg-accent/15 text-accent'
                      }`}
                    >
                      {run.status}
                    </span>
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-slate-400">
                    {String(run.vehicleCount)} EVs · {String(run.stationCount)} st · Best:{' '}
                    {run.bestSolverId ?? 'None'}
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {runsQuery.isPending && <LoadingState message="Loading optimization runs..." />}
      {activeRunQuery.isError && (
        <ErrorState
          error={activeRunQuery.error}
          onRetry={() => { void activeRunQuery.refetch(); }}
        />
      )}

      {!currentRun && !runsQuery.isPending ? (
        <EmptyState
          title="No optimization runs yet"
          description="Ensure at least one charger and one EV exist, then click Run Comparison."
        />
      ) : null}

      {currentRun && (
        <section className="space-y-5">
          {/* Status + Best Feasible Solver Banner */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-surface/80 px-5 py-3.5 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              <div>
                Run <span className="font-mono font-bold">{currentRun.runId}</span> · Status:{' '}
                <span className="font-mono text-accent">{currentRun.status}</span> · Best:{' '}
                <span className="font-mono text-secondary">
                  {currentRun.bestSolverId ?? 'None'}
                </span>
              </div>
              {currentRun.bestSolverId ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-secondary/40 bg-secondary/15 px-3 py-0.5 font-mono text-xs font-semibold text-secondary">
                  <Award className="h-3.5 w-3.5" />
                  Best Feasible: {currentRun.bestSolverId}
                </span>
              ) : currentRun.status === 'COMPLETED' ? (
                <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-0.5 font-mono text-xs text-amber-300">
                  No feasible solver satisfied all constraints
                </span>
              ) : null}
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
            <div className="space-y-2">
              <ErrorState
                title="Optimization run failed"
                error={new Error(currentRun.errorMessage ?? 'Run failed')}
              />
              {currentRun.errorTraceback && (
                <details className="rounded-lg border border-rose-500/30 bg-rose-950/20 p-3 text-xs">
                  <summary className="cursor-pointer font-mono text-rose-300">
                    Backend Error Traceback
                  </summary>
                  <pre className="mt-2 overflow-x-auto font-mono text-[11px] text-rose-200">
                    {currentRun.errorTraceback}
                  </pre>
                </details>
              )}
            </div>
          )}

          {/* Live Per-Solver Progress Tracker */}
          {progressItems.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-surface p-4 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 font-semibold text-slate-200">
                  <Clock className="h-3.5 w-3.5 text-primary" />
                  Per-Solver Execution Progress
                </span>
                <span className="font-mono text-slate-400">
                  {String(
                    progressItems.filter((p) => p.status !== 'QUEUED' && p.status !== 'RUNNING')
                      .length,
                  )}{' '}
                  / {String(progressItems.length)} terminal
                </span>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {progressItems.map((item) => (
                  <div
                    key={item.solverId}
                    className="rounded-lg border border-slate-800 bg-bg/70 p-3 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-100">
                        {item.solverId}
                      </span>
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${PROGRESS_BADGE[item.status]}`}
                      >
                        {item.status}
                      </span>
                    </div>
                    <div className="flex items-center justify-between font-mono text-[11px] text-slate-400">
                      <span>Elapsed: {formatElapsed(item, nowMs)}</span>
                      {item.estimatedQubits ? (
                        <span>{item.estimatedQubits.toLocaleString()}q est</span>
                      ) : null}
                    </div>
                    {(item.skipReason ?? item.errorMessage) && (
                      <div className="text-[11px] text-amber-300 leading-snug">
                        {item.skipReason ?? item.errorMessage}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Partial or Full Comparison Views */}
          {(currentRun.results ?? []).length > 0 ? (
            <OptimizationComparisonCharts
              results={currentRun.results ?? []}
              bestSolverId={currentRun.bestSolverId}
              numSlots={currentRun.numSlots}
              stationIds={stationIds}
            />
          ) : (
            <EmptyState
              title={isRunActive ? 'Solvers are executing...' : 'No solver results recorded'}
              description={
                isRunActive
                  ? 'Results and comparison charts appear live as each solver finishes.'
                  : 'This run recorded zero solver outcomes.'
              }
            />
          )}

          {explainMutation.isError && <ErrorState error={explainMutation.error} />}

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
