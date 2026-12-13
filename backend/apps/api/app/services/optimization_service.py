"""Optimization job builder and per-solver isolated background runner."""

from __future__ import annotations

import concurrent.futures
import time
import traceback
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
    SolverExecutionStatus,
    SolverProgressItem,
    SolverResultSummary,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.services.forecast_service import (
    build_solar_series,
    build_tariff_series,
    resolve_forecast_provider,
)
from forecast.provider import apply_demand_forecast_to_problem
from optimizer.contracts import (
    MAX_QAOA_SUBPROBLEM_QUBITS,
    MAX_SA_TOTAL_QUBITS,
    SolverId,
)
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
from optimizer.solvers import estimate_qubo_qubits, get_solver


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


def _solver_result_to_summary(
    res: SolverResult,
    *,
    estimated_qubits: int | None = None,
) -> SolverResultSummary:
    return SolverResultSummary(
        solver_id=res.solver_id,
        status=SolverExecutionStatus.DONE,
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
        violation_reasons=[v.message for v in res.validation.violations[:10]],
        estimated_qubits=estimated_qubits,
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


def _best_feasible_solver(results: list[SolverResultSummary]) -> SolverId | None:
    feasible = [
        r
        for r in results
        if r.status == SolverExecutionStatus.DONE and r.feasible and r.metrics is not None
    ]
    if not feasible:
        return None
    return min(
        feasible,
        key=lambda s: s.metrics.weighted_score if s.metrics else float("inf"),
    ).solver_id


def _run_single_solver(
    solver_id: SolverId,
    problem: SchedulingProblem,
    cfg: SolverConfig,
) -> SolverResult:
    return get_solver(solver_id).solve(problem, cfg)


def _check_quantum_size_guard(
    solver_id: SolverId,
    problem: SchedulingProblem,
    body: OptimizationRunRequest,
) -> tuple[int | None, str | None]:
    if solver_id == SolverId.QUBO_QAOA:
        est = estimate_qubo_qubits(problem)
        if est > body.max_qaoa_qubits:
            return est, (
                f"needs {est:,} qubits, limit {body.max_qaoa_qubits:,} "
                f"(simulated QAOA decomposed cap <= {MAX_QAOA_SUBPROBLEM_QUBITS}q/subproblem)"
            )
        return est, None
    if solver_id == SolverId.QUBO_SA:
        est = estimate_qubo_qubits(problem)
        if est > MAX_SA_TOTAL_QUBITS:
            return est, (
                f"needs {est:,} qubits, limit {MAX_SA_TOTAL_QUBITS:,} for simulated annealing"
            )
        return est, None
    return None, None


def execute_optimization_run(
    repo: OrgFirestoreRepository,
    org_id: str,
    run_id: str,
    body: OptimizationRunRequest,
) -> None:
    initial = repo.get_optimization_run(org_id, run_id)
    progress_by_id: dict[SolverId, SolverProgressItem] = {
        sid: SolverProgressItem(solver_id=sid, status=SolverExecutionStatus.QUEUED)
        for sid in body.solvers
    }
    results: list[SolverResultSummary] = []

    def _flush(
        *,
        run_status: OptimizationRunStatus,
        data_source: DataSource | None = None,
        vehicle_count: int | None = None,
        station_count: int | None = None,
        error_message: str | None = None,
        error_traceback: str | None = None,
        completed_at: datetime | None = None,
    ) -> OptimizationRunRecord:
        record = initial.model_copy(
            update={
                "status": run_status,
                "data_source": data_source or initial.data_source,
                "vehicle_count": (
                    vehicle_count if vehicle_count is not None else initial.vehicle_count
                ),
                "station_count": (
                    station_count if station_count is not None else initial.station_count
                ),
                "solver_progress": [progress_by_id[sid] for sid in body.solvers],
                "results": list(results),
                "best_solver_id": _best_feasible_solver(results),
                "error_message": error_message,
                "error_traceback": error_traceback,
                "completed_at": completed_at,
            }
        )
        repo.save_optimization_run(org_id, record)
        return record

    try:
        _flush(run_status=OptimizationRunStatus.RUNNING)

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

        api_source = DataSource(slot_source.value)
        _flush(
            run_status=OptimizationRunStatus.RUNNING,
            data_source=api_source,
            vehicle_count=len(vehicles),
            station_count=len(stations),
        )

        cooperative_limit = max(1.0, body.solver_timeout_seconds - 1.5)
        cfg = SolverConfig(
            seed=body.seed,
            allow_repair=body.allow_repair,
            time_limit_seconds=min(30.0, cooperative_limit),
        )

        for solver_id in body.solvers:
            started_at = datetime.now(tz=UTC)
            t0 = time.perf_counter()
            est_qubits, skip_reason = _check_quantum_size_guard(solver_id, problem, body)

            progress_by_id[solver_id] = SolverProgressItem(
                solver_id=solver_id,
                status=SolverExecutionStatus.RUNNING,
                started_at=started_at,
                estimated_qubits=est_qubits,
            )
            _flush(
                run_status=OptimizationRunStatus.RUNNING,
                data_source=api_source,
                vehicle_count=len(vehicles),
                station_count=len(stations),
            )

            if skip_reason is not None:
                done_at = datetime.now(tz=UTC)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                progress_by_id[solver_id] = SolverProgressItem(
                    solver_id=solver_id,
                    status=SolverExecutionStatus.SKIPPED,
                    started_at=started_at,
                    completed_at=done_at,
                    elapsed_ms=elapsed_ms,
                    skip_reason=skip_reason,
                    estimated_qubits=est_qubits,
                )
                results.append(
                    SolverResultSummary(
                        solver_id=solver_id,
                        status=SolverExecutionStatus.SKIPPED,
                        feasible=False,
                        repaired=False,
                        metrics=None,
                        wall_time_ms=elapsed_ms,
                        skip_reason=skip_reason,
                        estimated_qubits=est_qubits,
                        notes=skip_reason,
                    )
                )
                _flush(
                    run_status=OptimizationRunStatus.RUNNING,
                    data_source=api_source,
                    vehicle_count=len(vehicles),
                    station_count=len(stations),
                )
                continue

            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            future = executor.submit(_run_single_solver, solver_id, problem, cfg)
            try:
                res = future.result(timeout=body.solver_timeout_seconds)
                done_at = datetime.now(tz=UTC)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                summary = _solver_result_to_summary(res, estimated_qubits=est_qubits)
                results.append(summary)
                progress_by_id[solver_id] = SolverProgressItem(
                    solver_id=solver_id,
                    status=SolverExecutionStatus.DONE,
                    started_at=started_at,
                    completed_at=done_at,
                    elapsed_ms=res.wall_time_ms or elapsed_ms,
                    estimated_qubits=est_qubits,
                )
            except concurrent.futures.TimeoutError:
                done_at = datetime.now(tz=UTC)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                err_msg = f"Solver timed out after {body.solver_timeout_seconds:.1f}s"
                progress_by_id[solver_id] = SolverProgressItem(
                    solver_id=solver_id,
                    status=SolverExecutionStatus.TIMED_OUT,
                    started_at=started_at,
                    completed_at=done_at,
                    elapsed_ms=elapsed_ms,
                    error_message=err_msg,
                    estimated_qubits=est_qubits,
                )
                results.append(
                    SolverResultSummary(
                        solver_id=solver_id,
                        status=SolverExecutionStatus.TIMED_OUT,
                        feasible=False,
                        repaired=False,
                        metrics=None,
                        wall_time_ms=elapsed_ms,
                        error_message=err_msg,
                        estimated_qubits=est_qubits,
                        notes=err_msg,
                    )
                )
            except Exception as exc:
                done_at = datetime.now(tz=UTC)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                err_msg = f"{type(exc).__name__}: {exc}"
                progress_by_id[solver_id] = SolverProgressItem(
                    solver_id=solver_id,
                    status=SolverExecutionStatus.FAILED,
                    started_at=started_at,
                    completed_at=done_at,
                    elapsed_ms=elapsed_ms,
                    error_message=err_msg,
                    estimated_qubits=est_qubits,
                )
                results.append(
                    SolverResultSummary(
                        solver_id=solver_id,
                        status=SolverExecutionStatus.FAILED,
                        feasible=False,
                        repaired=False,
                        metrics=None,
                        wall_time_ms=elapsed_ms,
                        error_message=err_msg,
                        estimated_qubits=est_qubits,
                        notes=err_msg,
                    )
                )
            finally:
                # Never block waiting on a hung worker thread if timeout fired
                executor.shutdown(wait=False, cancel_futures=True)

            _flush(
                run_status=OptimizationRunStatus.RUNNING,
                data_source=api_source,
                vehicle_count=len(vehicles),
                station_count=len(stations),
            )

        best_solver_id = _best_feasible_solver(results)
        if best_solver_id is None:
            repo.create_notification(
                org_id,
                severity=NotificationSeverity.WARNING,
                title=f"Optimization run {run_id} found no feasible schedule",
                message=(
                    "No completed solver satisfied all hard energy and grid constraints."
                ),
            )

        _flush(
            run_status=OptimizationRunStatus.COMPLETED,
            data_source=api_source,
            vehicle_count=len(vehicles),
            station_count=len(stations),
            completed_at=datetime.now(tz=UTC),
        )
    except Exception as exc:
        tb = traceback.format_exc()
        err_now = datetime.now(tz=UTC)
        for sid, item in list(progress_by_id.items()):
            if item.status in (SolverExecutionStatus.QUEUED, SolverExecutionStatus.RUNNING):
                progress_by_id[sid] = item.model_copy(
                    update={
                        "status": SolverExecutionStatus.FAILED,
                        "completed_at": err_now,
                        "error_message": str(exc),
                    }
                )
        _flush(
            run_status=OptimizationRunStatus.FAILED,
            error_message=str(exc),
            error_traceback=tb,
            completed_at=err_now,
        )
