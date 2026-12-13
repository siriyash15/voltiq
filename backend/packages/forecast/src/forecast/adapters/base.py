"""Dataset, solar, and tariff adapter interfaces and provenance models."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from optimizer.contracts import DataSource
from optimizer.domain import (
    ConnectorType,
    ObjectiveWeights,
    SchedulingProblem,
    SlotContext,
    Station,
    Vehicle,
)


@dataclass(frozen=True)
class DatasetProvenance:
    dataset_name: str
    source_url: str
    fetched_at: datetime
    sha256: str
    preprocessing_steps: tuple[str, ...]
    source: DataSource


@dataclass(frozen=True)
class StandardizedSession:
    session_id: str
    station_id: str
    arrival_time: datetime
    departure_time: datetime
    done_charging_time: datetime | None
    energy_delivered_kwh: float
    max_power_kw: float
    connector_type: ConnectorType
    source: DataSource


@dataclass(frozen=True)
class StandardizedDataset:
    provenance: DatasetProvenance
    sessions: tuple[StandardizedSession, ...]


@dataclass(frozen=True)
class SlotSeries:
    timestamps: tuple[datetime, ...]
    values: tuple[float, ...]
    unit: str
    source: DataSource
    provenance: DatasetProvenance


class DatasetAdapter(Protocol):
    def load_file(self, path: Path) -> StandardizedDataset: ...


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    return compute_sha256_bytes(path.read_bytes())


@dataclass(frozen=True)
class ProblemBuildConfig:
    problem_id: str
    target_date: datetime
    slot_duration_minutes: int = 15
    horizon_start_hour: int = 8
    num_slots: int = 40
    grid_import_limit_kw: float = 100.0
    default_battery_kwh: float = 60.0
    default_arrival_soc: float = 0.25
    max_vehicles: int = 25
    weights: ObjectiveWeights = field(default_factory=ObjectiveWeights)


def sessions_to_scheduling_problem(
    dataset: StandardizedDataset,
    solar_series: SlotSeries,
    tariff_series: SlotSeries,
    config: ProblemBuildConfig,
) -> SchedulingProblem:
    """Convert standardized EV sessions + solar/tariff slot series into a SchedulingProblem."""
    if len(solar_series.values) != config.num_slots:
        raise ValueError(
            f"solar_series length ({len(solar_series.values)}) != num_slots ({config.num_slots})"
        )
    if len(tariff_series.values) != config.num_slots:
        raise ValueError(
            f"tariff_series length ({len(tariff_series.values)}) != num_slots ({config.num_slots})"
        )

    horizon_start = config.target_date.replace(
        hour=config.horizon_start_hour,
        minute=0,
        second=0,
        microsecond=0,
    )
    slot_delta = timedelta(minutes=config.slot_duration_minutes)
    horizon_end = horizon_start + slot_delta * config.num_slots

    # Filter sessions overlapping the working-day horizon
    overlapping = [
        s
        for s in dataset.sessions
        if s.departure_time > horizon_start
        and s.arrival_time < horizon_end
        and s.energy_delivered_kwh > 0.05
    ][: config.max_vehicles]

    if not overlapping:
        raise ValueError("No valid sessions overlap the target working-day horizon")

    station_power_by_id: dict[str, tuple[float, ConnectorType]] = {}
    vehicles: list[Vehicle] = []

    for idx, sess in enumerate(overlapping):
        station_power_by_id[sess.station_id] = (
            max(7.4, sess.max_power_kw),
            sess.connector_type,
        )
        arr_offset = (sess.arrival_time - horizon_start).total_seconds() / 60.0
        dep_offset = (sess.departure_time - horizon_start).total_seconds() / 60.0
        arr_slot = max(
            0, min(config.num_slots - 1, int(arr_offset // config.slot_duration_minutes))
        )
        raw_dep = int(
            (dep_offset + config.slot_duration_minutes - 1e-6) // config.slot_duration_minutes
        )
        dep_slot = max(arr_slot + 1, min(config.num_slots, raw_dep))

        # Keep battery_kwh & target_soc aligned with requested energy without exceeding 1.0 SoC
        battery_kwh = max(config.default_battery_kwh, sess.energy_delivered_kwh / 0.70)
        arrival_soc = min(config.default_arrival_soc, 0.25)
        max_deliverable = (1.0 - arrival_soc) * battery_kwh
        energy_needed = min(sess.energy_delivered_kwh, max_deliverable)
        target_soc = min(1.0, arrival_soc + energy_needed / battery_kwh)

        vehicles.append(
            Vehicle(
                vehicle_id=sess.session_id or f"EV-{idx + 1}",
                battery_kwh=round(battery_kwh, 3),
                arrival_soc=round(arrival_soc, 4),
                target_soc=round(target_soc, 4),
                arrival_slot=arr_slot,
                deadline_slot=dep_slot,
                max_charge_kw=max(7.4, sess.max_power_kw),
            )
        )

    stations = tuple(
        Station(
            station_id=sid,
            max_kw=round(max_kw, 2),
            connector_type=conn,
            lot="Corporate-A",
        )
        for sid, (max_kw, conn) in sorted(station_power_by_id.items())
    )

    slot_source = (
        DataSource.REAL
        if (
            dataset.provenance.source == DataSource.REAL
            and solar_series.source == DataSource.REAL
            and tariff_series.source == DataSource.REAL
        )
        else (
            DataSource.SYNTHETIC
            if DataSource.SYNTHETIC
            in (dataset.provenance.source, solar_series.source, tariff_series.source)
            else DataSource.SIMULATED
        )
    )

    slots = tuple(
        SlotContext(
            slot_index=t,
            tariff_per_kwh=round(tariff_series.values[t], 5),
            solar_kw=round(solar_series.values[t], 4),
            grid_import_limit_kw=config.grid_import_limit_kw,
            source=slot_source,
        )
        for t in range(config.num_slots)
    )

    return SchedulingProblem(
        problem_id=config.problem_id,
        vehicles=tuple(vehicles),
        stations=stations,
        slots=slots,
        slot_duration_minutes=config.slot_duration_minutes,
        horizon_start_time=f"{config.horizon_start_hour:02d}:00",
        num_slots=config.num_slots,
        weights=config.weights,
        source=slot_source,
    )
