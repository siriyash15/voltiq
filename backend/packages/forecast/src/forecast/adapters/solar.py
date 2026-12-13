"""Open-Meteo solar irradiance to PV kW adapter + clearly labeled synthetic clear-sky generator."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from forecast.adapters.base import DatasetProvenance, SlotSeries, compute_sha256_bytes
from optimizer.contracts import DataSource

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


@dataclass(frozen=True)
class PvArrayConfig:
    rated_kwp: float = 50.0
    system_efficiency: float = 0.86
    temp_coeff_per_c: float = -0.004
    noct_c: float = 45.0


def irradiance_to_pv_kw(
    ghi_w_m2: float,
    ambient_temp_c: float = 22.0,
    config: PvArrayConfig | None = None,
) -> float:
    """Convert GHI (W/m^2) and ambient temperature (C) to PV AC output (kW)."""
    cfg = config or PvArrayConfig()
    if ghi_w_m2 <= 0.0:
        return 0.0
    t_cell = ambient_temp_c + ((cfg.noct_c - 20.0) / 800.0) * ghi_w_m2
    temp_factor = max(0.5, 1.0 + cfg.temp_coeff_per_c * (t_cell - 25.0))
    kw = cfg.rated_kwp * (ghi_w_m2 / 1000.0) * cfg.system_efficiency * temp_factor
    return round(max(0.0, min(cfg.rated_kwp, kw)), 4)


class OpenMeteoPvAdapter:
    """Convert Open-Meteo irradiance JSON payloads into 15-minute PV kW SlotSeries."""

    def __init__(self, pv_config: PvArrayConfig | None = None) -> None:
        self.pv_config = pv_config or PvArrayConfig()

    def parse_json_bytes(
        self,
        raw_bytes: bytes,
        *,
        horizon_start: datetime,
        num_slots: int = 40,
        slot_duration_minutes: int = 15,
        source_url: str = OPEN_METEO_ARCHIVE_URL,
    ) -> SlotSeries:
        sha256 = compute_sha256_bytes(raw_bytes)
        payload: dict[str, Any] = json.loads(raw_bytes.decode("utf-8"))

        block: dict[str, Any]
        if isinstance(payload.get("minutely_15"), dict):
            block = payload["minutely_15"]
            resolution = "minutely_15"
        elif isinstance(payload.get("hourly"), dict):
            block = payload["hourly"]
            resolution = "hourly"
        else:
            raise ValueError("Open-Meteo JSON must contain 'minutely_15' or 'hourly'")

        raw_times: list[str] = list(block.get("time", []))
        raw_ghi: list[float | None] = list(block.get("shortwave_radiation", []))
        raw_temp: list[float | None] = list(block.get("temperature_2m", []))

        if not raw_times or len(raw_times) != len(raw_ghi):
            raise ValueError("Mismatched 'time' and 'shortwave_radiation' arrays")

        parsed_points: list[tuple[datetime, float, float]] = []
        for idx, t_str in enumerate(raw_times):
            dt = datetime.fromisoformat(t_str.replace("Z", "+00:00"))
            dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
            ghi = float(raw_ghi[idx] or 0.0)
            raw_t = raw_temp[idx] if idx < len(raw_temp) else None
            temp = float(raw_t) if raw_t is not None else 22.0
            parsed_points.append((dt, ghi, temp))

        parsed_points.sort(key=lambda p: p[0])

        timestamps: list[datetime] = []
        values: list[float] = []
        start_utc = horizon_start if horizon_start.tzinfo else horizon_start.replace(tzinfo=UTC)
        delta = timedelta(minutes=slot_duration_minutes)

        for slot_idx in range(num_slots):
            slot_dt = start_utc + delta * slot_idx
            ghi_val, temp_val = _interpolate_point(parsed_points, slot_dt)
            timestamps.append(slot_dt)
            values.append(irradiance_to_pv_kw(ghi_val, temp_val, self.pv_config))

        provenance = DatasetProvenance(
            dataset_name=f"Open-Meteo-PV-{resolution}",
            source_url=source_url,
            fetched_at=datetime.now(tz=UTC),
            sha256=sha256,
            preprocessing_steps=(
                f"read_{resolution}_shortwave_radiation",
                "linear_interpolate_to_15min_slots",
                "apply_noct_derated_pv_model",
            ),
            source=DataSource.REAL,
        )
        return SlotSeries(
            timestamps=tuple(timestamps),
            values=tuple(values),
            unit="kW",
            source=DataSource.REAL,
            provenance=provenance,
        )

    def fetch_and_parse(
        self,
        *,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str,
        horizon_start: datetime,
        num_slots: int = 40,
        use_archive: bool = True,
    ) -> SlotSeries:
        url = OPEN_METEO_ARCHIVE_URL if use_archive else OPEN_METEO_FORECAST_URL
        params: dict[str, str | float] = {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date,
            "end_date": end_date,
            "hourly": "shortwave_radiation,temperature_2m",
            "timezone": "UTC",
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            return self.parse_json_bytes(
                resp.content,
                horizon_start=horizon_start,
                num_slots=num_slots,
                source_url=str(resp.url),
            )


def _interpolate_point(
    points: list[tuple[datetime, float, float]],
    target: datetime,
) -> tuple[float, float]:
    if target <= points[0][0]:
        return points[0][1], points[0][2]
    if target >= points[-1][0]:
        return points[-1][1], points[-1][2]
    for idx in range(len(points) - 1):
        t0, g0, temp0 = points[idx]
        t1, g1, temp1 = points[idx + 1]
        if t0 <= target <= t1:
            span = (t1 - t0).total_seconds()
            alpha = (target - t0).total_seconds() / span if span > 0 else 0.0
            return g0 + alpha * (g1 - g0), temp0 + alpha * (temp1 - temp0)
    return 0.0, 22.0


def synthetic_clear_sky_pv(
    *,
    horizon_start: datetime,
    num_slots: int = 40,
    slot_duration_minutes: int = 15,
    pv_config: PvArrayConfig | None = None,
) -> SlotSeries:
    """Generate a bell-curve clear-sky PV series explicitly marked source=SYNTHETIC."""
    cfg = pv_config or PvArrayConfig()
    start_utc = horizon_start if horizon_start.tzinfo else horizon_start.replace(tzinfo=UTC)
    delta = timedelta(minutes=slot_duration_minutes)

    timestamps: list[datetime] = []
    values: list[float] = []
    for idx in range(num_slots):
        dt = start_utc + delta * idx
        hour = dt.hour + dt.minute / 60.0
        # Simple solar window [6.0, 18.5] peaking at 12:15
        ghi = (
            850.0 * math.sin(math.pi * (hour - 6.0) / 12.5)
            if 6.0 <= hour <= 18.5
            else 0.0
        )
        timestamps.append(dt)
        values.append(irradiance_to_pv_kw(ghi, 24.0, cfg))

    provenance = DatasetProvenance(
        dataset_name="Synthetic-ClearSky-PV",
        source_url="synthetic://clear-sky-sine-model",
        fetched_at=datetime.now(tz=UTC),
        sha256=compute_sha256_bytes(repr(values).encode("utf-8")),
        preprocessing_steps=("synthetic_sine_irradiance_model", "apply_noct_derated_pv_model"),
        source=DataSource.SYNTHETIC,
    )
    return SlotSeries(
        timestamps=tuple(timestamps),
        values=tuple(values),
        unit="kW",
        source=DataSource.SYNTHETIC,
        provenance=provenance,
    )
