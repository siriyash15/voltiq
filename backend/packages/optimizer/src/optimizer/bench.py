"""Reproducible multi-solver benchmarking CLI with 95% CIs and Wilcoxon signed-rank tests."""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

from optimizer.contracts import DataSource, SolverId
from optimizer.domain import (
    ConnectorType,
    ObjectiveWeights,
    SchedulingProblem,
    SlotContext,
    SolverConfig,
    Station,
    Vehicle,
)
from optimizer.solvers import get_solver

ALL_BENCH_SOLVERS: tuple[SolverId, ...] = tuple(SolverId)


@dataclass(frozen=True)
class BenchmarkRow:
    suite: str
    size_label: str
    vehicle_count: int
    station_count: int
    num_slots: int
    seed: int
    solver_id: str
    data_source: str
    feasible: bool
    repaired: bool
    raw_feasible: bool | None
    weighted_score: float
    raw_weighted_score: float | None
    total_energy_cost: float
    peak_grid_kw: float
    renewable_utilization: float
    jains_fairness_index: float
    avg_waiting_slots: float
    wall_time_ms: float
    mip_gap: float | None
    is_simulated: bool
    qubits_used: int
    max_subproblem_qubits: int
    circuit_depth: int
    shots: int
    num_subproblems: int


def generate_benchmark_instance(num_vehicles: int, seed: int) -> SchedulingProblem:
    """Generate a deterministic, identical problem instance for all solvers at `(N, seed)`."""
    rng = np.random.default_rng(seed + num_vehicles * 1009)
    num_slots = min(40, max(12, 8 + num_vehicles))
    num_stations = max(2, math.ceil(num_vehicles * 0.65))

    stations = tuple(
        Station(
            station_id=f"S-{i + 1}",
            max_kw=22.0 if i % 2 == 0 else 11.0,
            connector_type=ConnectorType.TYPE2 if i % 2 == 0 else ConnectorType.CCS,
            lot="Bench-Lot",
        )
        for i in range(num_stations)
    )

    # Grid capacity sized realistically so instances are non-trivial yet typically feasible
    grid_cap = round(max(25.0, num_stations * 9.5), 2)
    slots: list[SlotContext] = []
    for t in range(num_slots):
        frac = t / max(1, num_slots - 1)
        solar_kw = round(max(0.0, (num_stations * 3.5) * math.sin(math.pi * frac)), 3)
        tariff = 0.18 if 0.35 <= frac <= 0.70 else (0.36 if frac > 0.70 else 0.22)
        slots.append(
            SlotContext(
                slot_index=t,
                tariff_per_kwh=tariff,
                solar_kw=solar_kw,
                grid_import_limit_kw=grid_cap,
                source=DataSource.SYNTHETIC,
            )
        )

    vehicles: list[Vehicle] = []
    for i in range(num_vehicles):
        arr = int(rng.integers(0, max(1, num_slots // 2)))
        span = int(rng.integers(max(4, num_slots // 3), num_slots - arr + 1))
        dead = min(num_slots, max(arr + 3, arr + span))
        battery = float(rng.choice([45.0, 60.0, 75.0]))
        arr_soc = round(float(rng.uniform(0.15, 0.45)), 3)
        delta_soc = round(float(rng.uniform(0.10, 0.25)), 3)
        vehicles.append(
            Vehicle(
                vehicle_id=f"EV-{i + 1}",
                battery_kwh=battery,
                arrival_soc=arr_soc,
                target_soc=round(min(0.95, arr_soc + delta_soc), 3),
                arrival_slot=arr,
                deadline_slot=dead,
                max_charge_kw=float(rng.choice([11.0, 22.0])),
            )
        )

    return SchedulingProblem(
        problem_id=f"bench-N{num_vehicles}-s{seed}",
        vehicles=tuple(vehicles),
        stations=stations,
        slots=tuple(slots),
        num_slots=num_slots,
        weights=ObjectiveWeights(),
        source=DataSource.SYNTHETIC,
    )


def evaluate_problem_all_solvers(
    problem: SchedulingProblem,
    *,
    suite: str,
    size_label: str,
    seed: int,
    solvers: tuple[SolverId, ...] = ALL_BENCH_SOLVERS,
    config: SolverConfig | None = None,
) -> list[BenchmarkRow]:
    """Run every solver on the exact same SchedulingProblem instance."""
    cfg = config or SolverConfig(
        seed=seed,
        time_limit_seconds=8.0,
        qaoa_layers=1,
        qaoa_shots=64,
        sa_num_reads=24,
        ga_population_size=18,
        ga_generations=14,
        pso_particles=14,
        pso_iterations=14,
    )
    rows: list[BenchmarkRow] = []
    for sid in solvers:
        res = get_solver(sid).solve(problem, cfg)
        qt = res.quantum_telemetry
        rows.append(
            BenchmarkRow(
                suite=suite,
                size_label=size_label,
                vehicle_count=len(problem.vehicles),
                station_count=len(problem.stations),
                num_slots=problem.num_slots,
                seed=seed,
                solver_id=sid.value,
                data_source=problem.source.value,
                feasible=res.feasible,
                repaired=res.repaired,
                raw_feasible=res.raw_feasible,
                weighted_score=res.metrics.weighted_score,
                raw_weighted_score=res.raw_metrics.weighted_score if res.raw_metrics else None,
                total_energy_cost=res.metrics.total_energy_cost,
                peak_grid_kw=res.metrics.peak_grid_kw,
                renewable_utilization=res.metrics.renewable_utilization,
                jains_fairness_index=res.metrics.jains_fairness_index,
                avg_waiting_slots=res.metrics.avg_waiting_slots,
                wall_time_ms=res.wall_time_ms,
                mip_gap=res.mip_gap,
                is_simulated=qt.is_simulated if qt else False,
                qubits_used=qt.qubits_used if qt else 0,
                max_subproblem_qubits=qt.max_subproblem_qubits if qt else 0,
                circuit_depth=qt.circuit_depth if qt else 0,
                shots=qt.shots if qt else 0,
                num_subproblems=qt.num_subproblems if qt else 0,
            )
        )
    return rows


def mean_ci95(values: list[float]) -> tuple[float, float, float]:
    """Return (mean, ci_low, ci_high) using Student's t 95% confidence interval."""
    arr = np.asarray(values, dtype=float)
    n = len(arr)
    if n == 0:
        return 0.0, 0.0, 0.0
    m = float(np.mean(arr))
    if n < 2:
        return m, m, m
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    if se <= 1e-12:
        return m, m, m
    t_crit = float(stats.t.ppf(0.975, df=n - 1))
    margin = t_crit * se
    return m, m - margin, m + margin


def wilcoxon_paired(a: list[float], b: list[float]) -> tuple[float | None, float | None]:
    """Paired Wilcoxon signed-rank test on equal-length arrays (handles all-zero diffs)."""
    if len(a) != len(b) or len(a) < 2:
        return None, None
    diffs = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if np.all(np.abs(diffs) <= 1e-12):
        return 0.0, 1.0
    res = stats.wilcoxon(a, b, zero_method="wilcox")
    return float(res.statistic), float(res.pvalue)


def summarize_benchmark_rows(rows: list[BenchmarkRow]) -> dict[str, Any]:
    """Aggregate per-(suite, size, solver) metrics with 95% CIs and Wilcoxon paired tests."""
    groups: dict[tuple[str, str, str], list[BenchmarkRow]] = {}
    for row in rows:
        groups.setdefault((row.suite, row.size_label, row.solver_id), []).append(row)

    summary_entries: list[dict[str, Any]] = []
    for (suite, size_label, solver_id), items in sorted(groups.items()):
        scores = [r.weighted_score for r in items]
        costs = [r.total_energy_cost for r in items]
        peaks = [r.peak_grid_kw for r in items]
        times = [r.wall_time_ms for r in items]
        fair = [r.jains_fairness_index for r in items]
        ren = [r.renewable_utilization for r in items]

        s_mean, s_lo, s_hi = mean_ci95(scores)
        c_mean, c_lo, c_hi = mean_ci95(costs)
        p_mean, p_lo, p_hi = mean_ci95(peaks)
        t_mean, t_lo, t_hi = mean_ci95(times)
        f_mean, _, _ = mean_ci95(fair)
        r_mean, _, _ = mean_ci95(ren)

        summary_entries.append(
            {
                "suite": suite,
                "sizeLabel": size_label,
                "solverId": solver_id,
                "n": len(items),
                "feasibleRate": round(sum(1 for x in items if x.feasible) / len(items), 4),
                "repairedRate": round(sum(1 for x in items if x.repaired) / len(items), 4),
                "scoreMean": round(s_mean, 5),
                "scoreCi95": [round(s_lo, 5), round(s_hi, 5)],
                "costMean": round(c_mean, 4),
                "costCi95": [round(c_lo, 4), round(c_hi, 4)],
                "peakMean": round(p_mean, 4),
                "peakCi95": [round(p_lo, 4), round(p_hi, 4)],
                "renewableMean": round(r_mean, 4),
                "fairnessMean": round(f_mean, 4),
                "wallTimeMsMean": round(t_mean, 3),
                "wallTimeMsCi95": [round(t_lo, 3), round(t_hi, 3)],
                "isSimulated": any(x.is_simulated for x in items),
                "maxSubproblemQubits": max(x.max_subproblem_qubits for x in items),
                "avgTotalQubits": round(float(np.mean([x.qubits_used for x in items])), 1),
                "avgCircuitDepth": round(float(np.mean([x.circuit_depth for x in items])), 1),
            }
        )

    # Paired Wilcoxon tests on synthetic sweep comparing solvers vs greedy_edf and milp_highs
    wilcoxon_tests: list[dict[str, Any]] = []
    sweep_sizes = sorted({r.size_label for r in rows if r.suite == "synthetic_sweep"})
    for size_label in sweep_sizes:
        by_solver_seed: dict[str, dict[int, float]] = {}
        for r in rows:
            if r.suite == "synthetic_sweep" and r.size_label == size_label:
                by_solver_seed.setdefault(r.solver_id, {})[r.seed] = r.weighted_score

        for target, ref in (
            ("milp_highs", "greedy_edf"),
            ("genetic_algorithm", "greedy_edf"),
            ("qubo_sa", "greedy_edf"),
            ("qubo_qaoa", "greedy_edf"),
            ("qubo_qaoa", "milp_highs"),
            ("qubo_sa", "milp_highs"),
        ):
            if target not in by_solver_seed or ref not in by_solver_seed:
                continue
            common_seeds = sorted(
                set(by_solver_seed[target].keys()) & set(by_solver_seed[ref].keys())
            )
            if len(common_seeds) < 2:
                continue
            vals_a = [by_solver_seed[target][s] for s in common_seeds]
            vals_b = [by_solver_seed[ref][s] for s in common_seeds]
            stat, pval = wilcoxon_paired(vals_a, vals_b)
            wilcoxon_tests.append(
                {
                    "sizeLabel": size_label,
                    "solverA": target,
                    "solverB": ref,
                    "n": len(common_seeds),
                    "meanDiff": round(float(np.mean(np.array(vals_a) - np.array(vals_b))), 5),
                    "statistic": round(stat, 4) if stat is not None else None,
                    "pValue": round(pval, 6) if pval is not None else None,
                }
            )

    return {
        "totalRuns": len(rows),
        "summary": summary_entries,
        "wilcoxonPaired": wilcoxon_tests,
    }


def write_benchmark_csv(rows: list[BenchmarkRow], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(BenchmarkRow.__dataclass_fields__.keys())
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: getattr(row, k) for k in fieldnames})


def run_benchmark_cli(
    *,
    sizes: list[int],
    seeds: int,
    out_csv: Path,
    out_summary_json: Path,
    extra_problems: list[tuple[str, SchedulingProblem]] | None = None,
) -> tuple[list[BenchmarkRow], dict[str, Any]]:
    all_rows: list[BenchmarkRow] = []

    for size in sizes:
        for seed in range(seeds):
            problem = generate_benchmark_instance(size, seed)
            rows = evaluate_problem_all_solvers(
                problem,
                suite="synthetic_sweep",
                size_label=f"N={size}",
                seed=seed,
            )
            all_rows.extend(rows)

    for label, real_prob in extra_problems or []:
        rows = evaluate_problem_all_solvers(
            real_prob,
            suite="real_dataset",
            size_label=label,
            seed=42,
        )
        all_rows.extend(rows)

    write_benchmark_csv(all_rows, out_csv)
    summary = summarize_benchmark_rows(all_rows)
    out_summary_json.parent.mkdir(parents=True, exist_ok=True)
    out_summary_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return all_rows, summary


def main() -> None:
    parser = argparse.ArgumentParser(description="VoltIQ Multi-Solver Benchmark CLI")
    parser.add_argument("--sizes", type=int, nargs="+", default=[4, 8, 12])
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--out-csv", type=Path, default=Path("data/benchmarks/bench_results.csv"))
    parser.add_argument(
        "--out-summary",
        type=Path,
        default=Path("data/benchmarks/bench_summary.json"),
    )
    args = parser.parse_args()

    if args.seeds < 1:
        raise SystemExit("--seeds must be >= 1")

    rows, summary = run_benchmark_cli(
        sizes=args.sizes,
        seeds=args.seeds,
        out_csv=args.out_csv,
        out_summary_json=args.out_summary,
    )
    print(f"Completed {len(rows)} solver runs -> {args.out_csv}")
    print(f"Summary written -> {args.out_summary} (totalRuns={summary['totalRuns']})")


if __name__ == "__main__":
    main()
