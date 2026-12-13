"""Tests for per-solver execution, quantum size guard, partial saves, timeouts & crash handling."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from app.core.schemas import DataSource
from app.models.domain import (
    NotificationRecord,
    NotificationSeverity,
    OptimizationRunRecord,
    OptimizationRunRequest,
    OptimizationRunStatus,
    SiteSettingsRecord,
    SolverExecutionStatus,
    SolverProgressItem,
    StationRecord,
    VehicleRecord,
)
from app.repositories.firestore_repo import default_site_settings
from app.services import optimization_service
from optimizer.contracts import SolverId
from optimizer.domain import ConnectorType


class _RecordingOptRepo:
    def __init__(self, *, vehicles: list[VehicleRecord], stations: list[StationRecord]) -> None:
        self._vehicles = vehicles
        self._stations = stations
        self.runs: dict[str, OptimizationRunRecord] = {}
        self.snapshots: list[OptimizationRunRecord] = []
        self.notifications: list[NotificationRecord] = []

    def get_settings(self, _org_id: str) -> SiteSettingsRecord:
        return SiteSettingsRecord.model_validate(default_site_settings())

    def list_vehicles(self, _org_id: str) -> list[VehicleRecord]:
        return list(self._vehicles)

    def list_stations(self, _org_id: str) -> list[StationRecord]:
        return list(self._stations)

    def save_optimization_run(self, _org_id: str, run: OptimizationRunRecord) -> None:
        self.runs[run.run_id] = run
        self.snapshots.append(run.model_copy(deep=True))

    def get_optimization_run(self, _org_id: str, run_id: str) -> OptimizationRunRecord:
        return self.runs[run_id]

    def create_notification(
        self,
        _org_id: str,
        *,
        severity: NotificationSeverity,
        title: str,
        message: str,
    ) -> NotificationRecord:
        n = NotificationRecord(
            notification_id=f"notif-{len(self.notifications) + 1}",
            severity=severity,
            title=title,
            message=message,
            created_at=datetime.now(tz=UTC),
        )
        self.notifications.append(n)
        return n


def _make_fleet(
    num_vehicles: int, num_stations: int
) -> tuple[list[VehicleRecord], list[StationRecord]]:
    now = datetime.now(tz=UTC)
    vehicles = [
        VehicleRecord(
            vehicle_id=f"VEH{i + 1:03d}",
            label=f"Driver {i + 1} EV",
            battery_kwh=60.0,
            max_charge_kw=11.0,
            connector_type=ConnectorType.TYPE2,
            default_arrival_soc=0.30,
            default_target_soc=0.55,
            arrival_slot=0,
            deadline_slot=24,
            created_at=now,
        )
        for i in range(num_vehicles)
    ]
    stations = [
        StationRecord(
            station_id=f"CHG{j + 1:03d}",
            label=f"Charger {j + 1}",
            lot="Lot-A",
            max_kw=22.0,
            connector_type=ConnectorType.TYPE2,
            created_at=now,
        )
        for j in range(num_stations)
    ]
    return vehicles, stations


def _seed_queued_run(
    repo: _RecordingOptRepo,
    run_id: str,
    solvers: list[SolverId],
    v_count: int,
    s_count: int,
) -> None:
    repo.save_optimization_run(
        "org_test",
        OptimizationRunRecord(
            run_id=run_id,
            status=OptimizationRunStatus.QUEUED,
            problem_id=run_id,
            data_source=DataSource.REAL,
            vehicle_count=v_count,
            station_count=s_count,
            num_slots=24,
            requested_solvers=solvers,
            solver_progress=[
                SolverProgressItem(solver_id=s, status=SolverExecutionStatus.QUEUED)
                for s in solvers
            ],
            results=[],
            created_at=datetime.now(tz=UTC),
        ),
    )


def test_oversized_qaoa_is_skipped_and_run_completes_with_other_solvers() -> None:
    vehicles, stations = _make_fleet(10, 4)
    repo = _RecordingOptRepo(vehicles=vehicles, stations=stations)
    solvers = [SolverId.GREEDY_EDF, SolverId.PRIORITY, SolverId.MILP_HIGHS, SolverId.QUBO_QAOA]
    _seed_queued_run(repo, "run-oversized", solvers, len(vehicles), len(stations))

    req = OptimizationRunRequest(
        solvers=solvers,
        num_slots=24,
        max_qaoa_qubits=16,
        use_forecast_headroom=False,
    )
    optimization_service.execute_optimization_run(repo, "org_test", "run-oversized", req)  # type: ignore[arg-type]

    final = repo.runs["run-oversized"]
    assert final.status == OptimizationRunStatus.COMPLETED
    assert final.completed_at is not None

    by_id = {r.solver_id: r for r in final.results}
    assert by_id[SolverId.QUBO_QAOA].status == SolverExecutionStatus.SKIPPED
    skip_reason = by_id[SolverId.QUBO_QAOA].skip_reason
    assert skip_reason is not None
    assert "qubits" in skip_reason
    assert "limit 16" in skip_reason

    for sid in (SolverId.GREEDY_EDF, SolverId.PRIORITY, SolverId.MILP_HIGHS):
        assert by_id[sid].status == SolverExecutionStatus.DONE
        assert by_id[sid].metrics is not None
        assert len(by_id[sid].allocations) > 0

    assert final.best_solver_id is not None
    assert final.best_solver_id != SolverId.QUBO_QAOA
    # Partial results were flushed incrementally while status was RUNNING
    running_with_partial = [
        s
        for s in repo.snapshots
        if s.status == OptimizationRunStatus.RUNNING and len(s.results) > 0
    ]
    assert len(running_with_partial) >= 2


def test_solver_failure_and_timeout_do_not_block_run_completion(monkeypatch: Any) -> None:
    vehicles, stations = _make_fleet(2, 2)
    repo = _RecordingOptRepo(vehicles=vehicles, stations=stations)
    solvers = [SolverId.GREEDY_EDF, SolverId.PRIORITY, SolverId.PSO]
    _seed_queued_run(repo, "run-isolated", solvers, len(vehicles), len(stations))

    orig_run = optimization_service._run_single_solver

    def _patched_run(solver_id: SolverId, problem: Any, cfg: Any) -> Any:
        if solver_id == SolverId.PRIORITY:
            raise RuntimeError("Simulated priority failure")
        if solver_id == SolverId.PSO:
            time.sleep(2.5)
        return orig_run(solver_id, problem, cfg)

    monkeypatch.setattr(optimization_service, "_run_single_solver", _patched_run)

    req = OptimizationRunRequest(
        solvers=solvers,
        num_slots=24,
        solver_timeout_seconds=1.0,
        use_forecast_headroom=False,
    )
    optimization_service.execute_optimization_run(repo, "org_test", "run-isolated", req)  # type: ignore[arg-type]

    final = repo.runs["run-isolated"]
    assert final.status == OptimizationRunStatus.COMPLETED
    by_id = {r.solver_id: r for r in final.results}
    assert by_id[SolverId.GREEDY_EDF].status == SolverExecutionStatus.DONE
    assert by_id[SolverId.PRIORITY].status == SolverExecutionStatus.FAILED
    assert "Simulated priority failure" in (by_id[SolverId.PRIORITY].error_message or "")
    assert by_id[SolverId.PSO].status == SolverExecutionStatus.TIMED_OUT


def test_crashed_background_task_marks_run_failed_with_traceback() -> None:
    repo = _RecordingOptRepo(vehicles=[], stations=[])
    solvers = [SolverId.GREEDY_EDF]
    _seed_queued_run(repo, "run-crash", solvers, 0, 0)

    req = OptimizationRunRequest(solvers=solvers, num_slots=24, use_forecast_headroom=False)
    optimization_service.execute_optimization_run(repo, "org_test", "run-crash", req)  # type: ignore[arg-type]

    final = repo.runs["run-crash"]
    assert final.status == OptimizationRunStatus.FAILED
    assert final.error_message is not None
    assert final.error_traceback is not None
    assert final.completed_at is not None
    assert final.solver_progress[0].status == SolverExecutionStatus.FAILED
