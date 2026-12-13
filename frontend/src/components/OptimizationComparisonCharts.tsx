import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import type {
  AllocationItem,
  OptimizationMetricsSummary,
  SolverExecutionStatus,
  SolverId,
  SolverResultSummary,
} from '../api/client.ts';
import { EmptyState } from './States.tsx';

const SOLVER_COLORS: Record<SolverId, string> = {
  greedy_edf: '#94A3B8',
  priority: '#38BDF8',
  genetic_algorithm: '#A855F7',
  pso: '#F97316',
  milp_highs: '#22C55E',
  qubo_sa: '#FACC15',
  qubo_qaoa: '#3B82F6',
};

const VEHICLE_PALETTE = [
  '#3B82F6',
  '#22C55E',
  '#FACC15',
  '#EC4899',
  '#A855F7',
  '#14B8A6',
  '#F97316',
  '#06B6D4',
  '#84CC16',
  '#EF4444',
  '#6366F1',
  '#EAB308',
];

const STATUS_BADGE: Record<SolverExecutionStatus, string> = {
  QUEUED: 'bg-slate-800 text-slate-300 border-slate-700',
  RUNNING: 'bg-primary/20 text-primary border-primary/40 animate-pulse',
  DONE: 'bg-secondary/15 text-secondary border-secondary/40',
  SKIPPED: 'bg-accent/15 text-accent border-accent/40',
  TIMED_OUT: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  FAILED: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
};

function formatSlotTime(slot: number): string {
  const mins = 8 * 60 + slot * 15;
  const hh = String(Math.floor(mins / 60) % 24).padStart(2, '0');
  const mm = String(mins % 60).padStart(2, '0');
  return `${hh}:${mm}`;
}

interface CompletedRow {
  result: SolverResultSummary;
  metrics: OptimizationMetricsSummary;
}

export function OptimizationComparisonCharts({
  results,
  bestSolverId,
  numSlots,
  stationIds,
}: {
  results: SolverResultSummary[];
  bestSolverId: SolverId | null | undefined;
  numSlots: number;
  stationIds: string[];
}) {
  const completed: CompletedRow[] = useMemo(
    () =>
      results
        .filter(
          (r): r is SolverResultSummary & { metrics: OptimizationMetricsSummary } =>
            r.status === 'DONE' && r.metrics !== null && r.metrics !== undefined,
        )
        .map((r) => ({ result: r, metrics: r.metrics })),
    [results],
  );

  const allocatable = useMemo(
    () => completed.filter((c) => (c.result.allocations ?? []).length > 0),
    [completed],
  );

  const [selectedGanttSolver, setSelectedGanttSolver] = useState<string>('');
  const activeGanttRow = useMemo(() => {
    if (allocatable.length === 0) return undefined;
    if (selectedGanttSolver) {
      const explicit = allocatable.find((a) => a.result.solverId === selectedGanttSolver);
      if (explicit) return explicit;
    }
    if (bestSolverId) {
      const best = allocatable.find((a) => a.result.solverId === bestSolverId);
      if (best) return best;
    }
    return allocatable[0];
  }, [allocatable, selectedGanttSolver, bestSolverId]);

  const barData = useMemo(
    () =>
      completed.map(({ result, metrics }) => ({
        solverId: result.solverId,
        weightedScore: Number(metrics.weightedScore.toFixed(4)),
        feasible: result.feasible,
      })),
    [completed],
  );

  const radarAxesData = useMemo(() => {
    if (completed.length === 0) return [];
    const maxWait = Math.max(...completed.map((c) => c.metrics.totalWaitingMinutes), 1);
    const maxCost = Math.max(...completed.map((c) => c.metrics.totalEnergyCost), 1);
    const maxPeak = Math.max(...completed.map((c) => c.metrics.peakGridKw), 1);

    const axes: Array<{
      metric: string;
      extract: (m: OptimizationMetricsSummary) => number;
    }> = [
      { metric: 'Wait Speed', extract: (m) => 1 - Math.min(1, m.totalWaitingMinutes / maxWait) },
      { metric: 'Cost Eff.', extract: (m) => 1 - Math.min(1, m.totalEnergyCost / maxCost) },
      { metric: 'Peak Shave', extract: (m) => 1 - Math.min(1, m.peakGridKw / maxPeak) },
      { metric: 'Renewable %', extract: (m) => Math.max(0, Math.min(1, m.renewableUtilization)) },
      { metric: 'Fairness', extract: (m) => Math.max(0, Math.min(1, m.jainsFairnessIndex)) },
    ];

    return axes.map(({ metric, extract }) => {
      const point: Record<string, string | number> = { metric };
      for (const { result, metrics } of completed) {
        point[result.solverId] = Number(extract(metrics).toFixed(3));
      }
      return point;
    });
  }, [completed]);

  const scatterData = useMemo(
    () =>
      completed.map(({ result, metrics }) => ({
        solverId: result.solverId,
        wallTimeMs: Number(result.wallTimeMs.toFixed(2)),
        weightedScore: Number(metrics.weightedScore.toFixed(4)),
        feasible: result.feasible,
      })),
    [completed],
  );

  const ganttLayout = useMemo(() => {
    if (!activeGanttRow) return null;
    const allocs = activeGanttRow.result.allocations ?? [];
    const chargerSet = new Set<string>(stationIds);
    const vehicleSet = new Set<string>();
    const cellMap = new Map<string, AllocationItem>();

    for (const a of allocs) {
      if (a.powerKw <= 0) continue;
      chargerSet.add(a.stationId);
      vehicleSet.add(a.vehicleId);
      cellMap.set(`${a.stationId}::${String(a.slotIndex)}`, a);
    }

    const chargers = Array.from(chargerSet).sort();
    const vehicles = Array.from(vehicleSet).sort();
    const colorByVehicle = new Map<string, string>(
      vehicles.map((vid, idx) => [
        vid,
        VEHICLE_PALETTE[idx % VEHICLE_PALETTE.length] ?? '#3B82F6',
      ]),
    );

    return { chargers, vehicles, cellMap, colorByVehicle };
  }, [activeGanttRow, stationIds]);

  return (
    <div className="space-y-6">
      {/* Full Comparison Table */}
      <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 uppercase text-slate-400">
            <tr>
              <th className="px-3 py-3">Solver</th>
              <th className="px-3 py-3">Status</th>
              <th className="px-3 py-3">Feasible</th>
              <th className="px-3 py-3">Repaired</th>
              <th className="px-3 py-3">Time (ms)</th>
              <th className="px-3 py-3">Qubits</th>
              <th className="px-3 py-3">Score</th>
              <th className="px-3 py-3">Wait (m)</th>
              <th className="px-3 py-3">Cost ($)</th>
              <th className="px-3 py-3">Peak (kW)</th>
              <th className="px-3 py-3">Solar %</th>
              <th className="px-3 py-3">Fairness</th>
              <th className="px-3 py-3">Reason / Notes</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800 font-mono">
            {results.map((r) => {
              const unmetCount = Object.keys(r.unmetEnergyKwhByVehicle ?? {}).length;
              const reasonText =
                r.skipReason ??
                r.errorMessage ??
                (r.violationReasons && r.violationReasons.length > 0
                  ? r.violationReasons.slice(0, 2).join('; ')
                  : unmetCount > 0
                    ? `Unmet energy on ${String(unmetCount)} EV(s)`
                    : r.notes ?? '—');

              return (
                <tr key={r.solverId}>
                  <td className="px-3 py-3 font-semibold text-slate-100">{r.solverId}</td>
                  <td className="px-3 py-3">
                    <span
                      className={`inline-block rounded border px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGE[r.status]}`}
                    >
                      {r.status}
                    </span>
                  </td>
                  <td className="px-3 py-3">
                    {r.status !== 'DONE' ? (
                      <span className="text-slate-500">—</span>
                    ) : (
                      <span
                        className={`rounded px-2 py-0.5 ${
                          r.feasible
                            ? 'bg-secondary/15 text-secondary'
                            : 'bg-rose-500/20 text-rose-300'
                        }`}
                      >
                        {r.feasible ? 'PASS' : `FAIL (${String(r.violationCount)})`}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-slate-300">
                    {r.status !== 'DONE'
                      ? '—'
                      : r.repaired && r.rawMetrics && r.metrics
                        ? `Yes (${r.rawMetrics.weightedScore.toFixed(3)} → ${r.metrics.weightedScore.toFixed(3)})`
                        : 'No'}
                  </td>
                  <td className="px-3 py-3">{r.wallTimeMs.toFixed(1)}</td>
                  <td className="px-3 py-3 text-slate-400">
                    {r.quantumTelemetry
                      ? `SIMULATED · max ${String(r.quantumTelemetry.maxSubproblemQubits)}q · depth ${String(r.quantumTelemetry.circuitDepth)} · ${String(r.quantumTelemetry.shots)} shots`
                      : r.estimatedQubits
                        ? `${r.estimatedQubits.toLocaleString()} est.`
                        : '—'}
                  </td>
                  <td className="px-3 py-3 font-semibold">
                    {r.metrics ? r.metrics.weightedScore.toFixed(4) : '—'}
                  </td>
                  <td className="px-3 py-3">
                    {r.metrics ? r.metrics.totalWaitingMinutes.toFixed(1) : '—'}
                  </td>
                  <td className="px-3 py-3">
                    {r.metrics ? r.metrics.totalEnergyCost.toFixed(2) : '—'}
                  </td>
                  <td className="px-3 py-3">
                    {r.metrics ? r.metrics.peakGridKw.toFixed(1) : '—'}
                  </td>
                  <td className="px-3 py-3">
                    {r.metrics ? `${(r.metrics.renewableUtilization * 100).toFixed(1)}%` : '—'}
                  </td>
                  <td className="px-3 py-3">
                    {r.metrics ? r.metrics.jainsFairnessIndex.toFixed(3) : '—'}
                  </td>
                  <td className="px-3 py-3 max-w-xs text-[11px] font-sans text-slate-300">
                    {reasonText}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Charts Grid */}
      {completed.length === 0 ? (
        <EmptyState
          title="Waiting for solver results to chart"
          description="Charts will appear live as individual solvers reach DONE."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* 1. Grouped Bar Chart: Weighted Score */}
          <section className="rounded-xl border border-slate-800 bg-surface p-5 space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Weighted Objective Score by Solver (Lower is Better)
              </h3>
              <p className="text-xs text-slate-400">
                Green bars satisfied all hard constraints; rose bars reported constraint violations.
              </p>
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={barData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis dataKey="solverId" stroke="#94A3B8" fontSize={11} />
                  <YAxis stroke="#94A3B8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0F172A',
                      borderColor: '#334155',
                      color: '#F8FAFC',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="weightedScore" name="Weighted Score">
                    {barData.map((entry) => (
                      <Cell
                        key={entry.solverId}
                        fill={entry.feasible ? '#22C55E' : '#F43F5E'}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* 2. Radar Chart: 5 Normalized Metrics */}
          <section className="rounded-xl border border-slate-800 bg-surface p-5 space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Normalized 5-Objective Trade-off Radar (Higher is Better)
              </h3>
              <p className="text-xs text-slate-400">
                Normalized across completed solvers from real computed objective values.
              </p>
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <RadarChart data={radarAxesData}>
                  <PolarGrid stroke="#334155" />
                  <PolarAngleAxis dataKey="metric" stroke="#CBD5E1" fontSize={11} />
                  <PolarRadiusAxis domain={[0, 1]} tick={false} axisLine={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0F172A',
                      borderColor: '#334155',
                      color: '#F8FAFC',
                      fontSize: '11px',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '11px' }} />
                  {completed.map(({ result }) => (
                    <Radar
                      key={result.solverId}
                      name={result.solverId}
                      dataKey={result.solverId}
                      stroke={SOLVER_COLORS[result.solverId]}
                      fill={SOLVER_COLORS[result.solverId]}
                      fillOpacity={0.14}
                    />
                  ))}
                </RadarChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* 3. Runtime vs Objective Scatter Plot */}
          <section className="rounded-xl border border-slate-800 bg-surface p-5 space-y-3 lg:col-span-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Runtime (ms) vs. Weighted Objective Score
              </h3>
              <p className="text-xs text-slate-400">
                Bottom-left is ideal (faster solve time and lower objective score).
              </p>
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis
                    type="number"
                    dataKey="wallTimeMs"
                    name="Wall Time"
                    unit=" ms"
                    stroke="#94A3B8"
                    fontSize={11}
                  />
                  <YAxis
                    type="number"
                    dataKey="weightedScore"
                    name="Score"
                    stroke="#94A3B8"
                    fontSize={11}
                  />
                  <ZAxis range={[90, 90]} />
                  <Tooltip
                    cursor={{ strokeDasharray: '3 3' }}
                    contentStyle={{
                      backgroundColor: '#0F172A',
                      borderColor: '#334155',
                      color: '#F8FAFC',
                      fontSize: '12px',
                    }}
                    formatter={(val: number, name: string) => [String(val), name]}
                    labelFormatter={(_label, payload) => {
                      const item = payload[0]?.payload as { solverId?: string } | undefined;
                      return item?.solverId ?? '';
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '11px' }} />
                  {scatterData.map((pt) => (
                    <Scatter
                      key={pt.solverId}
                      name={pt.solverId}
                      data={[pt]}
                      fill={SOLVER_COLORS[pt.solverId]}
                    />
                  ))}
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          </section>
        </div>
      )}

      {/* 4. Charger Schedule Gantt Chart */}
      <section className="rounded-xl border border-slate-800 bg-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Charger Assignment Gantt Chart (Chargers × 15-min Slots)
            </h3>
            <p className="text-xs text-slate-400">
              Each colored block represents an assigned EV charging slot; hover a cell for kW and IDs.
            </p>
          </div>
          {allocatable.length > 0 && activeGanttRow && (
            <label className="flex items-center gap-2 text-xs text-slate-300">
              Solver:
              <select
                value={activeGanttRow.result.solverId}
                onChange={(e) => { setSelectedGanttSolver(e.target.value); }}
                className="rounded-lg border border-slate-700 bg-bg px-3 py-1.5 font-mono text-xs"
              >
                {allocatable.map(({ result }) => (
                  <option key={result.solverId} value={result.solverId}>
                    {result.solverId} ({result.feasible ? 'feasible' : 'infeasible'})
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {!ganttLayout || ganttLayout.chargers.length === 0 ? (
          <EmptyState
            title="No schedule allocations to display"
            description="None of the completed solvers produced charging slot allocations for this run."
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <div className="inline-block min-w-full">
                <div
                  className="grid gap-1 font-mono text-[10px]"
                  style={{
                    gridTemplateColumns: `110px repeat(${String(numSlots)}, minmax(22px, 1fr))`,
                  }}
                >
                  <div className="px-2 py-1 text-slate-400">Charger</div>
                  {Array.from({ length: numSlots }, (_, slotIdx) => (
                    <div
                      key={slotIdx}
                      title={formatSlotTime(slotIdx)}
                      className="text-center text-slate-500"
                    >
                      {slotIdx % 4 === 0 ? formatSlotTime(slotIdx) : String(slotIdx)}
                    </div>
                  ))}

                  {ganttLayout.chargers.map((chargerId) => (
                    <div key={chargerId} className="contents">
                      <div className="flex items-center truncate px-2 py-1 font-semibold text-slate-200">
                        {chargerId}
                      </div>
                      {Array.from({ length: numSlots }, (_, slotIdx) => {
                        const alloc = ganttLayout.cellMap.get(`${chargerId}::${String(slotIdx)}`);
                        if (!alloc) {
                          return (
                            <div
                              key={slotIdx}
                              title={`${chargerId} · slot ${String(slotIdx)} (${formatSlotTime(slotIdx)}): idle`}
                              className="h-6 rounded-sm bg-bg/70 border border-slate-800/60"
                            />
                          );
                        }
                        const bg = ganttLayout.colorByVehicle.get(alloc.vehicleId) ?? '#3B82F6';
                        return (
                          <div
                            key={slotIdx}
                            title={`${alloc.vehicleId} @ ${chargerId} · ${formatSlotTime(slotIdx)} (slot ${String(slotIdx)}) · ${alloc.powerKw.toFixed(1)} kW`}
                            style={{ backgroundColor: bg }}
                            className="flex h-6 items-center justify-center overflow-hidden rounded-sm px-0.5 text-[9px] font-bold text-slate-950"
                          >
                            {alloc.vehicleId.replace(/^VEH0*/, 'V')}
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-800">
              {ganttLayout.vehicles.slice(0, 24).map((vid) => (
                <span
                  key={vid}
                  className="inline-flex items-center gap-1.5 rounded border border-slate-800 bg-bg/70 px-2 py-0.5 font-mono text-[10px] text-slate-300"
                >
                  <span
                    className="h-2.5 w-2.5 rounded-sm"
                    style={{ backgroundColor: ganttLayout.colorByVehicle.get(vid) }}
                  />
                  {vid}
                </span>
              ))}
              {ganttLayout.vehicles.length > 24 && (
                <span className="font-mono text-[10px] text-slate-500">
                  +{String(ganttLayout.vehicles.length - 24)} more EVs
                </span>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
