"""ESP32 EVSE hardware telemetry simulator posting real packets to VoltIQ API."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

ChargerStatus = Literal["AVAILABLE", "OCCUPIED", "CHARGING", "OFFLINE", "FAULT"]


class TelemetryPacket(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    station_id: str
    sequence_id: int
    voltage_v: float
    current_a: float
    power_kw: float
    energy_kwh: float
    status: ChargerStatus
    vehicle_connected: bool
    timestamp: datetime
    source: Literal["simulated"] = "simulated"


@dataclass
class Esp32DeviceConfig:
    org_id: str
    station_id: str
    device_id: str
    device_key: str
    max_kw: float = 11.0
    nominal_voltage_v: float = 230.0
    start_sequence_id: int = 1
    seed: int = 42


class Esp32ChargerSimulator:
    """Stateful physical simulator mimicking an ESP32-controlled EVSE."""

    def __init__(self, config: Esp32DeviceConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._seq = max(1, config.start_sequence_id)
        self._energy_kwh = 0.0
        self._vehicle_connected = False
        self._charging = False
        self._faulted = False
        self._target_kw = 0.0

    @property
    def sequence_id(self) -> int:
        return self._seq

    @property
    def energy_kwh(self) -> float:
        return self._energy_kwh

    def plug_in(self, target_kw: float | None = None) -> None:
        self._vehicle_connected = True
        self._faulted = False
        desired = target_kw if target_kw is not None else min(self.config.max_kw, 7.4)
        self._target_kw = max(0.0, min(self.config.max_kw, desired))
        self._charging = self._target_kw > 0.1

    def unplug(self) -> None:
        self._vehicle_connected = False
        self._charging = False
        self._target_kw = 0.0

    def inject_fault(self) -> None:
        self._faulted = True
        self._charging = False
        self._target_kw = 0.0

    def clear_fault(self) -> None:
        self._faulted = False

    def next_packet(
        self,
        *,
        step_seconds: float = 15.0,
        now: datetime | None = None,
    ) -> TelemetryPacket:
        """Advance physical EVSE state by `step_seconds` and emit the next packet."""
        ts = now or datetime.now(tz=UTC)
        voltage = round(self.config.nominal_voltage_v + self._rng.uniform(-1.5, 1.5), 2)

        if self._faulted:
            status: ChargerStatus = "FAULT"
            current_a = 0.0
            power_kw = 0.0
        elif self._vehicle_connected and self._charging and self._target_kw > 0.1:
            status = "CHARGING"
            jitter = 1.0 + self._rng.uniform(-0.02, 0.02)
            target_w = min(self.config.max_kw, self._target_kw) * 1000.0 * jitter
            current_a = round(target_w / max(voltage, 1.0), 2)
            power_kw = round((voltage * current_a) / 1000.0, 3)
            self._energy_kwh = round(
                self._energy_kwh + power_kw * (max(0.0, step_seconds) / 3600.0),
                5,
            )
        elif self._vehicle_connected:
            status = "OCCUPIED"
            current_a = 0.0
            power_kw = 0.0
        else:
            status = "AVAILABLE"
            current_a = 0.0
            power_kw = 0.0

        # Ensure finite non-negative physical numbers
        if not (math.isfinite(power_kw) and power_kw >= 0.0):
            power_kw = 0.0

        packet = TelemetryPacket(
            station_id=self.config.station_id,
            sequence_id=self._seq,
            voltage_v=voltage,
            current_a=current_a,
            power_kw=power_kw,
            energy_kwh=self._energy_kwh,
            status=status,
            vehicle_connected=self._vehicle_connected,
            timestamp=ts,
            source="simulated",
        )
        self._seq += 1
        return packet

    def post_packet(
        self,
        client: httpx.Client,
        api_base_url: str,
        packet: TelemetryPacket,
    ) -> httpx.Response:
        url = f"{api_base_url.rstrip('/')}/api/v1/telemetry/ingest"
        headers = {
            "X-Org-Id": self.config.org_id,
            "X-Device-Id": self.config.device_id,
            "X-Device-Key": self.config.device_key,
        }
        return client.post(
            url,
            headers=headers,
            json=packet.model_dump(mode="json", by_alias=True),
            timeout=10.0,
        )
