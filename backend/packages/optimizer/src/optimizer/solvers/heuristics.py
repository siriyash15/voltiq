"""Classical heuristic EV charging solvers: Greedy/EDF and Priority."""

from __future__ import annotations

import time

from optimizer.contracts import SolverId
from optimizer.domain import (
    Allocation,
    Schedule,
    SchedulingProblem,
    SolverConfig,
    SolverResult,
)
from optimizer.solvers.base import finalize_solver_result
from optimizer.validator import POWER_TOL


def _pick_power_level(
    feasible_positive: list[float],
    remaining_kwh: float,
    slot_hours: float,
    *,
    prefer_max: bool,
) -> float:
    if prefer_max:
        needed_kw = remaining_kwh / slot_hours
        ge = [p for p in feasible_positive if p >= needed_kw - 1e-6]
        return min(ge) if ge else max(feasible_positive)
    needed_kw = remaining_kwh / slot_hours
    ge = [p for p in feasible_positive if p >= needed_kw - 1e-6]
    return min(ge) if ge else min(feasible_positive)


class GreedyEdfSolver:
    """Earliest Deadline First (EDF) greedy scheduler."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.GREEDY_EDF

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        _ = config
        t0 = time.perf_counter()

        slot_hours = problem.slot_hours
        positive_levels = sorted(p for p in problem.power_levels_kw if p > POWER_TOL)
        min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0

        remaining_kwh: dict[str, float] = {
            v.vehicle_id: v.energy_required_kwh for v in problem.vehicles
        }
        delivered_kwh: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}
        allocations: list[Allocation] = []

        stations_sorted = sorted(problem.stations, key=lambda s: -s.max_kw)

        for slot in problem.slots:
            t = slot.slot_index
            cap_kw = slot.solar_kw + slot.grid_import_limit_kw
            used_kw = 0.0
            used_stations: set[str] = set()

            active_vehicles = [
                v
                for v in problem.vehicles
                if v.arrival_slot <= t < v.deadline_slot and remaining_kwh[v.vehicle_id] > 1e-4
            ]
            # EDF order: earliest deadline first, then largest remaining energy
            active_vehicles.sort(
                key=lambda v: (v.deadline_slot, -remaining_kwh[v.vehicle_id], v.vehicle_id)
            )

            for v in active_vehicles:
                headroom_kw = cap_kw - used_kw
                if headroom_kw <= POWER_TOL:
                    break
                max_accept = v.max_acceptable_kwh + min_step_kwh
                for s in stations_sorted:
                    if s.station_id in used_stations:
                        continue
                    feasible = [
                        p
                        for p in problem.feasible_power_levels(v, s)
                        if p > POWER_TOL
                        and p <= headroom_kw + POWER_TOL
                        and delivered_kwh[v.vehicle_id] + p * slot_hours <= max_accept + 1e-6
                    ]
                    if not feasible:
                        continue
                    chosen = _pick_power_level(
                        feasible, remaining_kwh[v.vehicle_id], slot_hours, prefer_max=True
                    )
                    allocations.append(
                        Allocation(
                            vehicle_id=v.vehicle_id,
                            station_id=s.station_id,
                            slot_index=t,
                            power_kw=chosen,
                        )
                    )
                    used_stations.add(s.station_id)
                    used_kw += chosen
                    delivered_kwh[v.vehicle_id] += chosen * slot_hours
                    remaining_kwh[v.vehicle_id] = max(
                        0.0, v.energy_required_kwh - delivered_kwh[v.vehicle_id]
                    )
                    break

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=Schedule(allocations=tuple(allocations)),
            wall_time_ms=elapsed_ms,
            allow_repair=False,
            notes="Greedy Earliest-Deadline-First chronological dispatch",
        )


class PrioritySolver:
    """Tariff-, solar-, and slack-aware urgency priority scheduler."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.PRIORITY

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        _ = config
        t0 = time.perf_counter()

        slot_hours = problem.slot_hours
        positive_levels = sorted(p for p in problem.power_levels_kw if p > POWER_TOL)
        min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0

        delivered_kwh: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}
        vehicle_used: set[tuple[str, int]] = set()
        station_used: set[tuple[str, int]] = set()
        slot_load = [0.0] * problem.num_slots
        allocations: list[Allocation] = []

        # Order vehicles by tightest slack (least window margin relative to required energy)
        vehicles_ordered = sorted(
            problem.vehicles,
            key=lambda v: (
                v.window_slots - (v.energy_required_kwh / max(v.max_charge_kw * slot_hours, 1e-6)),
                v.deadline_slot,
                v.vehicle_id,
            ),
        )
        stations_sorted = sorted(problem.stations, key=lambda s: -s.max_kw)
        max_tariff = max((s.tariff_per_kwh for s in problem.slots), default=1.0) or 1.0

        for v in vehicles_ordered:
            remaining = v.energy_required_kwh - delivered_kwh[v.vehicle_id]
            if remaining <= 1e-4:
                continue

            # Rank vehicle's present slots: prefer solar surplus, low tariffs, and early slots
            present_slots = list(range(v.arrival_slot, v.deadline_slot))
            present_slots.sort(
                key=lambda t: (
                    0 if slot_load[t] < problem.slots[t].solar_kw else 1,
                    problem.slots[t].tariff_per_kwh / max_tariff,
                    0.02 * (t - v.arrival_slot),
                )
            )
            max_accept = v.max_acceptable_kwh + min_step_kwh

            for t in present_slots:
                if remaining <= 1e-4:
                    break
                if (v.vehicle_id, t) in vehicle_used:
                    continue
                slot_ctx = problem.slots[t]
                cap_kw = slot_ctx.solar_kw + slot_ctx.grid_import_limit_kw
                headroom_kw = cap_kw - slot_load[t]
                if headroom_kw <= POWER_TOL:
                    continue

                for s in stations_sorted:
                    if (s.station_id, t) in station_used:
                        continue
                    feasible = [
                        p
                        for p in problem.feasible_power_levels(v, s)
                        if p > POWER_TOL
                        and p <= headroom_kw + POWER_TOL
                        and delivered_kwh[v.vehicle_id] + p * slot_hours <= max_accept + 1e-6
                    ]
                    if not feasible:
                        continue
                    chosen = _pick_power_level(feasible, remaining, slot_hours, prefer_max=True)
                    allocations.append(
                        Allocation(
                            vehicle_id=v.vehicle_id,
                            station_id=s.station_id,
                            slot_index=t,
                            power_kw=chosen,
                        )
                    )
                    vehicle_used.add((v.vehicle_id, t))
                    station_used.add((s.station_id, t))
                    slot_load[t] += chosen
                    delivered_kwh[v.vehicle_id] += chosen * slot_hours
                    remaining = max(0.0, v.energy_required_kwh - delivered_kwh[v.vehicle_id])
                    break

        allocations.sort(key=lambda a: (a.slot_index, a.vehicle_id))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=Schedule(allocations=tuple(allocations)),
            wall_time_ms=elapsed_ms,
            allow_repair=False,
            notes="Slack-urgency + solar/tariff-ranked priority scheduler",
        )
