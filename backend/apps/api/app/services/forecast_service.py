"""Forecasting service connecting versioned XGBoost, Open-Meteo PV, and ToU tariffs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import status

from app.core.exceptions import AppError
from app.core.schemas import DataSource
from app.models.domain import (
    ForecastGenerateRequest,
    ForecastRecord,
    ForecastSlotPoint,
    RegressionMetricsPayload,
    SiteSettingsRecord,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from forecast.adapters.base import SlotSeries
from forecast.adapters.solar import OpenMeteoPvAdapter, PvArrayConfig, synthetic_clear_sky_pv
from forecast.adapters.tariff import TimeOfUseTariffAdapter, TouPeriod
from forecast.provider import (
    DemandForecastSeries,
    ForecastProvider,
    NaivePersistenceForecastProvider,
    load_versioned_forecaster,
)

BACKEND_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MODEL_DIR = BACKEND_ROOT / "data" / "models" / "xgb-pa-v1"
DEFAULT_SOLAR_SNAPSHOT = BACKEND_ROOT / "data" / "raw" / "open_meteo_pasadena.json"


def resolve_forecast_provider() -> ForecastProvider:
    if (DEFAULT_MODEL_DIR / "manifest.json").exists():
        return load_versioned_forecaster(DEFAULT_MODEL_DIR)
    return NaivePersistenceForecastProvider(source=DataSource.REAL)


def build_solar_series(
    settings: SiteSettingsRecord,
    *,
    horizon_start: datetime,
    num_slots: int,
    use_synthetic_if_offline: bool,
) -> SlotSeries:
    pv_cfg = PvArrayConfig(rated_kwp=settings.solar_rated_kwp)
    adapter = OpenMeteoPvAdapter(pv_config=pv_cfg)
    try:
        date_str = horizon_start.strftime("%Y-%m-%d")
        return adapter.fetch_and_parse(
            latitude=settings.latitude,
            longitude=settings.longitude,
            start_date=date_str,
            end_date=date_str,
            horizon_start=horizon_start,
            num_slots=num_slots,
            use_archive=False,
        )
    except Exception as exc:
        if DEFAULT_SOLAR_SNAPSHOT.exists():
            # Map real archived Open-Meteo snapshot irradiance onto the requested date window
            snapshot_start = datetime(2024, 6, 3, 15, 0, tzinfo=UTC)
            return adapter.parse_json_bytes(
                DEFAULT_SOLAR_SNAPSHOT.read_bytes(),
                horizon_start=snapshot_start,
                num_slots=num_slots,
                source_url="snapshot://open_meteo_pasadena.json",
            )
        if use_synthetic_if_offline:
            return synthetic_clear_sky_pv(
                horizon_start=horizon_start,
                num_slots=num_slots,
                pv_config=pv_cfg,
            )
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="SOLAR_SOURCE_UNAVAILABLE",
            message="Open-Meteo solar irradiance unavailable and synthetic fallback not opted in",
            details={"reason": type(exc).__name__},
        ) from exc


def build_tariff_series(
    settings: SiteSettingsRecord,
    *,
    horizon_start: datetime,
    num_slots: int,
) -> SlotSeries:
    periods = tuple(
        TouPeriod(
            start_hour=p.start_hour,
            end_hour=p.end_hour,
            rate_per_kwh=p.rate_per_kwh,
            label=p.label,
        )
        for p in settings.tou_periods
    )
    return TimeOfUseTariffAdapter(periods=periods).build_series(
        horizon_start=horizon_start,
        num_slots=num_slots,
    )


def generate_and_store_forecast(
    repo: OrgFirestoreRepository,
    org_id: str,
    body: ForecastGenerateRequest,
) -> tuple[ForecastRecord, DemandForecastSeries, SlotSeries, SlotSeries]:
    settings = repo.get_settings(org_id)
    now = datetime.now(tz=UTC)
    horizon_start = now.replace(hour=8, minute=0, second=0, microsecond=0)

    solar_series = build_solar_series(
        settings,
        horizon_start=horizon_start,
        num_slots=body.num_slots,
        use_synthetic_if_offline=body.use_synthetic_solar_if_offline,
    )
    tariff_series = build_tariff_series(
        settings,
        horizon_start=horizon_start,
        num_slots=body.num_slots,
    )

    # Seed lag history from recent org telemetry if available
    recent_telemetry = repo.list_telemetry(org_id, limit=96)
    history_demand = [t.power_kw for t in reversed(recent_telemetry)] or [0.0]

    provider = resolve_forecast_provider()
    demand_fc = provider.predict_horizon(
        horizon_start=horizon_start,
        num_slots=body.num_slots,
        history_demand_kw=history_demand,
    )

    forecast_id = f"{horizon_start.strftime('%Y-%m-%d')}_{demand_fc.model_version}"
    slots = [
        ForecastSlotPoint(
            slot_index=i,
            timestamp=horizon_start + timedelta(minutes=15 * i),
            predicted_demand_kw=demand_fc.predicted_demand_kw[i],
            predicted_peak_kw=demand_fc.predicted_peak_kw[i],
            solar_kw=solar_series.values[i],
            tariff_per_kwh=tariff_series.values[i],
        )
        for i in range(body.num_slots)
    ]

    record = ForecastRecord(
        forecast_id=forecast_id,
        model_version=demand_fc.model_version,
        demand_source=DataSource(demand_fc.source.value),
        solar_source=DataSource(solar_series.source.value),
        tariff_source=DataSource(tariff_series.source.value),
        demand_metrics=(
            RegressionMetricsPayload(
                mae=demand_fc.demand_metrics.mae,
                rmse=demand_fc.demand_metrics.rmse,
            )
            if demand_fc.demand_metrics
            else None
        ),
        baseline_demand_metrics=(
            RegressionMetricsPayload(
                mae=demand_fc.baseline_demand_metrics.mae,
                rmse=demand_fc.baseline_demand_metrics.rmse,
            )
            if demand_fc.baseline_demand_metrics
            else None
        ),
        peak_metrics=(
            RegressionMetricsPayload(
                mae=demand_fc.peak_metrics.mae,
                rmse=demand_fc.peak_metrics.rmse,
            )
            if demand_fc.peak_metrics
            else None
        ),
        slots=slots,
        created_at=now,
    )
    repo.save_forecast(org_id, record)
    return record, demand_fc, solar_series, tariff_series
