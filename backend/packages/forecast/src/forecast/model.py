"""XGBoost demand & peak load trainer with chronological split, baselines & versioned artifacts."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from xgboost import XGBRegressor

from forecast.adapters.base import DatasetProvenance, StandardizedDataset
from forecast.features import build_supervised_features, sessions_to_slot_frame
from optimizer.contracts import DataSource


@dataclass(frozen=True)
class RegressionMetrics:
    mae: float
    rmse: float


@dataclass(frozen=True)
class ForecastTrainingReport:
    model_version: str
    trained_at: str
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    train_rows: int
    test_rows: int
    feature_columns: tuple[str, ...]
    demand_metrics: RegressionMetrics
    peak_metrics: RegressionMetrics
    baseline_persistence_demand: RegressionMetrics
    baseline_seasonal_demand: RegressionMetrics
    baseline_persistence_peak: RegressionMetrics
    baseline_seasonal_peak: RegressionMetrics
    dataset_name: str
    dataset_sha256: str
    source: DataSource


def _compute_reg_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> RegressionMetrics:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(root_mean_squared_error(y_true, y_pred))
    return RegressionMetrics(mae=round(mae, 6), rmse=round(rmse, 6))


def train_xgboost_forecaster(
    dataset: StandardizedDataset,
    artifact_root: Path,
    *,
    model_version: str | None = None,
    train_ratio: float = 0.80,
    max_days: int | None = 60,
    peak_horizon_slots: int = 4,
    seed: int = 42,
) -> tuple[Path, ForecastTrainingReport]:
    """Train demand & peak XGBoost models on a chronological split and save versioned artifacts."""
    if not (0.5 <= train_ratio <= 0.95):
        raise ValueError("train_ratio must be in [0.5, 0.95]")

    slot_df = sessions_to_slot_frame(dataset, slot_duration_minutes=15, max_days=max_days)
    prepared = build_supervised_features(slot_df, peak_horizon_slots=peak_horizon_slots)
    df = prepared.frame

    split_idx = math.floor(len(df) * train_ratio)
    if split_idx < 10 or (len(df) - split_idx) < 5:
        raise ValueError(f"Chronological split too small: total={len(df)}, split_idx={split_idx}")

    train_df = df.iloc[:split_idx]
    test_df = df.iloc[split_idx:]

    train_end_ts = train_df["timestamp"].iloc[-1]
    test_start_ts = test_df["timestamp"].iloc[0]
    if train_end_ts >= test_start_ts:
        raise ValueError("Chronological split invariant violated: train_end >= test_start")

    cols = list(prepared.feature_columns)
    x_train = train_df[cols].to_numpy(dtype=float)
    x_test = test_df[cols].to_numpy(dtype=float)

    y_train_demand = train_df[prepared.demand_target_col].to_numpy(dtype=float)
    y_test_demand = test_df[prepared.demand_target_col].to_numpy(dtype=float)
    y_train_peak = train_df[prepared.peak_target_col].to_numpy(dtype=float)
    y_test_peak = test_df[prepared.peak_target_col].to_numpy(dtype=float)

    demand_model = XGBRegressor(
        n_estimators=140,
        max_depth=4,
        learning_rate=0.06,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=seed,
        objective="reg:squarederror",
        n_jobs=1,
    )
    demand_model.fit(x_train, y_train_demand)
    pred_demand = np.maximum(0.0, demand_model.predict(x_test))

    peak_model = XGBRegressor(
        n_estimators=140,
        max_depth=4,
        learning_rate=0.06,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=seed,
        objective="reg:squarederror",
        n_jobs=1,
    )
    peak_model.fit(x_train, y_train_peak)
    pred_peak = np.maximum(0.0, peak_model.predict(x_test))

    # Naive baselines on exact same test split
    pers_demand = test_df["lag_1"].to_numpy(dtype=float)
    seas_demand = test_df["lag_96"].to_numpy(dtype=float)
    pers_peak = test_df["rolling_max_4"].to_numpy(dtype=float)
    seas_peak = test_df["lag_96"].to_numpy(dtype=float)

    version = model_version or datetime.now(tz=UTC).strftime("xgb-v%Y%m%d-%H%M%S")
    artifact_dir = artifact_root / version
    artifact_dir.mkdir(parents=True, exist_ok=True)

    demand_model.save_model(str(artifact_dir / "demand_model.json"))
    peak_model.save_model(str(artifact_dir / "peak_model.json"))

    prov: DatasetProvenance = dataset.provenance
    report = ForecastTrainingReport(
        model_version=version,
        trained_at=datetime.now(tz=UTC).isoformat(),
        train_start=str(train_df["timestamp"].iloc[0].isoformat()),
        train_end=str(train_end_ts.isoformat()),
        test_start=str(test_start_ts.isoformat()),
        test_end=str(test_df["timestamp"].iloc[-1].isoformat()),
        train_rows=len(train_df),
        test_rows=len(test_df),
        feature_columns=prepared.feature_columns,
        demand_metrics=_compute_reg_metrics(y_test_demand, pred_demand),
        peak_metrics=_compute_reg_metrics(y_test_peak, pred_peak),
        baseline_persistence_demand=_compute_reg_metrics(y_test_demand, pers_demand),
        baseline_seasonal_demand=_compute_reg_metrics(y_test_demand, seas_demand),
        baseline_persistence_peak=_compute_reg_metrics(y_test_peak, pers_peak),
        baseline_seasonal_peak=_compute_reg_metrics(y_test_peak, seas_peak),
        dataset_name=prov.dataset_name,
        dataset_sha256=prov.sha256,
        source=prov.source,
    )

    manifest: dict[str, Any] = {
        "modelVersion": report.model_version,
        "trainedAt": report.trained_at,
        "trainStart": report.train_start,
        "trainEnd": report.train_end,
        "testStart": report.test_start,
        "testEnd": report.test_end,
        "trainRows": report.train_rows,
        "testRows": report.test_rows,
        "featureColumns": list(report.feature_columns),
        "demandMetrics": asdict(report.demand_metrics),
        "peakMetrics": asdict(report.peak_metrics),
        "baselinePersistenceDemand": asdict(report.baseline_persistence_demand),
        "baselineSeasonalDemand": asdict(report.baseline_seasonal_demand),
        "baselinePersistencePeak": asdict(report.baseline_persistence_peak),
        "baselineSeasonalPeak": asdict(report.baseline_seasonal_peak),
        "datasetProvenance": {
            "datasetName": prov.dataset_name,
            "sourceUrl": prov.source_url,
            "fetchedAt": prov.fetched_at.isoformat(),
            "sha256": prov.sha256,
            "preprocessingSteps": list(prov.preprocessing_steps),
            "source": prov.source.value,
        },
        "source": report.source.value,
    }
    (artifact_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return artifact_dir, report
