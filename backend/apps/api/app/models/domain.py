"""Pydantic v2 camelCase API schemas for all 12 VoltIQ backend modules."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from app.core.auth import UserRole
from app.core.schemas import CamelModel, DataSource
from optimizer.contracts import SolverId
from optimizer.domain import ConnectorType

# --- Auth & Onboarding ---


class AuthMePayload(CamelModel):
    uid: str
    email: str | None = None
    org_id: str | None = None
    org_name: str | None = None
    role: UserRole | None = None
    onboarded: bool


class OnboardOrgRequest(CamelModel):
    org_name: str = Field(min_length=2, max_length=120)
    display_name: str = Field(min_length=1, max_length=120)


class OnboardOrgPayload(CamelModel):
    org_id: str
    org_name: str
    role: UserRole
    requires_token_refresh: bool = True


# --- Employees ---


class EmployeeCreate(CamelModel):
    email: str = Field(min_length=3, max_length=200)
    display_name: str = Field(min_length=1, max_length=120)
    department: str = Field(default="Engineering", max_length=80)
    role: UserRole = UserRole.EMPLOYEE
    password: str = Field(min_length=6, max_length=128)


class EmployeeUpdate(CamelModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    department: str | None = Field(default=None, max_length=80)
    role: UserRole | None = None
    active: bool | None = None


class EmployeeRecord(CamelModel):
    employee_id: str
    uid: str
    email: str
    display_name: str
    department: str
    role: UserRole
    active: bool = True
    work_shift_start: str | None = None
    work_shift_end: str | None = None
    preferred_departure: str | None = None
    vehicle_id: str | None = None
    source: DataSource | None = None
    created_at: datetime


# --- Vehicles ---


class VehicleCreate(CamelModel):
    label: str = Field(min_length=1, max_length=100)
    owner_employee_id: str | None = None
    battery_kwh: float = Field(gt=0.0, le=300.0)
    max_charge_kw: float = Field(gt=0.0, le=350.0)
    connector_type: ConnectorType = ConnectorType.TYPE2
    default_arrival_soc: float = Field(default=0.25, ge=0.0, le=0.99)
    default_target_soc: float = Field(default=0.80, ge=0.05, le=1.0)
    arrival_slot: int = Field(default=0, ge=0, lt=96)
    deadline_slot: int = Field(default=36, gt=0, le=96)
    source: DataSource | None = None


class VehicleUpdate(CamelModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    battery_kwh: float | None = Field(default=None, gt=0.0, le=300.0)
    max_charge_kw: float | None = Field(default=None, gt=0.0, le=350.0)
    default_arrival_soc: float | None = Field(default=None, ge=0.0, le=0.99)
    default_target_soc: float | None = Field(default=None, ge=0.05, le=1.0)
    arrival_slot: int | None = Field(default=None, ge=0, lt=96)
    deadline_slot: int | None = Field(default=None, gt=0, le=96)


class VehicleRecord(CamelModel):
    vehicle_id: str
    label: str
    owner_employee_id: str | None = None
    battery_kwh: float
    max_charge_kw: float
    connector_type: ConnectorType
    default_arrival_soc: float
    default_target_soc: float
    arrival_slot: int
    deadline_slot: int
    source: DataSource | None = None
    created_at: datetime


# --- Stations & Device Keys ---


class StationStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    CHARGING = "CHARGING"
    OFFLINE = "OFFLINE"
    FAULT = "FAULT"


class StationCreate(CamelModel):
    station_id: str = Field(min_length=2, max_length=64)
    charger_id: str | None = Field(default=None, min_length=2, max_length=64)
    label: str = Field(min_length=1, max_length=100)
    lot: str = Field(default="Lot-A", min_length=1, max_length=64)
    max_kw: float = Field(gt=0.0, le=350.0)
    connector_type: ConnectorType = ConnectorType.TYPE2
    voltage_v: float | None = Field(default=None, ge=0.0, le=1000.0)
    max_current_a: float | None = Field(default=None, ge=0.0, le=500.0)
    status: StationStatus = StationStatus.AVAILABLE
    source: DataSource | None = None


class StationUpdate(CamelModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    lot: str | None = Field(default=None, min_length=1, max_length=64)
    max_kw: float | None = Field(default=None, gt=0.0, le=350.0)
    status: StationStatus | None = None


class StationRecord(CamelModel):
    station_id: str
    charger_id: str | None = None
    label: str
    lot: str
    max_kw: float
    connector_type: ConnectorType
    voltage_v: float | None = None
    max_current_a: float | None = None
    status: StationStatus = StationStatus.AVAILABLE
    vehicle_connected: bool = False
    latest_power_kw: float = 0.0
    latest_energy_kwh: float = 0.0
    last_telemetry_at: datetime | None = None
    has_device_key: bool = False
    source: DataSource | None = None
    created_at: datetime


class DeviceProvisionPayload(CamelModel):
    station_id: str
    device_id: str
    device_key: str
    note: str = "Store this key securely; only its SHA-256 hash is persisted."


# --- Sessions (Explicit State Machine) ---


class SessionStatus(StrEnum):
    REQUESTED = "REQUESTED"
    AUTHORIZED = "AUTHORIZED"
    CHARGING = "CHARGING"
    COMPLETED = "COMPLETED"
    INTERRUPTED = "INTERRUPTED"
    FAULTED = "FAULTED"


ALLOWED_SESSION_TRANSITIONS: dict[SessionStatus, set[SessionStatus]] = {
    SessionStatus.REQUESTED: {
        SessionStatus.AUTHORIZED,
        SessionStatus.INTERRUPTED,
        SessionStatus.FAULTED,
    },
    SessionStatus.AUTHORIZED: {
        SessionStatus.CHARGING,
        SessionStatus.INTERRUPTED,
        SessionStatus.FAULTED,
    },
    SessionStatus.CHARGING: {
        SessionStatus.COMPLETED,
        SessionStatus.INTERRUPTED,
        SessionStatus.FAULTED,
    },
    SessionStatus.COMPLETED: set(),
    SessionStatus.INTERRUPTED: set(),
    SessionStatus.FAULTED: set(),
}


class SessionCreate(CamelModel):
    vehicle_id: str
    station_id: str
    target_energy_kwh: float = Field(gt=0.0, le=300.0)
    source: DataSource = DataSource.REAL


class SessionTransitionRequest(CamelModel):
    target_status: SessionStatus
    delivered_kwh: float | None = Field(default=None, ge=0.0)
    reason: str | None = Field(default=None, max_length=200)


class SessionRecord(CamelModel):
    session_id: str
    vehicle_id: str
    station_id: str
    status: SessionStatus
    target_energy_kwh: float
    delivered_kwh: float = 0.0
    source: DataSource
    created_at: datetime
    updated_at: datetime
    history: list[str] = Field(default_factory=list)


# --- Telemetry ---


class TelemetryIngestRequest(CamelModel):
    station_id: str = Field(min_length=2, max_length=64)
    sequence_id: int = Field(ge=1)
    voltage_v: float = Field(ge=0.0, le=1000.0)
    current_a: float = Field(ge=0.0, le=500.0)
    power_kw: float = Field(ge=0.0, le=350.0)
    energy_kwh: float = Field(ge=0.0)
    status: StationStatus
    vehicle_connected: bool
    timestamp: datetime
    source: DataSource = DataSource.SIMULATED


class TelemetryRecord(CamelModel):
    doc_id: str
    station_id: str
    sequence_id: int
    voltage_v: float
    current_a: float
    power_kw: float
    energy_kwh: float
    status: StationStatus
    vehicle_connected: bool
    timestamp: datetime
    ingested_at: datetime
    source: DataSource


class TelemetryIngestAck(CamelModel):
    doc_id: str
    station_id: str
    sequence_id: int
    accepted: bool = True


# --- Optimization Runs ---


class OptimizationRunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class SolverExecutionStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    TIMED_OUT = "TIMED_OUT"


class ObjectiveWeightsSchema(CamelModel):
    waiting_time: float = Field(default=0.20, ge=0.0)
    energy_cost: float = Field(default=0.25, ge=0.0)
    peak_grid_kw: float = Field(default=0.20, ge=0.0)
    renewable_utilization: float = Field(default=0.15, ge=0.0)
    fairness: float = Field(default=0.20, ge=0.0)


class OptimizationRunRequest(CamelModel):
    solvers: list[SolverId] = Field(
        default_factory=lambda: [
            SolverId.GREEDY_EDF,
            SolverId.PRIORITY,
            SolverId.GENETIC_ALGORITHM,
            SolverId.PSO,
            SolverId.MILP_HIGHS,
            SolverId.QUBO_SA,
            SolverId.QUBO_QAOA,
        ]
    )
    seed: int = Field(default=42, ge=0)
    allow_repair: bool = True
    use_forecast_headroom: bool = True
    num_slots: int = Field(default=40, ge=4, le=96)
    solver_timeout_seconds: float = Field(default=25.0, ge=1.0, le=300.0)
    max_qaoa_qubits: int = Field(default=400, ge=1, le=50000)
    weights: ObjectiveWeightsSchema | None = None
    vehicle_ids: list[str] | None = None
    station_ids: list[str] | None = None


class OptimizationMetricsSummary(CamelModel):
    avg_waiting_slots: float
    total_waiting_minutes: float
    total_energy_cost: float
    peak_grid_kw: float
    renewable_utilization: float
    jains_fairness_index: float
    total_energy_delivered_kwh: float
    total_energy_requested_kwh: float
    weighted_score: float


class QuantumTelemetrySummary(CamelModel):
    is_simulated: bool = True
    qubits_used: int
    max_subproblem_qubits: int
    circuit_depth: int
    shots: int
    num_subproblems: int


class AllocationItem(CamelModel):
    vehicle_id: str
    station_id: str
    slot_index: int
    power_kw: float


class SolverProgressItem(CamelModel):
    solver_id: SolverId
    status: SolverExecutionStatus = SolverExecutionStatus.QUEUED
    started_at: datetime | None = None
    completed_at: datetime | None = None
    elapsed_ms: float | None = None
    error_message: str | None = None
    skip_reason: str | None = None
    estimated_qubits: int | None = None


class SolverResultSummary(CamelModel):
    solver_id: SolverId
    status: SolverExecutionStatus = SolverExecutionStatus.DONE
    feasible: bool = False
    repaired: bool = False
    raw_feasible: bool | None = None
    metrics: OptimizationMetricsSummary | None = None
    raw_metrics: OptimizationMetricsSummary | None = None
    wall_time_ms: float = 0.0
    mip_gap: float | None = None
    quantum_telemetry: QuantumTelemetrySummary | None = None
    unmet_energy_kwh_by_vehicle: dict[str, float] = Field(default_factory=dict)
    violation_count: int = 0
    violation_reasons: list[str] = Field(default_factory=list)
    error_message: str | None = None
    skip_reason: str | None = None
    estimated_qubits: int | None = None
    notes: str | None = None
    allocations: list[AllocationItem] = Field(default_factory=list)


class OptimizationRunRecord(CamelModel):
    run_id: str
    status: OptimizationRunStatus
    problem_id: str
    data_source: DataSource
    vehicle_count: int
    station_count: int
    num_slots: int
    requested_solvers: list[SolverId]
    solver_progress: list[SolverProgressItem] = Field(default_factory=list)
    results: list[SolverResultSummary] = Field(default_factory=list)
    best_solver_id: SolverId | None = None
    error_message: str | None = None
    error_traceback: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


# --- Forecasts ---


class RegressionMetricsPayload(CamelModel):
    mae: float
    rmse: float


class ForecastGenerateRequest(CamelModel):
    num_slots: int = Field(default=40, ge=4, le=96)
    use_synthetic_solar_if_offline: bool = False


class ForecastSlotPoint(CamelModel):
    slot_index: int
    timestamp: datetime
    predicted_demand_kw: float
    predicted_peak_kw: float
    solar_kw: float
    tariff_per_kwh: float


class ForecastRecord(CamelModel):
    forecast_id: str
    model_version: str
    demand_source: DataSource
    solar_source: DataSource
    tariff_source: DataSource
    demand_metrics: RegressionMetricsPayload | None = None
    baseline_demand_metrics: RegressionMetricsPayload | None = None
    peak_metrics: RegressionMetricsPayload | None = None
    slots: list[ForecastSlotPoint]
    created_at: datetime


# --- Analytics / Dashboard ---


class SolverTrendPoint(CamelModel):
    run_id: str
    created_at: datetime
    solver_id: SolverId
    weighted_score: float
    total_energy_cost: float
    peak_grid_kw: float
    renewable_utilization: float
    jains_fairness_index: float
    feasible: bool


class DashboardAnalyticsPayload(CamelModel):
    has_data: bool
    station_count: int
    active_charging_stations: int
    vehicle_count: int
    total_sessions: int
    active_sessions: int
    total_energy_delivered_kwh: float
    latest_live_power_kw: float
    completed_optimization_runs: int
    latest_best_solver_id: SolverId | None = None
    latest_best_score: float | None = None
    latest_energy_cost: float | None = None
    latest_peak_grid_kw: float | None = None
    latest_renewable_utilization: float | None = None
    latest_fairness_index: float | None = None
    unread_notifications: int
    solver_comparison: list[SolverTrendPoint] = Field(default_factory=list)
    data_source: DataSource | None = None


# --- Explanations ---


class ExplanationFactItem(CamelModel):
    category: str
    label: str
    value: str


class ExplanationRecord(CamelModel):
    run_id: str
    provider: str
    grounded: bool
    summary: str
    facts: list[ExplanationFactItem]
    created_at: datetime


# --- Notifications ---


class NotificationSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class NotificationRecord(CamelModel):
    notification_id: str
    severity: NotificationSeverity
    title: str
    message: str
    read: bool = False
    created_at: datetime


# --- Settings ---


class TouPeriodSchema(CamelModel):
    start_hour: int = Field(ge=0, le=23)
    end_hour: int = Field(gt=0, le=24)
    rate_per_kwh: float = Field(ge=0.0)
    label: str = Field(min_length=1, max_length=40)


class SiteSettingsUpdate(CamelModel):
    site_name: str = Field(min_length=2, max_length=100)
    grid_import_limit_kw: float = Field(gt=0.0, le=5000.0)
    solar_rated_kwp: float = Field(ge=0.0, le=2000.0)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    tou_periods: list[TouPeriodSchema] = Field(min_length=1)
    default_weights: ObjectiveWeightsSchema


class SiteSettingsRecord(SiteSettingsUpdate):
    updated_at: datetime


# --- Dataset Import (Real Snapshots & User Uploads) ---


class DatasetCatalogItem(CamelModel):
    dataset_key: str
    name: str
    description: str
    available: bool
    source: DataSource
    format: str


class DatasetImportRequest(CamelModel):
    dataset_key: str = Field(min_length=2, max_length=64)
    max_vehicles: int | None = Field(default=None, ge=1, le=200)
    target_date: str | None = Field(default=None, description="Optional YYYY-MM-DD filter")
    replace_existing_vehicles: bool = False


class DatasetUploadRequest(CamelModel):
    filename: str = Field(min_length=1, max_length=200)
    format: str = Field(pattern="^(acn_json|palo_alto_csv|fleet_multi_csv)$")
    content: str = Field(default="")
    vehicles_content: str | None = None
    chargers_content: str | None = None
    workers_content: str | None = None
    max_vehicles: int | None = Field(default=None, ge=1, le=200)
    target_date: str | None = None
    replace_existing_vehicles: bool = False


class DatasetImportResult(CamelModel):
    dataset_name: str
    source: DataSource
    sha256: str
    target_date: str
    sessions_parsed: int
    stations_created: int
    vehicles_created: int
    employees_created: int = 0
    preprocessing_steps: list[str]

