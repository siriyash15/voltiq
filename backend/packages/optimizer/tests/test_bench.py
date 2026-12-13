"""Unit tests for the reproducible benchmark runner, CIs, and Wilcoxon paired tests."""

from __future__ import annotations

from pathlib import Path

from optimizer.bench import (
    mean_ci95,
    run_benchmark_cli,
    wilcoxon_paired,
)


def test_ci95_and_wilcoxon_helpers() -> None:
    m, lo, hi = mean_ci95([0.20, 0.25, 0.30, 0.22, 0.28])
    assert lo < m < hi

    stat, pval = wilcoxon_paired([0.20, 0.21, 0.19, 0.22, 0.20], [0.30, 0.31, 0.29, 0.32, 0.30])
    assert stat is not None and pval is not None
    assert pval < 0.1

    stat_eq, pval_eq = wilcoxon_paired([0.2, 0.2, 0.2], [0.2, 0.2, 0.2])
    assert stat_eq == 0.0 and pval_eq == 1.0


def test_benchmark_cli_produces_identical_instance_csv_and_summary(tmp_path: Path) -> None:
    out_csv = tmp_path / "bench.csv"
    out_json = tmp_path / "summary.json"
    rows, summary = run_benchmark_cli(
        sizes=[4],
        seeds=2,
        out_csv=out_csv,
        out_summary_json=out_json,
    )
    # 1 size * 2 seeds * 7 solvers = 14 rows
    assert len(rows) == 14
    assert out_csv.exists()
    assert out_json.exists()
    assert summary["totalRuns"] == 14
    assert len(summary["summary"]) == 7
    assert any(w["solverA"] == "milp_highs" for w in summary["wilcoxonPaired"])
