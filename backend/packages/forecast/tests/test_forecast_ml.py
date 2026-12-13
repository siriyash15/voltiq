"""Phase 3 tests for XGBoost forecasting, chronological split, baselines & optimizer usage."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from forecast import (
    DatasetProvenance,
    NaivePersistenceForecastProvider,
    PaloAltoAdapter,
    StandardizedDataset,
    StandardizedSession,
    apply_demand_forecast_to_problem,
    load_versioned_forecaster,
    train_xgboost_forecaster,
)
from optimizer import (
    ConnectorType,
    DataSource,
    MilpHighsSolver,
    ObjectiveWeights,
    SchedulingProblem,
    SlotContext,
    Station,
    Vehicle,
)


def _multi_day_dataset(num_days: int = 10) -> StandardizedDataset:
    base = datetime(2025, 1, 6, 0, 0, tzinfo=UTC)
    sessions: list[StandardizedSession] = []
    idx = 0
    for day in range(num_days):
        day_start = base + timedelta(days=day)
        # Morning corporate wave (08:00 - 13:00) & midday wave (11:00 - 16:00)
        for wave_hour, kwh in ((8, 16.0), (9, 22.0), (11, 14.0), (13, 18.0)):
            arr = day_start + timedelta(hours=wave_hour)
            dep = arr + timedelta(hours=4)
            sessions.append(
                StandardizedSession(
                    session_id=f"s-{idx}",
                    station_id=f"ST-{(idx % 3) + 1}",
                    arrival_time=arr,
                    departure_time=dep,
                    done_charging_time=arr + timedelta(hours=2, minutes=30),
                    energy_delivered_kwh=kwh + (day % 3) * 1.5,
                    max_power_kw=11.0,
                    connector_type=ConnectorType.TYPE2,
                    source=DataSource.SYNTHETIC,
                )
            )
            idx += 1

    return StandardizedDataset(
        provenance=DatasetProvenance(
            dataset_name="synthetic-test-waves",
            source_url="synthetic://test-waves",
            fetched_at=datetime.now(tz=UTC),
            sha256="0" * 64,
            preprocessing_steps=("synthetic_multi_day_fixture",),
            source=DataSource.SYNTHETIC,
        ),
        sessions=tuple(sessions),
    )


def test_train_xgboost_chronological_split_and_artifact_loading(tmp_path: Path) -> None:
    ds = _multi_day_dataset(num_days=10)
    artifact_dir, report = train_xgboost_forecaster(
        ds,
        tmp_path,
        model_version="xgb-test-v1",
        train_ratio=0.80,
        max_days=None,
    )

    assert report.model_version == "xgb-test-v1"
    assert report.train_end < report.test_start
    assert report.train_rows > report.test_rows
    assert (artifact_dir / "demand_model.json").exists()
    assert (artifact_dir / "peak_model.json").exists()
    manifest = json.loads((artifact_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"] == "synthetic"
    assert manifest["demandMetrics"]["mae"] >= 0.0
    assert manifest["baselinePersistenceDemand"]["rmse"] >= 0.0

    # Load versioned forecaster and compare against Naive provider via unified interface
    xgb_provider = load_versioned_forecaster(artifact_dir)
    naive_provider = NaivePersistenceForecastProvider(source=DataSource.SYNTHETIC)
    horizon_start = datetime(2025, 1, 16, 8, 0, tzinfo=UTC)
    history = [5.0, 12.0, 18.5, 22.0] * 25

    xgb_fc = xgb_provider.predict_horizon(
        horizon_start=horizon_start,
        num_slots=8,
        history_demand_kw=history,
        history_active_sessions=[2.0] * 100,
        history_arrivals=[1.0] * 100,
    )
    naive_fc = naive_provider.predict_horizon(
        horizon_start=horizon_start,
        num_slots=8,
        history_demand_kw=history,
    )

    assert len(xgb_fc.predicted_demand_kw) == 8
    assert len(xgb_fc.predicted_peak_kw) == 8
    assert all(
        p >= d for p, d in zip(xgb_fc.predicted_peak_kw, xgb_fc.predicted_demand_kw, strict=True)
    )
    assert xgb_fc.model_version == "xgb-test-v1"
    assert len(naive_fc.predicted_demand_kw) == 8

    # Consume forecast inside optimizer SchedulingProblem and solve with MILP
    slots = tuple(
        SlotContext(
            slot_index=t,
            tariff_per_kwh=0.22,
            solar_kw=6.0,
            grid_import_limit_kw=35.0,
            source=DataSource.SYNTHETIC,
        )
        for t in range(8)
    )
    problem = SchedulingProblem(
        problem_id="fc-opt",
        vehicles=(Vehicle("EV-1", 50.0, 0.2, 0.35, 0, 6, 11.0),),
        stations=(Station("S-1", 11.0, ConnectorType.TYPE2, "A"),),
        slots=slots,
        num_slots=8,
        weights=ObjectiveWeights(),
        source=DataSource.SYNTHETIC,
    )
    adjusted = apply_demand_forecast_to_problem(problem, xgb_fc, background_load_factor=0.25)
    assert all(
        adj.grid_import_limit_kw <= orig.grid_import_limit_kw
        for adj, orig in zip(adjusted.slots, problem.slots, strict=True)
    )
    res = MilpHighsSolver().solve(adjusted)
    assert res.feasible is True


def test_xgboost_trains_on_real_palo_alto_snapshot_if_present(tmp_path: Path) -> None:
    pa_path = Path(__file__).resolve().parents[3] / "data" / "raw" / "palo_alto_ev.csv"
    if not pa_path.exists():
        return
    ds = PaloAltoAdapter().load_file(pa_path)
    artifact_dir, report = train_xgboost_forecaster(
        ds,
        tmp_path,
        model_version="xgb-pa-real-test",
        max_days=60,
    )
    assert report.source == DataSource.REAL
    assert report.train_end < report.test_start
    assert (artifact_dir / "manifest.json").exists()
    # XGBoost should outperform or be competitive with naive persistence on real data
    assert report.demand_metrics.rmse <= report.baseline_persistence_demand.rmse * 1.15
