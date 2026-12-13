"""Train and version the XGBoost short-term demand & peak load forecaster on real EV data."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
for p in (
    BACKEND_ROOT / "packages" / "forecast" / "src",
    BACKEND_ROOT / "packages" / "optimizer" / "src",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from forecast.adapters import AcnDataAdapter, PaloAltoAdapter  # noqa: E402
from forecast.model import train_xgboost_forecaster  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Train VoltIQ XGBoost demand & peak forecaster")
    parser.add_argument(
        "--dataset",
        choices=("palo_alto", "acn"),
        default="palo_alto",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=BACKEND_ROOT / "data" / "raw" / "palo_alto_ev.csv",
    )
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=BACKEND_ROOT / "data" / "models",
    )
    parser.add_argument("--version", default="xgb-v1")
    parser.add_argument("--max-days", type=int, default=90)
    args = parser.parse_args()

    if args.dataset == "palo_alto":
        dataset = PaloAltoAdapter().load_file(args.input)
    else:
        dataset = AcnDataAdapter().load_file(args.input)

    out_dir, report = train_xgboost_forecaster(
        dataset,
        args.artifact_dir,
        model_version=args.version,
        max_days=args.max_days,
    )
    print(f"Saved model artifact: {out_dir}")
    print(
        f"Split: train={report.train_rows} ({report.train_start} .. {report.train_end}), "
        f"test={report.test_rows} ({report.test_start} .. {report.test_end})"
    )
    print(
        f"Demand MAE/RMSE -> XGBoost: {report.demand_metrics.mae:.4f} / "
        f"{report.demand_metrics.rmse:.4f} | "
        f"Naive Persistence: {report.baseline_persistence_demand.mae:.4f} / "
        f"{report.baseline_persistence_demand.rmse:.4f} | "
        f"Seasonal-96: {report.baseline_seasonal_demand.mae:.4f} / "
        f"{report.baseline_seasonal_demand.rmse:.4f}"
    )
    print(
        f"Peak   MAE/RMSE -> XGBoost: {report.peak_metrics.mae:.4f} / "
        f"{report.peak_metrics.rmse:.4f} | "
        f"Naive Persistence: {report.baseline_persistence_peak.mae:.4f} / "
        f"{report.baseline_persistence_peak.rmse:.4f} | "
        f"Seasonal-96: {report.baseline_seasonal_peak.mae:.4f} / "
        f"{report.baseline_seasonal_peak.rmse:.4f}"
    )


if __name__ == "__main__":
    main()
