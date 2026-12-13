"""Optimization job builder and background runner."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.schemas import DataSource
from app.models.domain import (
    AllocationItem,
    NotificationSeverity,
    OptimizationMetricsSummary,
    OptimizationRunRecord,
    OptimizationRunRequest,
    OptimizationRunStatus,
    QuantumTelemetrySummary,
    SolverResultSummary,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.services.forecast_service import (
    build_solar_series,
    build_tariff_series,
    resolve_forecast_provider,
)
from forecast.provider import apply_demand_forecast_to_problem
from optimizer.contracts import DataSource as OptDataSource
from optimizer.domain import (
    ObjectiveWeights,
    ScheduleMetrics,
    SchedulingProblem,
    SlotContext,
    SolverConfig,
    SolverResult,
    Station,
    Vehicle,
)
from optimizer.solvers import get_solver


def _metrics_to_summary(m: ScheduleMetrics) -> OptimizationMetricsSummary:
    return OptimizationMetricsSummary(
        avg_waiting_slots=m.avg_waiting_slots,
        total_waiting_minutes=m.total_waiting_minutes,
        total_energy_cost=m.total_energy_cost,
        peak_grid_kw=m.peak_grid_kw,
        renewable_utilization=m.renewable_utilization,
        jains_fairness_index=m.jains_fairness_index,
        total_energy_delivered_kwh=m.total_energy_delivered_kwh,
        total_energy_requested_kwh=m.total_energy_requested_kwh,
        weighted_score=m.weighted_score,
    )


def _solver_result_to_summary(res: SolverResult) -> SolverResultSummary:
    return SolverResultSummary(
        solver_id=res.solver_id,
        feasible=res.feasible,
        repaired=res.repaired,
        raw_feasible=res.raw_feasible,
        metrics=_metrics_to_summary(res.metrics),
        raw_metrics=_metrics_to_summary(res.raw_metrics) if res.raw_metrics else None,
        wall_time_ms=res.wall_time_ms,
        mip_gap=res.mip_gap,
        quantum_telemetry=(
            QuantumTelemetrySummary(
                is_simulated=res.quantum_telemetry.is_simulated,
                qubits_used=res.quantum_telemetry.qubits_used,
                max_subproblem_qubits=res.quantum_telemetry.max_subproblem_qubits,
                circuit_depth=res.quantum_telemetry.circuit_depth,
                shots=res.quantum_telemetry.shots,
                num_subproblems=res.quantum_telemetry.num_subproblems,
            )
            if res.quantum_telemetry
            else None
        ),
        unmet_energy_kwh_by_vehicle=dict(res.validation.unmet_energy_kwh_by_vehicle),
        violation_count=len(res.validation.violations),
        notes=res.notes,
        allocations=[
            AllocationItem(
                vehicle_id=a.vehicle_id,
                station_id=a.station_id,
                slot_index=a.slot_index,
                power_kw=a.power_kw,
            )
            for a in res.schedule.allocations
        ],
    )


def execute_optimization_run(
    repo: OrgFirestoreRepository,
    org_id: str,
    run_id: str,
    body: OptimizationRunRequest,
) -> None:
    initial = repo.get_optimization_run(org_id, run_id)
    running = initial.model_copy(update={"status": OptimizationRunStatus.RUNNING})
    repo.save_optimization_run(org_id, running)

    try:
        settings = repo.get_settings(org_id)
        all_vehicles = repo.list_vehicles(org_id)
        all_stations = repo.list_stations(org_id)

        if body.vehicle_ids:
            wanted_v = set(body.vehicle_ids)
            all_vehicles = [v for v in all_vehicles if v.vehicle_id in wanted_v]
        if body.station_ids:
            wanted_s = set(body.station_ids)
            all_stations = [s for s in all_stations if s.station_id in wanted_s]

        if not all_vehicles or not all_stations:
            raise ValueError("At least one vehicle and one station are required to optimize")

        horizon_start = datetime.now(tz=UTC).replace(hour=8, minute=0, second=0, microsecond=0)
        solar = build_solar_series(
            settings,
            horizon_start=horizon_start,
            num_slots=body.num_slots,
            use_synthetic_if_offline=True,
        )
        tariff = build_tariff_series(
            settings,
            horizon_start=horizon_start,
            num_slots=body.num_slots,
        )

        w_src = body.weights or settings.default_weights
        weights = ObjectiveWeights(
            waiting_time=w_src.waiting_time,
            energy_cost=w_src.energy_cost,
            peak_grid_kw=w_src.peak_grid_kw,
            renewable_utilization=w_src.renewable_utilization,
            fairness=w_src.fairness,
        )

        vehicles = tuple(
            Vehicle(
                vehicle_id=v.vehicle_id,
                battery_kwh=v.battery_kwh,
                arrival_soc=v.default_arrival_soc,
                target_soc=v.default_target_soc,
                arrival_slot=min(v.arrival_slot, body.num_slots - 1),
                deadline_slot=min(max(v.arrival_slot + 1, v.deadline_slot), body.num_slots),
                max_charge_kw=v.max_charge_kw,
            )
            for v in all_vehicles
        )
        stations = tuple(
            Station(
                station_id=s.station_id,
                max_kw=s.max_kw,
                connector_type=s.connector_type,
                lot=s.lot,
            )
            for s in all_stations
        )

        slot_source = (
            OptDataSource.REAL
            if solar.source == OptDataSource.REAL and tariff.source == OptDataSource.REAL
            else OptDataSource.SYNTHETIC
        )
        slots = tuple(
            SlotContext(
                slot_index=t,
                tariff_per_kwh=tariff.values[t],
                solar_kw=solar.values[t],
                grid_import_limit_kw=settings.grid_import_limit_kw,
                source=slot_source,
            )
            for t in range(body.num_slots)
        )

        problem = SchedulingProblem(
            problem_id=run_id,
            vehicles=vehicles,
            stations=stations,
            slots=slots,
            num_slots=body.num_slots,
            weights=weights,
            source=slot_source,
        )

        if body.use_forecast_headroom:
            provider = resolve_forecast_provider()
            fc = provider.predict_horizon(horizon_start=horizon_start, num_slots=body.num_slots)
            problem = apply_demand_forecast_to_problem(problem, fc)

        cfg = SolverConfig(seed=body.seed, allow_repair=body.allow_repair)
        summaries: list[SolverResultSummary] = []
        for solver_id in body.solvers:
            res = get_solver(solver_id).solve(problem, cfg)
            summaries.append(_solver_result_to_summary(res))

        feasible_summaries = [s for s in summaries if s.feasible]
        best_solver_id = (
            min(feasible_summaries, key=lambda s: s.metrics.weighted_score).solver_id
            if feasible_summaries
            else None
        )

        if best_solver_id is None:
            repo.create_notification(
                org_id,
                severity=NotificationSeverity.WARNING,
                title=f"Optimization run {run_id} found no feasible schedule",
                message=(
                    "All requested solvers reported hard-constraint violations or unmet demand."
                ),
            )

        completed = OptimizationRunRecord(
            run_id=run_id,
            status=OptimizationRunStatus.COMPLETED,
            problem_id=run_id,
            data_source=DataSource(slot_source.value),
            vehicle_count=len(vehicles),
            station_count=len(stations),
            num_slots=body.num_slots,
            requested_solvers=body.solvers,
            results=summaries,
            best_solver_id=best_solver_id,
            created_at=initial.created_at,
            completed_at=datetime.now(tz=UTC),
        )
        repo.save_optimization_run(org_id, completed)
    except Exception as exc:
        failed = running.model_copy(
            update={
                "status": OptimizationRunStatus.FAILED,
                "error_message": str(exc),
                "completed_at": datetime.now(tz=UTC),
            }
        )
        repo.save_optimization_run(org_id, failed)
