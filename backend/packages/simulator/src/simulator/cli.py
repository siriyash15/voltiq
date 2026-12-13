"""CLI runner for the VoltIQ ESP32 EVSE telemetry simulator."""

from __future__ import annotations

import argparse
import os
import time

import httpx

from simulator.esp32 import Esp32ChargerSimulator, Esp32DeviceConfig


def run_simulation(
    *,
    api_url: str,
    config: Esp32DeviceConfig,
    steps: int,
    interval_seconds: float,
    step_energy_seconds: float,
    inject_fault_at: int | None = None,
) -> list[int]:
    """Run finite or continuous telemetry posting; returns HTTP status codes for finite runs."""
    sim = Esp32ChargerSimulator(config)
    sim.plug_in(target_kw=min(config.max_kw, 7.4))
    statuses: list[int] = []

    step = 0
    with httpx.Client(timeout=10.0) as client:
        while steps <= 0 or step < steps:
            step += 1
            if inject_fault_at is not None and step == inject_fault_at:
                sim.inject_fault()
            elif inject_fault_at is not None and step == inject_fault_at + 1:
                sim.clear_fault()
                sim.plug_in(target_kw=min(config.max_kw, 11.0))

            packet = sim.next_packet(step_seconds=step_energy_seconds)
            resp = sim.post_packet(client, api_url, packet)
            statuses.append(resp.status_code)
            print(
                f"[ESP32 {config.station_id}] seq={packet.sequence_id} "
                f"status={packet.status} P={packet.power_kw:.2f}kW "
                f"E={packet.energy_kwh:.4f}kWh -> HTTP {resp.status_code}"
            )
            resp.raise_for_status()
            if (steps <= 0 or step < steps) and interval_seconds > 0:
                time.sleep(interval_seconds)

    return statuses


def main() -> None:
    parser = argparse.ArgumentParser(description="VoltIQ ESP32 EVSE Telemetry Simulator")
    parser.add_argument("--api-url", default=os.environ.get("VOLTIQ_API_URL", "http://localhost:8000"))
    parser.add_argument("--org-id", default=os.environ.get("VOLTIQ_ORG_ID", ""))
    parser.add_argument("--station-id", default=os.environ.get("VOLTIQ_STATION_ID", "ST-01"))
    parser.add_argument("--device-id", default=os.environ.get("VOLTIQ_DEVICE_ID", ""))
    parser.add_argument("--device-key", default=os.environ.get("VOLTIQ_DEVICE_KEY", ""))
    parser.add_argument("--max-kw", type=float, default=11.0)
    parser.add_argument("--start-seq", type=int, default=1)
    parser.add_argument("--steps", type=int, default=5, help="0 for infinite loop")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--step-energy-seconds", type=float, default=60.0)
    parser.add_argument("--inject-fault-at", type=int, default=None)
    args = parser.parse_args()

    if not args.org_id or not args.device_key:
        raise SystemExit("Both --org-id and --device-key (or env vars) are required.")

    cfg = Esp32DeviceConfig(
        org_id=args.org_id,
        station_id=args.station_id,
        device_id=args.device_id or args.station_id,
        device_key=args.device_key,
        max_kw=args.max_kw,
        start_sequence_id=args.start_seq,
    )
    run_simulation(
        api_url=args.api_url,
        config=cfg,
        steps=args.steps,
        interval_seconds=args.interval,
        step_energy_seconds=args.step_energy_seconds,
        inject_fault_at=args.inject_fault_at,
    )


if __name__ == "__main__":
    main()
