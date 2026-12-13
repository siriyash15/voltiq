"""Unit tests for ESP32 EVSE hardware telemetry simulator."""

from __future__ import annotations

import pytest

from simulator import Esp32ChargerSimulator, Esp32DeviceConfig


def test_esp32_simulator_physics_sequence_and_fault_injection() -> None:
    cfg = Esp32DeviceConfig(
        org_id="org_demo",
        station_id="ST-01",
        device_id="ST-01",
        device_key="vqdev_test",
        max_kw=22.0,
        start_sequence_id=10,
        seed=7,
    )
    sim = Esp32ChargerSimulator(cfg)

    # Initially unplugged -> AVAILABLE, 0 power
    p1 = sim.next_packet(step_seconds=60.0)
    assert p1.sequence_id == 10
    assert p1.status == "AVAILABLE"
    assert p1.vehicle_connected is False
    assert p1.power_kw == 0.0
    assert p1.energy_kwh == 0.0
    assert p1.source == "simulated"

    # Plug in -> CHARGING, positive current & power, cumulative energy increases
    sim.plug_in(target_kw=11.0)
    p2 = sim.next_packet(step_seconds=900.0)  # 15 minutes
    assert p2.sequence_id == 11
    assert p2.status == "CHARGING"
    assert p2.vehicle_connected is True
    assert 10.5 <= p2.power_kw <= 11.5
    assert p2.current_a > 40.0
    assert p2.energy_kwh == pytest.approx(p2.power_kw * 0.25, rel=1e-3)

    # Fault injection -> FAULT, 0 power, cumulative energy preserved
    sim.inject_fault()
    p3 = sim.next_packet(step_seconds=60.0)
    assert p3.sequence_id == 12
    assert p3.status == "FAULT"
    assert p3.power_kw == 0.0
    assert p3.energy_kwh == p2.energy_kwh
