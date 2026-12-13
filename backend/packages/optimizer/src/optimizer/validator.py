"""Independent hard-constraint validator for VoltIQ charging schedules."""

from __future__ import annotations

import math

from optimizer.domain import (
    ConstraintViolation,
    Schedule,
    SchedulingProblem,
    ValidationResult,
)

POWER_TOL = 1e-6


def validate_schedule(
    problem: SchedulingProblem,
    schedule: Schedule,
    *,
    energy_tolerance_kwh: float = 1e-4,
) -> ValidationResult:
    """Independently verify every hard physical and scheduling constraint.

    Solvers must never mark their own output feasible; this function is the
    single source of truth for feasibility and unmet energy reporting.
    """
    violations: list[ConstraintViolation] = []
    vehicles = {v.vehicle_id: v for v in problem.vehicles}
    stations = {s.station_id: s for s in problem.stations}
    slots = {s.slot_index: s for s in problem.slots}

    seen_keys: set[tuple[str, str, int]] = set()
    vehicle_slot_stations: dict[tuple[str, int], list[str]] = {}
    station_slot_vehicles: dict[tuple[str, int], list[str]] = {}
    station_slot_power: dict[tuple[str, int], float] = {}
    slot_total_power: dict[int, float] = {}
    vehicle_energy_kwh: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}

    slot_hours = problem.slot_hours

    for alloc in schedule.allocations:
        if not math.isfinite(alloc.power_kw) or alloc.power_kw < -POWER_TOL:
            violations.append(
                ConstraintViolation(
                    code="INVALID_POWER_VALUE",
                    message=f"Invalid non-finite or negative power {alloc.power_kw}",
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )
            continue

        key = (alloc.vehicle_id, alloc.station_id, alloc.slot_index)
        if key in seen_keys:
            violations.append(
                ConstraintViolation(
                    code="DUPLICATE_ALLOCATION",
                    message=(
                        f"Duplicate allocation for vehicle={alloc.vehicle_id}, "
                        f"station={alloc.station_id}, slot={alloc.slot_index}"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )
            continue
        seen_keys.add(key)

        vehicle = vehicles.get(alloc.vehicle_id)
        if vehicle is None:
            violations.append(
                ConstraintViolation(
                    code="UNKNOWN_VEHICLE",
                    message=f"Unknown vehicle_id {alloc.vehicle_id}",
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )
            continue

        station = stations.get(alloc.station_id)
        if station is None:
            violations.append(
                ConstraintViolation(
                    code="UNKNOWN_STATION",
                    message=f"Unknown station_id {alloc.station_id}",
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )
            continue

        if alloc.slot_index not in slots:
            violations.append(
                ConstraintViolation(
                    code="INVALID_SLOT",
                    message=(
                        f"Slot index {alloc.slot_index} out of horizon [0, {problem.num_slots})"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )
            continue

        if alloc.power_kw <= POWER_TOL:
            continue

        # Constraint 1: Discrete power level membership
        if not any(abs(alloc.power_kw - lvl) <= POWER_TOL for lvl in problem.power_levels_kw):
            violations.append(
                ConstraintViolation(
                    code="NON_DISCRETE_POWER",
                    message=(
                        f"Power {alloc.power_kw} kW is not in discrete levels "
                        f"{problem.power_levels_kw}"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )

        # Constraint 2: Vehicle & station hardware caps
        if alloc.power_kw > vehicle.max_charge_kw + POWER_TOL:
            violations.append(
                ConstraintViolation(
                    code="VEHICLE_POWER_LIMIT",
                    message=(
                        f"Power {alloc.power_kw} kW exceeds vehicle maxChargeKw "
                        f"{vehicle.max_charge_kw} kW"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )

        if alloc.power_kw > station.max_kw + POWER_TOL:
            violations.append(
                ConstraintViolation(
                    code="STATION_POWER_LIMIT",
                    message=(
                        f"Power {alloc.power_kw} kW exceeds station maxKw {station.max_kw} kW"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )

        # Constraint 3: Vehicle arrival/deadline presence window
        if not (vehicle.arrival_slot <= alloc.slot_index < vehicle.deadline_slot):
            violations.append(
                ConstraintViolation(
                    code="OUTSIDE_PRESENCE_WINDOW",
                    message=(
                        f"Slot {alloc.slot_index} outside vehicle presence "
                        f"[{vehicle.arrival_slot}, {vehicle.deadline_slot})"
                    ),
                    slot_index=alloc.slot_index,
                    vehicle_id=alloc.vehicle_id,
                    station_id=alloc.station_id,
                )
            )

        vehicle_slot_stations.setdefault((alloc.vehicle_id, alloc.slot_index), []).append(
            alloc.station_id
        )
        station_slot_vehicles.setdefault((alloc.station_id, alloc.slot_index), []).append(
            alloc.vehicle_id
        )
        station_slot_power[(alloc.station_id, alloc.slot_index)] = (
            station_slot_power.get((alloc.station_id, alloc.slot_index), 0.0) + alloc.power_kw
        )
        slot_total_power[alloc.slot_index] = (
            slot_total_power.get(alloc.slot_index, 0.0) + alloc.power_kw
        )
        vehicle_energy_kwh[alloc.vehicle_id] += alloc.power_kw * slot_hours

    # Constraint 4: At most one station per vehicle per slot
    for (vehicle_id, slot_idx), assigned_stations in vehicle_slot_stations.items():
        if len(assigned_stations) > 1:
            violations.append(
                ConstraintViolation(
                    code="MULTI_STATION_VEHICLE",
                    message=(
                        f"Vehicle {vehicle_id} assigned to multiple stations "
                        f"{assigned_stations} in slot {slot_idx}"
                    ),
                    slot_index=slot_idx,
                    vehicle_id=vehicle_id,
                )
            )

    # Constraint 5: At most one vehicle per station per slot
    for (station_id, slot_idx), assigned_vehicles in station_slot_vehicles.items():
        if len(assigned_vehicles) > 1:
            violations.append(
                ConstraintViolation(
                    code="MULTI_VEHICLE_STATION",
                    message=(
                        f"Station {station_id} assigned to multiple vehicles "
                        f"{assigned_vehicles} in slot {slot_idx}"
                    ),
                    slot_index=slot_idx,
                    station_id=station_id,
                )
            )

    # Constraint 6: Aggregate station power cap per slot
    for (station_id, slot_idx), total_kw in station_slot_power.items():
        station = stations[station_id]
        if total_kw > station.max_kw + POWER_TOL:
            violations.append(
                ConstraintViolation(
                    code="STATION_AGGREGATE_POWER_LIMIT",
                    message=(
                        f"Station {station_id} total power {total_kw:.3f} kW exceeds "
                        f"limit {station.max_kw:.3f} kW in slot {slot_idx}"
                    ),
                    slot_index=slot_idx,
                    station_id=station_id,
                )
            )

    # Constraint 7: Grid import limit per slot
    for slot_idx, slot_ctx in slots.items():
        total_kw = slot_total_power.get(slot_idx, 0.0)
        grid_import_kw = max(0.0, total_kw - slot_ctx.solar_kw)
        if grid_import_kw > slot_ctx.grid_import_limit_kw + POWER_TOL:
            violations.append(
                ConstraintViolation(
                    code="GRID_IMPORT_LIMIT",
                    message=(
                        f"Grid import {grid_import_kw:.3f} kW (load {total_kw:.3f} - solar "
                        f"{slot_ctx.solar_kw:.3f}) exceeds limit "
                        f"{slot_ctx.grid_import_limit_kw:.3f} kW in slot {slot_idx}"
                    ),
                    slot_index=slot_idx,
                )
            )

    # Constraint 8: Energy requirement met by deadline (no silent shorting) & battery cap guard
    positive_levels = [p for p in problem.power_levels_kw if p > POWER_TOL]
    min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0
    unmet_energy_kwh_by_vehicle: dict[str, float] = {}

    for vehicle in problem.vehicles:
        delivered = vehicle_energy_kwh[vehicle.vehicle_id]
        required = vehicle.energy_required_kwh
        deficit = max(0.0, required - delivered)
        if deficit > energy_tolerance_kwh:
            unmet_energy_kwh_by_vehicle[vehicle.vehicle_id] = round(deficit, 6)
            violations.append(
                ConstraintViolation(
                    code="UNMET_ENERGY_DEMAND",
                    message=(
                        f"Vehicle {vehicle.vehicle_id} received {delivered:.3f} kWh "
                        f"but required {required:.3f} kWh (short by {deficit:.3f} kWh)"
                    ),
                    vehicle_id=vehicle.vehicle_id,
                )
            )
        if delivered > vehicle.max_acceptable_kwh + min_step_kwh + energy_tolerance_kwh:
            violations.append(
                ConstraintViolation(
                    code="BATTERY_OVERCHARGE",
                    message=(
                        f"Vehicle {vehicle.vehicle_id} delivered {delivered:.3f} kWh "
                        f"exceeds battery headroom {vehicle.max_acceptable_kwh:.3f} kWh"
                    ),
                    vehicle_id=vehicle.vehicle_id,
                )
            )

    return ValidationResult(
        feasible=len(violations) == 0,
        violations=tuple(violations),
        unmet_energy_kwh_by_vehicle=unmet_energy_kwh_by_vehicle,
    )
