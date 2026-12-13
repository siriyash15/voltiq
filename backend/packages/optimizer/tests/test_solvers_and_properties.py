"""Phase 2 unit & Hypothesis property tests for all 7 VoltIQ solvers."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from optimizer import (
    Allocation,
    ConnectorType,
    DataSource,
    ObjectiveWeights,
    Schedule,
    SchedulingProblem,
    SlotContext,
    SolverConfig,
    SolverId,
    Station,
    Vehicle,
    compute_metrics,
    compute_milp_objective,
    finalize_solver_result,
    get_solver,
    list_solvers,
    repair_schedule,
    validate_schedule,
)


def _reference_problem() -> SchedulingProblem:
    slots = tuple(
        SlotContext(
            slot_index=t,
            tariff_per_kwh=0.18 if 2 <= t <= 5 else 0.32,
            solar_kw=8.0 if 2 <= t <= 5 else 2.0,
            grid_import_limit_kw=30.0,
            source=DataSource.SYNTHETIC,
        )
        for t in range(8)
    )
    vehicles = (
        Vehicle("EV-1", 50.0, 0.20, 0.35, 0, 5, 11.0),  # 7.5 kWh
        Vehicle("EV-2", 60.0, 0.30, 0.42, 1, 7, 22.0),  # 7.2 kWh
        Vehicle("EV-3", 40.0, 0.40, 0.55, 2, 8, 11.0),  # 6.0 kWh
    )
    stations = (
        Station("S-1", 11.0, ConnectorType.TYPE2, "Lot-A"),
        Station("S-2", 22.0, ConnectorType.CCS, "Lot-A"),
    )
    return SchedulingProblem(
        problem_id="phase2-ref",
        vehicles=vehicles,
        stations=stations,
        slots=slots,
        num_slots=8,
        weights=ObjectiveWeights(),
        source=DataSource.SYNTHETIC,
    )


def test_all_seven_solvers_solve_reference_instance() -> None:
    problem = _reference_problem()
    cfg = SolverConfig(
        seed=7,
        time_limit_seconds=5.0,
        qaoa_layers=1,
        qaoa_shots=128,
        sa_num_reads=32,
        ga_population_size=16,
        ga_generations=12,
        pso_particles=12,
        pso_iterations=12,
    )

    solvers = list_solvers()
    assert len(solvers) == 7

    results = {}
    for solver in solvers:
        res = solver.solve(problem, cfg)
        results[res.solver_id] = res
        independent_val = validate_schedule(problem, res.schedule)
        assert res.feasible == independent_val.feasible
        assert res.feasible is True, f"{res.solver_id} failed: {independent_val.violations}"
        assert res.metrics == compute_metrics(problem, res.schedule)
        assert res.wall_time_ms >= 0.0

    # Quantum / annealing telemetry checks
    qaoa_res = results[SolverId.QUBO_QAOA]
    assert qaoa_res.quantum_telemetry is not None
    assert qaoa_res.quantum_telemetry.is_simulated is True
    assert 1 <= qaoa_res.quantum_telemetry.max_subproblem_qubits <= 12
    assert qaoa_res.quantum_telemetry.circuit_depth > 0
    assert qaoa_res.quantum_telemetry.shots == 128

    sa_res = results[SolverId.QUBO_SA]
    assert sa_res.quantum_telemetry is not None
    assert sa_res.quantum_telemetry.is_simulated is True

    # MILP must beat or match all others on the MILP objective
    milp_obj = compute_milp_objective(problem, results[SolverId.MILP_HIGHS].schedule)
    for sid, res in results.items():
        assert milp_obj <= compute_milp_objective(problem, res.schedule) + 1e-5, sid


def test_repair_reporting_contract() -> None:
    problem = _reference_problem()
    # Deliberately broken raw schedule (multi-vehicle station conflict + unmet energy)
    broken = Schedule(
        allocations=(
            Allocation("EV-1", "S-1", 0, 11.0),
            Allocation("EV-2", "S-1", 0, 11.0),  # outside EV-2 window & same station
        )
    )
    res = finalize_solver_result(
        solver_id=SolverId.QUBO_SA,
        problem=problem,
        raw_schedule=broken,
        wall_time_ms=1.5,
        allow_repair=True,
        repair_fn=repair_schedule,
    )
    assert res.repaired is True
    assert res.raw_feasible is False
    assert res.raw_metrics is not None
    assert res.feasible is True
    assert res.validation.feasible is True
    assert res.metrics.total_energy_delivered_kwh >= res.raw_metrics.total_energy_delivered_kwh


@st.composite
def random_ev_problems(draw: st.DrawFn, *, likely_feasible: bool = False) -> SchedulingProblem:
    num_slots = draw(st.integers(min_value=4, max_value=8))
    num_stations = draw(st.integers(min_value=2 if likely_feasible else 1, max_value=3))
    num_vehicles = draw(st.integers(min_value=1, max_value=3 if likely_feasible else 4))

    stations = tuple(
        Station(
            station_id=f"S-{i + 1}",
            max_kw=draw(st.sampled_from([11.0, 22.0])),
            connector_type=ConnectorType.TYPE2,
            lot="Lot-1",
        )
        for i in range(num_stations)
    )

    grid_cap = (
        draw(st.floats(min_value=25.0, max_value=50.0))
        if likely_feasible
        else draw(st.floats(min_value=10.0, max_value=45.0))
    )
    slots = tuple(
        SlotContext(
            slot_index=t,
            tariff_per_kwh=round(draw(st.floats(min_value=0.10, max_value=0.45)), 3),
            solar_kw=round(draw(st.floats(min_value=0.0, max_value=12.0)), 2),
            grid_import_limit_kw=round(grid_cap, 2),
            source=DataSource.SYNTHETIC,
        )
        for t in range(num_slots)
    )

    vehicles: list[Vehicle] = []
    for i in range(num_vehicles):
        arr = draw(st.integers(min_value=0, max_value=num_slots - 2))
        min_dead = min(num_slots, arr + (2 if likely_feasible else 1))
        dead = draw(st.integers(min_value=min_dead, max_value=num_slots))
        arr_soc = round(draw(st.floats(min_value=0.15, max_value=0.50)), 3)
        delta_soc = round(
            draw(st.floats(min_value=0.05, max_value=0.12 if likely_feasible else 0.25)),
            3,
        )
        vehicles.append(
            Vehicle(
                vehicle_id=f"EV-{i + 1}",
                battery_kwh=40.0,
                arrival_soc=arr_soc,
                target_soc=round(min(0.95, arr_soc + delta_soc), 3),
                arrival_slot=arr,
                deadline_slot=dead,
                max_charge_kw=draw(st.sampled_from([7.4, 11.0, 22.0])),
            )
        )

    return SchedulingProblem(
        problem_id="hyp-rand",
        vehicles=tuple(vehicles),
        stations=stations,
        slots=slots,
        num_slots=num_slots,
        weights=ObjectiveWeights(),
        source=DataSource.SYNTHETIC,
    )


@settings(max_examples=12, deadline=None)
@given(problem=random_ev_problems(likely_feasible=False))
def test_property_all_solvers_pass_validator_or_flag_infeasible(
    problem: SchedulingProblem,
) -> None:
    cfg = SolverConfig(
        seed=11,
        time_limit_seconds=3.0,
        qaoa_layers=1,
        qaoa_shots=64,
        sa_num_reads=16,
        ga_population_size=10,
        ga_generations=6,
        pso_particles=8,
        pso_iterations=6,
    )
    for solver in list_solvers():
        res = solver.solve(problem, cfg)
        val = validate_schedule(problem, res.schedule)
        assert res.feasible == val.feasible
        if not res.feasible:
            assert len(res.validation.violations) > 0
        if res.solver_id == SolverId.QUBO_QAOA and res.quantum_telemetry is not None:
            assert res.quantum_telemetry.is_simulated is True
            assert res.quantum_telemetry.max_subproblem_qubits <= 12


@settings(max_examples=15, deadline=None)
@given(problem=random_ev_problems(likely_feasible=True))
def test_property_milp_never_worse_than_heuristics_on_milp_objective(
    problem: SchedulingProblem,
) -> None:
    cfg = SolverConfig(
        seed=5,
        time_limit_seconds=5.0,
        ga_population_size=12,
        ga_generations=8,
        pso_particles=10,
        pso_iterations=8,
    )
    milp_res = get_solver(SolverId.MILP_HIGHS).solve(problem, cfg)
    heuristics = (
        SolverId.GREEDY_EDF,
        SolverId.PRIORITY,
        SolverId.GENETIC_ALGORITHM,
        SolverId.PSO,
    )
    if not milp_res.feasible:
        # If the random instance itself is infeasible, no heuristic can produce a feasible schedule
        for sid in heuristics:
            h_res = get_solver(sid).solve(problem, cfg)
            assert h_res.feasible is False
        return

    milp_obj = compute_milp_objective(problem, milp_res.schedule)
    for sid in heuristics:
        h_res = get_solver(sid).solve(problem, cfg)
        if h_res.feasible:
            h_obj = compute_milp_objective(problem, h_res.schedule)
            assert milp_obj <= h_obj + 1e-5, (
                f"MILP objective {milp_obj} > {sid} objective {h_obj}"
            )
