"""Phase 1 unit tests for domain model, validate_schedule(), and compute_metrics()."""

from __future__ import annotations

import pytest

from optimizer import (
    Allocation,
    ConnectorType,
    DataSource,
    ObjectiveWeights,
    Schedule,
    SchedulingProblem,
    SlotContext,
    Station,
    Vehicle,
    compute_metrics,
    validate_schedule,
)


def _sample_problem(
    *,
    num_slots: int = 8,
    grid_limit_kw: float = 25.0,
    solar_kw: float = 5.0,
) -> SchedulingProblem:
    slots = tuple(
        SlotContext(
            slot_index=t,
            tariff_per_kwh=0.20 if t < 4 else 0.40,
            solar_kw=solar_kw,
            grid_import_limit_kw=grid_limit_kw,
            source=DataSource.SYNTHETIC,
        )
        for t in range(num_slots)
    )
    vehicles = (
        Vehicle(
            vehicle_id="EV-1",
            battery_kwh=50.0,
            arrival_soc=0.20,
            target_soc=0.31,  # 5.5 kWh needed -> e.g. 2 slots at 11.0 kW (2 * 2.75 = 5.5 kWh)
            arrival_slot=0,
            deadline_slot=4,
            max_charge_kw=11.0,
        ),
        Vehicle(
            vehicle_id="EV-2",
            battery_kwh=40.0,
            arrival_soc=0.50,
            target_soc=0.5925,  # 3.7 kWh needed -> 2 slots at 7.4 kW (2 * 1.85 = 3.7 kWh)
            arrival_slot=2,
            deadline_slot=6,
            max_charge_kw=11.0,
        ),
    )
    stations = (
        Station(station_id="S-1", max_kw=11.0, connector_type=ConnectorType.TYPE2, lot="A"),
        Station(station_id="S-2", max_kw=22.0, connector_type=ConnectorType.CCS, lot="A"),
    )
    return SchedulingProblem(
        problem_id="prob-test-1",
        vehicles=vehicles,
        stations=stations,
        slots=slots,
        num_slots=num_slots,
        weights=ObjectiveWeights(),
        source=DataSource.SYNTHETIC,
    )


def test_vehicle_validation_guards() -> None:
    with pytest.raises(ValueError, match="target_soc"):
        Vehicle("EV-bad", 50.0, 0.8, 0.5, 0, 4, 11.0)
    with pytest.raises(ValueError, match="deadline_slot"):
        Vehicle("EV-bad", 50.0, 0.2, 0.5, 4, 4, 11.0)


def test_valid_schedule_passes_and_computes_exact_metrics() -> None:
    problem = _sample_problem()
    schedule = Schedule(
        allocations=(
            Allocation("EV-1", "S-1", 0, 11.0),
            Allocation("EV-1", "S-1", 1, 11.0),
            Allocation("EV-2", "S-2", 3, 7.4),
            Allocation("EV-2", "S-2", 4, 7.4),
        )
    )
    val = validate_schedule(problem, schedule)
    assert val.feasible is True
    assert val.violations == ()
    assert val.unmet_energy_kwh_by_vehicle == {}

    m = compute_metrics(problem, schedule)
    # EV-1 waits 0 slots (starts at 0), EV-2 waits 1 slot (arrives 2, starts at 3)
    assert m.avg_waiting_slots == pytest.approx(0.5)
    assert m.total_waiting_minutes == pytest.approx(15.0)
    # Slot 0: load 11 - solar 5 = 6 kW import * 0.25h * 0.20 = 0.30
    # Slot 1: load 11 - solar 5 = 6 kW import * 0.25h * 0.20 = 0.30
    # Slot 3: load 7.4 - solar 5 = 2.4 kW import * 0.25h * 0.20 = 0.12
    # Slot 4: load 7.4 - solar 5 = 2.4 kW import * 0.25h * 0.40 = 0.24 -> total = 0.96
    assert m.total_energy_cost == pytest.approx(0.96)
    assert m.peak_grid_kw == pytest.approx(6.0)
    # Total solar = 8 * 5 * 0.25 = 10 kWh; used = (5 + 5 + 5 + 5) * 0.25 = 5.0 kWh -> 0.50
    assert m.renewable_utilization == pytest.approx(0.5)
    assert m.jains_fairness_index == pytest.approx(1.0)
    assert m.total_energy_delivered_kwh == pytest.approx(9.2)


def test_validator_rejects_unmet_energy_never_silently_shorted() -> None:
    problem = _sample_problem()
    # EV-1 gets only 1 slot (2.75 kWh instead of 5.5 kWh)
    schedule = Schedule(
        allocations=(
            Allocation("EV-1", "S-1", 0, 11.0),
            Allocation("EV-2", "S-2", 2, 7.4),
            Allocation("EV-2", "S-2", 3, 7.4),
        )
    )
    val = validate_schedule(problem, schedule)
    assert val.feasible is False
    assert val.unmet_energy_kwh_by_vehicle == {"EV-1": pytest.approx(2.75)}
    assert any(v.code == "UNMET_ENERGY_DEMAND" for v in val.violations)


def test_validator_rejects_hard_constraint_violations() -> None:
    problem = _sample_problem(grid_limit_kw=10.0, solar_kw=0.0)
    schedule = Schedule(
        allocations=(
            # Non-discrete power level
            Allocation("EV-1", "S-1", 0, 5.0),
            # Outside presence window (EV-1 deadline is 4)
            Allocation("EV-1", "S-1", 4, 11.0),
            # Station S-2 shared by both vehicles in slot 2 + grid import 14.8 > 10.0
            Allocation("EV-1", "S-2", 2, 7.4),
            Allocation("EV-2", "S-2", 2, 7.4),
            # Vehicle EV-2 on two stations in slot 3
            Allocation("EV-2", "S-1", 3, 7.4),
            Allocation("EV-2", "S-2", 3, 7.4),
        )
    )
    val = validate_schedule(problem, schedule)
    codes = {v.code for v in val.violations}
    assert val.feasible is False
    assert {
        "NON_DISCRETE_POWER",
        "OUTSIDE_PRESENCE_WINDOW",
        "MULTI_VEHICLE_STATION",
        "MULTI_STATION_VEHICLE",
        "GRID_IMPORT_LIMIT",
    }.issubset(codes)
