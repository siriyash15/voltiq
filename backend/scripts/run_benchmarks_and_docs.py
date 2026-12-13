"""Run >=30-seed benchmarks + real-dataset runs and generate docs/BENCHMARKS.md & README.md."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
for p in (
    BACKEND_ROOT / "packages" / "optimizer" / "src",
    BACKEND_ROOT / "packages" / "forecast" / "src",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from forecast.adapters import (  # noqa: E402
    AcnDataAdapter,
    OpenMeteoPvAdapter,
    PaloAltoAdapter,
    ProblemBuildConfig,
    TimeOfUseTariffAdapter,
    sessions_to_scheduling_problem,
)
from optimizer.bench import run_benchmark_cli  # noqa: E402
from optimizer.domain import SchedulingProblem  # noqa: E402


def _build_real_problems() -> list[tuple[str, SchedulingProblem]]:
    raw_dir = BACKEND_ROOT / "data" / "raw"
    meteo_path = raw_dir / "open_meteo_pasadena.json"
    acn_dir = raw_dir / "acn_office_01"
    pa_path = raw_dir / "palo_alto_ev.csv"

    if not (meteo_path.exists() and acn_dir.exists() and pa_path.exists()):
        return []

    solar_horizon = datetime(2024, 6, 3, 15, 0, tzinfo=UTC)
    solar = OpenMeteoPvAdapter().parse_json_bytes(
        meteo_path.read_bytes(),
        horizon_start=solar_horizon,
        num_slots=40,
        source_url="snapshot://open_meteo_pasadena.json",
    )
    tariff = TimeOfUseTariffAdapter().build_series(
        horizon_start=datetime(2024, 6, 3, 8, 0, tzinfo=UTC),
        num_slots=40,
    )

    problems: list[tuple[str, SchedulingProblem]] = []

    acn_ds = AcnDataAdapter().load_static_csv_dir(acn_dir)
    if acn_ds.sessions:
        acn_prob = sessions_to_scheduling_problem(
            acn_ds,
            solar,
            tariff,
            ProblemBuildConfig(
                problem_id="real-acn-2019-04-10",
                target_date=datetime(2019, 4, 10, 15, 0, tzinfo=UTC),
                horizon_start_hour=15,
                num_slots=40,
                grid_import_limit_kw=80.0,
                max_vehicles=10,
            ),
        )
        problems.append(("ACN-office_01 (2019-04-10)", acn_prob))

    pa_ds = PaloAltoAdapter().load_file(pa_path)
    if pa_ds.sessions:
        for label, dt_target, max_v in (
            ("PaloAlto-N8 (2017-07-20)", datetime(2017, 7, 20, 15, 0, tzinfo=UTC), 8),
            ("PaloAlto-N12 (2017-07-12)", datetime(2017, 7, 12, 15, 0, tzinfo=UTC), 12),
        ):
            pa_prob = sessions_to_scheduling_problem(
                pa_ds,
                solar,
                tariff,
                ProblemBuildConfig(
                    problem_id=label.lower().replace(" ", "-"),
                    target_date=dt_target,
                    horizon_start_hour=15,
                    num_slots=40,
                    grid_import_limit_kw=120.0,
                    max_vehicles=max_v,
                ),
            )
            problems.append((label, pa_prob))

    return problems


def render_benchmarks_markdown(summary: dict[str, Any], *, seeds: int, sizes: list[int]) -> str:
    lines: list[str] = [
        "# VoltIQ Multi-Solver Benchmark Report",
        "",
        "> **Auto-generated** by `python scripts/run_benchmarks_and_docs.py` directly from "
        "`data/benchmarks/bench_results.csv` and `data/benchmarks/bench_summary.json`. "
        "No values are entered manually.",
        "",
        f"- **Total Solver Evaluations**: `{summary['totalRuns']}`",
        f"- **Synthetic Size Sweep**: `N = {sizes}` (`{seeds}` seeds per size, "
        "identical instances across all 7 solvers)",
        "- **Quantum Disclosure**: `qubo_sa` (`dwave-samplers`) and `qubo_qaoa` "
        "(`qiskit_aer.AerSimulator`, <=12 qubits/sub-problem) run **classical simulations** "
        "(`isSimulated=true`).",
        "",
        "## 1. Synthetic Size Sweep (Mean +/- 95% CI)",
        "",
        "| Size | Solver | Feasible Rate | Repaired Rate | Score (95% CI) | "
        "Cost $ (Mean) | Peak kW (Mean) | Wall Time ms (Mean) | Max Qubits |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|",
    ]

    for entry in summary["summary"]:
        if entry["suite"] != "synthetic_sweep":
            continue
        ci_lo, ci_hi = entry["scoreCi95"]
        lines.append(
            f"| {entry['sizeLabel']} | `{entry['solverId']}` | "
            f"{entry['feasibleRate'] * 100:.1f}% | {entry['repairedRate'] * 100:.1f}% | "
            f"{entry['scoreMean']:.4f} [{ci_lo:.4f}, {ci_hi:.4f}] | "
            f"{entry['costMean']:.2f} | {entry['peakMean']:.2f} | "
            f"{entry['wallTimeMsMean']:.1f} | {entry['maxSubproblemQubits']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Paired Wilcoxon Signed-Rank Tests",
            "",
            "Negative `meanDiff` (`solverA - solverB`) indicates lower (better) "
            "weighted score for `solverA`.",
            "",
            "| Size | Comparison (`A` vs `B`) | n | Mean Score Diff (`A - B`) | "
            "Statistic | p-value |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for w in summary["wilcoxonPaired"]:
        stat_str = f"{w['statistic']:.2f}" if w["statistic"] is not None else "N/A"
        pval_str = f"{w['pValue']:.6f}" if w["pValue"] is not None else "N/A"
        lines.append(
            f"| {w['sizeLabel']} | `{w['solverA']}` vs `{w['solverB']}` | {w['n']} | "
            f"{w['meanDiff']:+.5f} | {stat_str} | {pval_str} |"
        )

    real_entries = [e for e in summary["summary"] if e["suite"] == "real_dataset"]
    if real_entries:
        lines.extend(
            [
                "",
                "## 3. Real-Dataset Instances (ACN-Data & Palo Alto + Open-Meteo PV)",
                "",
                "| Dataset Instance | Solver | Feasible | Repaired | Score | "
                "Cost $ | Peak kW | Wall Time ms |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for entry in real_entries:
            lines.append(
                f"| {entry['sizeLabel']} | `{entry['solverId']}` | "
                f"{entry['feasibleRate'] * 100:.0f}% | {entry['repairedRate'] * 100:.0f}% | "
                f"{entry['scoreMean']:.4f} | {entry['costMean']:.2f} | "
                f"{entry['peakMean']:.2f} | {entry['wallTimeMsMean']:.1f} |"
            )

    return "\n".join(lines) + "\n"


def render_readme_markdown(
    summary: dict[str, Any],
    forecast_manifest: dict[str, Any] | None,
    *,
    seeds: int,
    sizes: list[int],
) -> str:
    sizes_arg = " ".join(map(str, sizes))
    lines: list[str] = [
        "# VoltIQ — Corporate EV Charging Scheduler",
        "",
        "VoltIQ fairly benchmarks classical heuristics, metaheuristics, exact MILP (`highspy`), "
        "simulated annealing (`dwave-samplers`), and simulated QAOA (`qiskit` + `qiskit-aer`, "
        "<=12 qubits/sub-problem) on identical corporate-office EV charging instances.",
        "",
        "## Reproducible Commands",
        "",
        "```powershell",
        "# 1. Start Firebase Emulators + API + Web",
        "cd d:\\os\\backend; docker compose up -d --wait",
        "",
        "# 2. Run unit, property, API, simulator & emulator rules tests",
        "python -m ruff check .",
        "python -m mypy apps/api packages/optimizer/src packages/forecast/src "
        "packages/simulator/src scripts infra/rules-tests",
        "python -m pytest apps/api/tests packages/simulator/tests "
        "infra/rules-tests/test_emulator_and_rules.py packages/forecast/tests "
        "packages/optimizer/tests -p no:langsmith -v",
        "",
        "# 3. Train XGBoost demand/peak forecaster on Palo Alto data",
        "python scripts\\train_forecaster.py --version xgb-pa-v1 --max-days 90",
        "",
        "# 4. Reproduce benchmarks and regenerate BENCHMARKS.md & README.md",
        f"python scripts\\run_benchmarks_and_docs.py --seeds {seeds} --sizes {sizes_arg}",
        "",
        "# 5. Frontend OpenAPI codegen, typecheck, lint, build & E2E",
        "cd d:\\os\\frontend; npm run gen:api; npm run typecheck; npm run lint; "
        "npm run build; npm run test:e2e",
        "```",
        "",
        "## Benchmark Snapshot (Generated from CSV Output)",
        "",
        f"Across `{summary['totalRuns']}` runs (`{seeds}` seeds x sizes `{sizes}` + "
        "real ACN/Palo Alto datasets):",
        "",
        "| Size | Solver | Feasible | Score (95% CI) | Wall ms |",
        "|---|---|---:|---|---:|",
    ]
    for entry in summary["summary"]:
        if entry["suite"] != "synthetic_sweep":
            continue
        lo, hi = entry["scoreCi95"]
        lines.append(
            f"| {entry['sizeLabel']} | `{entry['solverId']}` | "
            f"{entry['feasibleRate'] * 100:.1f}% | {entry['scoreMean']:.4f} [{lo:.4f}, {hi:.4f}] | "
            f"{entry['wallTimeMsMean']:.1f} |"
        )

    if forecast_manifest:
        dm = forecast_manifest["demandMetrics"]
        bm = forecast_manifest["baselinePersistenceDemand"]
        pm = forecast_manifest["peakMetrics"]
        bp = forecast_manifest["baselinePersistencePeak"]
        ds_name = forecast_manifest["datasetProvenance"]["datasetName"]
        src_val = forecast_manifest["source"]
        tr_rows = forecast_manifest["trainRows"]
        te_rows = forecast_manifest["testRows"]
        lines.extend(
            [
                "",
                "## Short-Term Forecasting Snapshot (Chronological Split)",
                "",
                f"- **Model**: `{forecast_manifest['modelVersion']}` "
                f"(dataset `{ds_name}`, `source={src_val}`)",
                f"- **Train / Test Rows**: `{tr_rows}` / `{te_rows}`",
                f"- **15-min Demand MAE / RMSE**: XGBoost `{dm['mae']:.4f} / {dm['rmse']:.4f}` kW "
                f"vs. Naive Persistence `{bm['mae']:.4f} / {bm['rmse']:.4f}` kW",
                f"- **1-hr Peak Load MAE / RMSE**: XGBoost `{pm['mae']:.4f} / {pm['rmse']:.4f}` kW "
                f"vs. Naive Persistence `{bp['mae']:.4f} / {bp['rmse']:.4f}` kW",
            ]
        )

    lines.extend(
        [
            "",
            "See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) and [docs/SOLVERS.md](docs/SOLVERS.md) "
            "for full statistical tables and exact-vs-approximate formulations.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VoltIQ benchmarks and generate docs")
    parser.add_argument("--sizes", type=int, nargs="+", default=[4, 8, 12])
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args()

    out_csv = BACKEND_ROOT / "data" / "benchmarks" / "bench_results.csv"
    out_summary = BACKEND_ROOT / "data" / "benchmarks" / "bench_summary.json"

    if args.render_only and out_summary.exists():
        summary: dict[str, Any] = json.loads(out_summary.read_text(encoding="utf-8"))
    else:
        real_problems = _build_real_problems()
        rows, summary = run_benchmark_cli(
            sizes=args.sizes,
            seeds=args.seeds,
            out_csv=out_csv,
            out_summary_json=out_summary,
            extra_problems=real_problems,
        )
        print(f"Benchmarks finished: {len(rows)} rows written to {out_csv}")

    manifest_path = BACKEND_ROOT / "data" / "models" / "xgb-pa-v1" / "manifest.json"
    forecast_manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else None
    )

    bench_md = render_benchmarks_markdown(summary, seeds=args.seeds, sizes=args.sizes)
    (BACKEND_ROOT / "docs" / "BENCHMARKS.md").write_text(bench_md, encoding="utf-8")

    readme_md = render_readme_markdown(
        summary, forecast_manifest, seeds=args.seeds, sizes=args.sizes
    )
    (BACKEND_ROOT / "README.md").write_text(readme_md, encoding="utf-8")
    print("Generated docs/BENCHMARKS.md and README.md from benchmark output.")


if __name__ == "__main__":
    main()
