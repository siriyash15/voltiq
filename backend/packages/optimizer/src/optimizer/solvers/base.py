"""Shared Solver protocol, independent finalizer, and explicit schedule repair."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from optimizer.contracts import SolverId
from optimizer.domain import (
    Allocation,
    QuantumTelemetry,
    Schedule,
    SchedulingProblem,
    SolverConfig,
    SolverResult,
)
from optimizer.metrics import compute_metrics
from optimizer.validator import POWER_TOL, validate_schedule


class Solver(Protocol):
    """Unified interface implemented by all classical, metaheuristic, MILP, and QUBO solvers."""

    @property
    def solver_id(self) -> SolverId: ...

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult: ...


def finalize_solver_result(
    *,
    solver_id: SolverId,
    problem: SchedulingProblem,
    raw_schedule: Schedule,
    wall_time_ms: float,
    allow_repair: bool,
    repair_fn: Callable[[SchedulingProblem, Schedule], Schedule] | None = None,
    mip_gap: float | None = None,
    quantum_telemetry: QuantumTelemetry | None = None,
    notes: str | None = None,
) -> SolverResult:
    """Validate raw schedule independently; optionally repair and report both raw & repaired."""
    raw_validation = validate_schedule(problem, raw_schedule)
    raw_metrics = compute_metrics(problem, raw_schedule)

    if raw_validation.feasible or not allow_repair or repair_fn is None:
        return SolverResult(
            solver_id=solver_id,
            schedule=raw_schedule,
            validation=raw_validation,
            metrics=raw_metrics,
            feasible=raw_validation.feasible,
            wall_time_ms=round(wall_time_ms, 3),
            repaired=False,
            raw_metrics=None,
            raw_feasible=None,
            mip_gap=mip_gap,
            quantum_telemetry=quantum_telemetry,
            notes=notes,
        )

    repaired_schedule = repair_fn(problem, raw_schedule)
    repaired_validation = validate_schedule(problem, repaired_schedule)
    repaired_metrics = compute_metrics(problem, repaired_schedule)

    return SolverResult(
        solver_id=solver_id,
        schedule=repaired_schedule,
        validation=repaired_validation,
        metrics=repaired_metrics,
        feasible=repaired_validation.feasible,
        wall_time_ms=round(wall_time_ms, 3),
        repaired=True,
        raw_metrics=raw_metrics,
        raw_feasible=raw_validation.feasible,
        mip_gap=mip_gap,
        quantum_telemetry=quantum_telemetry,
        notes=notes,
    )


def repair_schedule(problem: SchedulingProblem, schedule: Schedule) -> Schedule:
    """Explicit greedy constraint-repair pass for non-exact solvers.

    1. Filters invalid IDs / out-of-window / zero allocations and snaps power to feasible levels.
    2. Resolves multi-station-per-vehicle, multi-vehicle-per-station, and grid cap conflicts.
    3. Trims excess energy beyond battery headroom and fills any unmet energy deficits.
    """
    vehicles = {v.vehicle_id: v for v in problem.vehicles}
    stations = {s.station_id: s for s in problem.stations}
    slots = {s.slot_index: s for s in problem.slots}
    slot_hours = problem.slot_hours
    positive_levels = sorted(p for p in problem.power_levels_kw if p > POWER_TOL)
    min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0

    # Step 1: Sanitize & snap allocations
    grid: dict[tuple[str, str, int], float] = {}
    for alloc in schedule.allocations:
        if alloc.power_kw <= POWER_TOL:
            continue
        v = vehicles.get(alloc.vehicle_id)
        s = stations.get(alloc.station_id)
        if v is None or s is None or alloc.slot_index not in slots:
            continue
        if not (v.arrival_slot <= alloc.slot_index < v.deadline_slot):
            continue
        feasible_lvls = [p for p in problem.feasible_power_levels(v, s) if p > POWER_TOL]
        if not feasible_lvls:
            continue
        snapped = min(feasible_lvls, key=lambda lvl: abs(lvl - alloc.power_kw))
        key = (v.vehicle_id, s.station_id, alloc.slot_index)
        grid[key] = max(grid.get(key, 0.0), snapped)

    # Step 2: Conflict resolution per slot (1 vehicle per station, 1 station per vehicle, grid cap)
    cleaned: dict[tuple[str, str, int], float] = {}
    slot_load = [0.0] * problem.num_slots
    vehicle_used: set[tuple[str, int]] = set()
    station_used: set[tuple[str, int]] = set()
    vehicle_energy: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}

    # Process highest urgency (earliest deadline) vehicles first
    sorted_items = sorted(
        grid.items(),
        key=lambda kv: (kv[0][2], vehicles[kv[0][0]].deadline_slot, -kv[1], kv[0][0], kv[0][1]),
    )
    for (vid, sid, t), pwr in sorted_items:
        if (vid, t) in vehicle_used or (sid, t) in station_used:
            continue
        v = vehicles[vid]
        s = stations[sid]
        # Skip if vehicle already met its target
        if vehicle_energy[vid] >= v.energy_required_kwh - 1e-6:
            continue
        # Respect battery headroom
        max_allowed_energy = v.max_acceptable_kwh + min_step_kwh
        if vehicle_energy[vid] + pwr * slot_hours > max_allowed_energy + 1e-6:
            feasible_lvls = [
                p
                for p in problem.feasible_power_levels(v, s)
                if p > POWER_TOL
                and vehicle_energy[vid] + p * slot_hours <= max_allowed_energy + 1e-6
            ]
            if not feasible_lvls:
                continue
            pwr = max(feasible_lvls)

        cap_kw = slots[t].solar_kw + slots[t].grid_import_limit_kw
        headroom_kw = cap_kw - slot_load[t]
        if pwr > headroom_kw + POWER_TOL:
            feasible_lvls = [
                p
                for p in problem.feasible_power_levels(v, s)
                if p > POWER_TOL and p <= headroom_kw + POWER_TOL
            ]
            if not feasible_lvls:
                continue
            pwr = max(feasible_lvls)

        cleaned[(vid, sid, t)] = pwr
        vehicle_used.add((vid, t))
        station_used.add((sid, t))
        slot_load[t] += pwr
        vehicle_energy[vid] += pwr * slot_hours

    # Step 3: Fill remaining unmet energy deficits greedily (EDF order, cheapest/solar slots first)
    deficits = sorted(
        problem.vehicles,
        key=lambda v: (v.deadline_slot, -(v.energy_required_kwh - vehicle_energy[v.vehicle_id])),
    )
    for v in deficits:
        remaining = v.energy_required_kwh - vehicle_energy[v.vehicle_id]
        if remaining <= 1e-4:
            continue
        # Candidate slots ordered by net marginal cost (solar + low tariff + earlier slot)
        candidate_slots = sorted(
            range(v.arrival_slot, v.deadline_slot),
            key=lambda t: (
                0 if slot_load[t] < slots[t].solar_kw else 1,
                slots[t].tariff_per_kwh,
                t,
            ),
        )
        for t in candidate_slots:
            if remaining <= 1e-4:
                break
            if (v.vehicle_id, t) in vehicle_used:
                continue
            cap_kw = slots[t].solar_kw + slots[t].grid_import_limit_kw
            headroom_kw = cap_kw - slot_load[t]
            if headroom_kw <= POWER_TOL:
                continue
            max_allowed_energy = v.max_acceptable_kwh + min_step_kwh
            for s in sorted(problem.stations, key=lambda st: -st.max_kw):
                if (s.station_id, t) in station_used:
                    continue
                feasible_lvls = [
                    p
                    for p in problem.feasible_power_levels(v, s)
                    if p > POWER_TOL
                    and p <= headroom_kw + POWER_TOL
                    and vehicle_energy[v.vehicle_id] + p * slot_hours <= max_allowed_energy + 1e-6
                ]
                if not feasible_lvls:
                    continue
                # Pick smallest level >= needed power if possible, else largest feasible
                needed_kw = remaining / slot_hours
                ge_levels = [p for p in feasible_lvls if p >= needed_kw - 1e-6]
                chosen = min(ge_levels) if ge_levels else max(feasible_lvls)
                cleaned[(v.vehicle_id, s.station_id, t)] = chosen
                vehicle_used.add((v.vehicle_id, t))
                station_used.add((s.station_id, t))
                slot_load[t] += chosen
                vehicle_energy[v.vehicle_id] += chosen * slot_hours
                remaining = v.energy_required_kwh - vehicle_energy[v.vehicle_id]
                break

    allocs = tuple(
        Allocation(vehicle_id=vid, station_id=sid, slot_index=t, power_kw=pwr)
        for (vid, sid, t), pwr in sorted(cleaned.items(), key=lambda kv: (kv[0][2], kv[0][0]))
    )
    return Schedule(allocations=allocs)
