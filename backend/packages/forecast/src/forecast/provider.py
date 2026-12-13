"""ForecastProvider interface, versioned XGBoost inference, and optimizer consumption helper."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from xgboost import XGBRegressor

from forecast.features import FEATURE_COLUMNS, features_for_timestamp
from forecast.model import RegressionMetrics
from optimizer.contracts import DataSource
from optimizer.domain import SchedulingProblem, SlotContext


@dataclass(frozen=True)
class DemandForecastSeries:
    timestamps: tuple[datetime, ...]
    predicted_demand_kw: tuple[float, ...]
    predicted_peak_kw: tuple[float, ...]
    model_version: str
    source: DataSource
    demand_metrics: RegressionMetrics | None = None
    peak_metrics: RegressionMetrics | None = None
    baseline_demand_metrics: RegressionMetrics | None = None


class ForecastProvider(Protocol):
    """Clear interface consumed by the optimizer and API to obtain short-term demand forecasts."""

    @property
    def model_version(self) -> str: ...

    @property
    def source(self) -> DataSource: ...

    def predict_horizon(
        self,
        *,
        horizon_start: datetime,
        num_slots: int,
        slot_duration_minutes: int = 15,
        history_demand_kw: list[float] | None = None,
        history_active_sessions: list[float] | None = None,
        history_arrivals: list[float] | None = None,
    ) -> DemandForecastSeries: ...


class NaivePersistenceForecastProvider:
    """Deterministic naive baseline provider (uses lag-1 / lag-96 persistence)."""

    def __init__(
        self,
        *,
        source: DataSource = DataSource.REAL,
        model_version: str = "naive-persistence-v1",
    ) -> None:
        self._source = source
        self._model_version = model_version

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def source(self) -> DataSource:
        return self._source

    def predict_horizon(
        self,
        *,
        horizon_start: datetime,
        num_slots: int,
        slot_duration_minutes: int = 15,
        history_demand_kw: list[float] | None = None,
        history_active_sessions: list[float] | None = None,
        history_arrivals: list[float] | None = None,
    ) -> DemandForecastSeries:
        _ = (history_active_sessions, history_arrivals)
        hist = list(history_demand_kw or [])
        last_val = float(hist[-1]) if hist else 0.0
        peak_val = float(max(hist[-4:])) if hist else 0.0
        start_utc = horizon_start if horizon_start.tzinfo else horizon_start.replace(tzinfo=UTC)
        delta = timedelta(minutes=slot_duration_minutes)

        timestamps = tuple(start_utc + delta * i for i in range(num_slots))
        demands = tuple(
            round(float(hist[-96 + (i % 96)] if len(hist) >= 96 else last_val), 4)
            for i in range(num_slots)
        )
        peaks = tuple(round(max(peak_val, d), 4) for d in demands)
        return DemandForecastSeries(
            timestamps=timestamps,
            predicted_demand_kw=demands,
            predicted_peak_kw=peaks,
            model_version=self._model_version,
            source=self._source,
        )


class XgboostForecastProvider:
    """Loads a versioned XGBoost artifact directory and forecasts 15-min demand & peak load."""

    def __init__(self, artifact_dir: Path) -> None:
        manifest_path = artifact_dir / "manifest.json"
        demand_path = artifact_dir / "demand_model.json"
        peak_path = artifact_dir / "peak_model.json"
        if not (manifest_path.exists() and demand_path.exists() and peak_path.exists()):
            raise FileNotFoundError(f"Incomplete forecast artifact directory: {artifact_dir}")

        self.manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        self._model_version = str(self.manifest["modelVersion"])
        self._source = DataSource(str(self.manifest.get("source", DataSource.REAL.value)))
        self.feature_columns: tuple[str, ...] = tuple(
            self.manifest.get("featureColumns", FEATURE_COLUMNS)
        )

        self._demand_model = XGBRegressor()
        self._demand_model.load_model(str(demand_path))
        self._peak_model = XGBRegressor()
        self._peak_model.load_model(str(peak_path))

        dm = self.manifest.get("demandMetrics")
        pm = self.manifest.get("peakMetrics")
        bm = self.manifest.get("baselinePersistenceDemand")
        self.demand_metrics = (
            RegressionMetrics(mae=float(dm["mae"]), rmse=float(dm["rmse"])) if dm else None
        )
        self.peak_metrics = (
            RegressionMetrics(mae=float(pm["mae"]), rmse=float(pm["rmse"])) if pm else None
        )
        self.baseline_demand_metrics = (
            RegressionMetrics(mae=float(bm["mae"]), rmse=float(bm["rmse"])) if bm else None
        )

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def source(self) -> DataSource:
        return self._source

    def predict_horizon(
        self,
        *,
        horizon_start: datetime,
        num_slots: int,
        slot_duration_minutes: int = 15,
        history_demand_kw: list[float] | None = None,
        history_active_sessions: list[float] | None = None,
        history_arrivals: list[float] | None = None,
    ) -> DemandForecastSeries:
        start_utc = horizon_start if horizon_start.tzinfo else horizon_start.replace(tzinfo=UTC)
        delta = timedelta(minutes=slot_duration_minutes)

        hist_d = list(history_demand_kw or [0.0])
        hist_s = list(history_active_sessions or [0.0])
        hist_a = list(history_arrivals or [0.0])

        timestamps: list[datetime] = []
        demands: list[float] = []
        peaks: list[float] = []

        for idx in range(num_slots):
            ts = start_utc + delta * idx
            feat_dict = features_for_timestamp(ts, hist_d, hist_s, hist_a)
            row = np.array([[feat_dict[col] for col in self.feature_columns]], dtype=float)
            pred_d = max(0.0, float(self._demand_model.predict(row)[0]))
            pred_p = max(pred_d, float(self._peak_model.predict(row)[0]))

            timestamps.append(ts)
            demands.append(round(pred_d, 4))
            peaks.append(round(pred_p, 4))

            hist_d.append(pred_d)
            hist_s.append(hist_s[-1] if hist_s else 0.0)
            hist_a.append(0.0)

        return DemandForecastSeries(
            timestamps=tuple(timestamps),
            predicted_demand_kw=tuple(demands),
            predicted_peak_kw=tuple(peaks),
            model_version=self._model_version,
            source=self._source,
            demand_metrics=self.demand_metrics,
            peak_metrics=self.peak_metrics,
            baseline_demand_metrics=self.baseline_demand_metrics,
        )


def load_versioned_forecaster(artifact_dir: Path) -> XgboostForecastProvider:
    """Load a versioned XGBoost forecast artifact directory."""
    return XgboostForecastProvider(artifact_dir)


def apply_demand_forecast_to_problem(
    problem: SchedulingProblem,
    forecast: DemandForecastSeries,
    *,
    background_load_factor: float = 0.25,
    min_grid_limit_kw: float = 15.0,
) -> SchedulingProblem:
    """Consume a DemandForecastSeries to reserve unscheduled background EV load headroom."""
    if len(forecast.predicted_demand_kw) != problem.num_slots:
        raise ValueError(
            f"Forecast length ({len(forecast.predicted_demand_kw)}) "
            f"!= problem.num_slots ({problem.num_slots})"
        )
    if not (0.0 <= background_load_factor <= 1.0):
        raise ValueError("background_load_factor must be in [0.0, 1.0]")

    updated_slots = tuple(
        SlotContext(
            slot_index=slot.slot_index,
            tariff_per_kwh=slot.tariff_per_kwh,
            solar_kw=slot.solar_kw,
            grid_import_limit_kw=round(
                max(
                    min_grid_limit_kw,
                    slot.grid_import_limit_kw
                    - background_load_factor * forecast.predicted_demand_kw[slot.slot_index],
                ),
                4,
            ),
            source=slot.source,
        )
        for slot in problem.slots
    )
    return SchedulingProblem(
        problem_id=problem.problem_id,
        vehicles=problem.vehicles,
        stations=problem.stations,
        slots=updated_slots,
        slot_duration_minutes=problem.slot_duration_minutes,
        horizon_start_time=problem.horizon_start_time,
        num_slots=problem.num_slots,
        power_levels_kw=problem.power_levels_kw,
        weights=problem.weights,
        source=problem.source,
    )
