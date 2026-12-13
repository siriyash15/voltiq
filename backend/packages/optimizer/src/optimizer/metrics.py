"""Single authoritative metrics and weighted-sum scorer for VoltIQ schedules."""

from __future__ import annotations

from optimizer.domain import Schedule, ScheduleMetrics, SchedulingProblem

EPS = 1e-9


def compute_metrics(problem: SchedulingProblem, schedule: Schedule) -> ScheduleMetrics:
    """Compute all 5 VoltIQ objectives and the unified weighted-sum score.

    Lower `weighted_score` is better. Every solver is scored exclusively by
    this function.
    """
    slot_hours = problem.slot_hours
    slot_load_kw: list[float] = [0.0] * problem.num_slots
    vehicle_energy_kwh: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}
    vehicle_first_slot: dict[str, int | None] = {v.vehicle_id: None for v in problem.vehicles}

    for alloc in schedule.allocations:
        if alloc.power_kw <= EPS:
            continue
        if 0 <= alloc.slot_index < problem.num_slots:
            slot_load_kw[alloc.slot_index] += alloc.power_kw
        if alloc.vehicle_id in vehicle_energy_kwh:
            vehicle_energy_kwh[alloc.vehicle_id] += alloc.power_kw * slot_hours
            prev = vehicle_first_slot[alloc.vehicle_id]
            if prev is None or alloc.slot_index < prev:
                vehicle_first_slot[alloc.vehicle_id] = alloc.slot_index

    # 1. Waiting time: slots from arrival to first active charge (or full window if uncharged)
    vehicles_with_demand = [v for v in problem.vehicles if v.energy_required_kwh > EPS]
    wait_slots_list: list[float] = []
    for v in vehicles_with_demand:
        first_slot = vehicle_first_slot[v.vehicle_id]
        if first_slot is None:
            wait = float(v.deadline_slot - v.arrival_slot)
        else:
            wait = float(max(0, first_slot - v.arrival_slot))
        wait_slots_list.append(wait)

    avg_waiting_slots = (
        sum(wait_slots_list) / len(wait_slots_list) if wait_slots_list else 0.0
    )
    total_waiting_minutes = sum(wait_slots_list) * problem.slot_duration_minutes

    # 2. Energy cost & 3. Peak grid kW & 4. Renewable utilization
    total_energy_cost = 0.0
    peak_grid_kw = 0.0
    total_solar_kwh = 0.0
    solar_used_kwh = 0.0

    for slot in problem.slots:
        load_kw = slot_load_kw[slot.slot_index]
        grid_import_kw = max(0.0, load_kw - slot.solar_kw)
        if grid_import_kw > peak_grid_kw:
            peak_grid_kw = grid_import_kw
        total_energy_cost += grid_import_kw * slot_hours * slot.tariff_per_kwh
        total_solar_kwh += slot.solar_kw * slot_hours
        solar_used_kwh += min(load_kw, slot.solar_kw) * slot_hours

    renewable_utilization = (
        solar_used_kwh / total_solar_kwh if total_solar_kwh > EPS else 1.0
    )

    # 5. Fairness: Jain's index over per-vehicle energy satisfaction ratios r_v in [0, 1]
    if not vehicles_with_demand:
        jains_fairness_index = 1.0
    else:
        ratios = [
            min(1.0, vehicle_energy_kwh[v.vehicle_id] / v.energy_required_kwh)
            for v in vehicles_with_demand
        ]
        sum_r = sum(ratios)
        sum_r_sq = sum(r * r for r in ratios)
        jains_fairness_index = (
            (sum_r * sum_r) / (len(ratios) * sum_r_sq) if sum_r_sq > EPS else 0.0
        )

    total_energy_delivered_kwh = sum(vehicle_energy_kwh.values())
    total_energy_requested_kwh = sum(v.energy_required_kwh for v in problem.vehicles)

    # Normalized weighted-sum score (lower is better)
    norm_wait = min(1.0, avg_waiting_slots / max(1, problem.num_slots))
    max_tariff = max((s.tariff_per_kwh for s in problem.slots), default=0.0)
    cost_ref = max(total_energy_requested_kwh * max_tariff, EPS)
    norm_cost = (
        min(2.0, total_energy_cost / cost_ref)
        if total_energy_requested_kwh > EPS and max_tariff > EPS
        else 0.0
    )
    max_grid_cap = max((s.grid_import_limit_kw for s in problem.slots), default=1.0)
    norm_peak = peak_grid_kw / max(max_grid_cap, EPS)
    ren_penalty = 1.0 - renewable_utilization
    fair_penalty = 1.0 - jains_fairness_index

    w = problem.weights
    total_w = (
        w.waiting_time + w.energy_cost + w.peak_grid_kw + w.renewable_utilization + w.fairness
    )
    weighted_score = (
        w.waiting_time * norm_wait
        + w.energy_cost * norm_cost
        + w.peak_grid_kw * norm_peak
        + w.renewable_utilization * ren_penalty
        + w.fairness * fair_penalty
    ) / total_w

    return ScheduleMetrics(
        avg_waiting_slots=round(avg_waiting_slots, 6),
        total_waiting_minutes=round(total_waiting_minutes, 4),
        total_energy_cost=round(total_energy_cost, 6),
        peak_grid_kw=round(peak_grid_kw, 6),
        renewable_utilization=round(renewable_utilization, 6),
        jains_fairness_index=round(jains_fairness_index, 6),
        total_energy_delivered_kwh=round(total_energy_delivered_kwh, 6),
        total_energy_requested_kwh=round(total_energy_requested_kwh, 6),
        weighted_score=round(weighted_score, 6),
    )
