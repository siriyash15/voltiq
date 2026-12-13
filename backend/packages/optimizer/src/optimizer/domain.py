"""Pure Python domain model (physical units) for VoltIQ EV charging scheduling."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from optimizer.contracts import (
    DEFAULT_HORIZON_SLOTS,
    DEFAULT_HORIZON_START_TIME,
    DEFAULT_POWER_LEVELS_KW,
    DEFAULT_SLOT_DURATION_MINUTES,
    DataSource,
    SolverId,
)


class ConnectorType(StrEnum):
    TYPE2 = "Type2"
    CCS = "CCS"
    CCS2 = "CCS2"
    J1772 = "J1772"
    NACS = "NACS"


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: str
    battery_kwh: float
    arrival_soc: float
    target_soc: float
    arrival_slot: int
    deadline_slot: int
    max_charge_kw: float

    def __post_init__(self) -> None:
        if not self.vehicle_id:
            raise ValueError("vehicle_id must be non-empty")
        if self.battery_kwh <= 0:
            raise ValueError("battery_kwh must be > 0")
        if not (0.0 <= self.arrival_soc <= 1.0):
            raise ValueError("arrival_soc must be in [0.0, 1.0]")
        if not (self.arrival_soc <= self.target_soc <= 1.0):
            raise ValueError("target_soc must be in [arrival_soc, 1.0]")
        if self.arrival_slot < 0:
            raise ValueError("arrival_slot must be >= 0")
        if self.deadline_slot <= self.arrival_slot:
            raise ValueError("deadline_slot must be > arrival_slot")
        if self.max_charge_kw <= 0:
            raise ValueError("max_charge_kw must be > 0")

    @property
    def energy_required_kwh(self) -> float:
        return (self.target_soc - self.arrival_soc) * self.battery_kwh

    @property
    def max_acceptable_kwh(self) -> float:
        return (1.0 - self.arrival_soc) * self.battery_kwh

    @property
    def window_slots(self) -> int:
        return self.deadline_slot - self.arrival_slot


@dataclass(frozen=True)
class Station:
    station_id: str
    max_kw: float
    connector_type: ConnectorType = ConnectorType.TYPE2
    lot: str = "Main"

    def __post_init__(self) -> None:
        if not self.station_id:
            raise ValueError("station_id must be non-empty")
        if self.max_kw <= 0:
            raise ValueError("max_kw must be > 0")


@dataclass(frozen=True)
class SlotContext:
    slot_index: int
    tariff_per_kwh: float
    solar_kw: float
    grid_import_limit_kw: float
    source: DataSource = DataSource.REAL

    def __post_init__(self) -> None:
        if self.slot_index < 0:
            raise ValueError("slot_index must be >= 0")
        if self.tariff_per_kwh < 0:
            raise ValueError("tariff_per_kwh must be >= 0")
        if self.solar_kw < 0:
            raise ValueError("solar_kw must be >= 0")
        if self.grid_import_limit_kw <= 0:
            raise ValueError("grid_import_limit_kw must be > 0")


@dataclass(frozen=True)
class ObjectiveWeights:
    waiting_time: float = 0.20
    energy_cost: float = 0.25
    peak_grid_kw: float = 0.20
    renewable_utilization: float = 0.15
    fairness: float = 0.20

    def __post_init__(self) -> None:
        values = (
            self.waiting_time,
            self.energy_cost,
            self.peak_grid_kw,
            self.renewable_utilization,
            self.fairness,
        )
        if any(v < 0 for v in values):
            raise ValueError("All objective weights must be >= 0")
        if sum(values) <= 0:
            raise ValueError("At least one objective weight must be > 0")


@dataclass(frozen=True)
class SchedulingProblem:
    problem_id: str
    vehicles: tuple[Vehicle, ...]
    stations: tuple[Station, ...]
    slots: tuple[SlotContext, ...]
    slot_duration_minutes: int = DEFAULT_SLOT_DURATION_MINUTES
    horizon_start_time: str = DEFAULT_HORIZON_START_TIME
    num_slots: int = DEFAULT_HORIZON_SLOTS
    power_levels_kw: tuple[float, ...] = DEFAULT_POWER_LEVELS_KW
    weights: ObjectiveWeights = field(default_factory=ObjectiveWeights)
    source: DataSource = DataSource.REAL

    def __post_init__(self) -> None:
        if self.slot_duration_minutes <= 0:
            raise ValueError("slot_duration_minutes must be > 0")
        if self.num_slots <= 0:
            raise ValueError("num_slots must be > 0")
        if len(self.slots) != self.num_slots:
            raise ValueError(
                f"slots length ({len(self.slots)}) must equal num_slots ({self.num_slots})"
            )
        for idx, slot in enumerate(self.slots):
            if slot.slot_index != idx:
                raise ValueError(f"Slot at index {idx} has mismatched slot_index={slot.slot_index}")
        vehicle_ids = [v.vehicle_id for v in self.vehicles]
        if len(vehicle_ids) != len(set(vehicle_ids)):
            raise ValueError("Duplicate vehicle_id in problem")
        for v in self.vehicles:
            if v.deadline_slot > self.num_slots:
                raise ValueError(
                    f"Vehicle {v.vehicle_id} deadline_slot ({v.deadline_slot}) "
                    f"> num_slots ({self.num_slots})"
                )
        station_ids = [s.station_id for s in self.stations]
        if len(station_ids) != len(set(station_ids)):
            raise ValueError("Duplicate station_id in problem")
        if 0.0 not in self.power_levels_kw:
            raise ValueError("power_levels_kw must include 0.0")
        if any(p < 0 for p in self.power_levels_kw):
            raise ValueError("power_levels_kw values must be >= 0")

    @property
    def slot_hours(self) -> float:
        return self.slot_duration_minutes / 60.0

    def feasible_power_levels(self, vehicle: Vehicle, station: Station) -> tuple[float, ...]:
        cap = min(vehicle.max_charge_kw, station.max_kw)
        return tuple(sorted(p for p in self.power_levels_kw if p <= cap + 1e-9))


@dataclass(frozen=True)
class Allocation:
    vehicle_id: str
    station_id: str
    slot_index: int
    power_kw: float


@dataclass(frozen=True)
class Schedule:
    allocations: tuple[Allocation, ...] = ()

    def power_by_slot(self) -> dict[int, float]:
        totals: dict[int, float] = {}
        for alloc in self.allocations:
            if alloc.power_kw > 0:
                totals[alloc.slot_index] = totals.get(alloc.slot_index, 0.0) + alloc.power_kw
        return totals


@dataclass(frozen=True)
class ConstraintViolation:
    code: str
    message: str
    slot_index: int | None = None
    vehicle_id: str | None = None
    station_id: str | None = None


@dataclass(frozen=True)
class ValidationResult:
    feasible: bool
    violations: tuple[ConstraintViolation, ...]
    unmet_energy_kwh_by_vehicle: dict[str, float]


@dataclass(frozen=True)
class ScheduleMetrics:
    avg_waiting_slots: float
    total_waiting_minutes: float
    total_energy_cost: float
    peak_grid_kw: float
    renewable_utilization: float
    jains_fairness_index: float
    total_energy_delivered_kwh: float
    total_energy_requested_kwh: float
    weighted_score: float


@dataclass(frozen=True)
class QuantumTelemetry:
    qubits_used: int
    max_subproblem_qubits: int
    circuit_depth: int
    shots: int
    num_subproblems: int
    is_simulated: Literal[True] = True


@dataclass(frozen=True)
class SolverConfig:
    seed: int = 42
    time_limit_seconds: float = 10.0
    allow_repair: bool = True
    qaoa_layers: int = 1
    qaoa_shots: int = 256
    sa_num_reads: int = 64
    ga_population_size: int = 40
    ga_generations: int = 60
    pso_particles: int = 30
    pso_iterations: int = 60


@dataclass(frozen=True)
class SolverResult:
    solver_id: SolverId
    schedule: Schedule
    validation: ValidationResult
    metrics: ScheduleMetrics
    feasible: bool
    wall_time_ms: float
    repaired: bool = False
    raw_metrics: ScheduleMetrics | None = None
    raw_feasible: bool | None = None
    mip_gap: float | None = None
    quantum_telemetry: QuantumTelemetry | None = None
    notes: str | None = None
