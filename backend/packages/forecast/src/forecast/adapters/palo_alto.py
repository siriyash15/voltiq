"""City of Palo Alto EV Charging CSV dataset adapter."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from forecast.adapters.base import (
    DatasetProvenance,
    StandardizedDataset,
    StandardizedSession,
    compute_sha256_bytes,
)
from optimizer.contracts import DataSource
from optimizer.domain import ConnectorType

DEFAULT_PALO_ALTO_URL = "https://data.cityofpaloalto.org/dataviews/257812/electric-vehicle-charging-station-usage-july-2011-dec-2020/"
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")


def _parse_palo_alto_dt(raw: str) -> datetime:
    cleaned = raw.strip()
    for fmt in ("%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=PACIFIC_TZ).astimezone(UTC)
        except ValueError:
            continue
    dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=PACIFIC_TZ).astimezone(UTC)
    return dt.astimezone(UTC)


def _parse_hhmmss_seconds(raw: str) -> float | None:
    parts = raw.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours, mins, secs = int(parts[0]), int(parts[1]), int(parts[2])
        return float(hours * 3600 + mins * 60 + secs)
    except ValueError:
        return None


class PaloAltoAdapter:
    """Adapter for Palo Alto EV charging CSV exports."""

    def __init__(self, source_url: str = DEFAULT_PALO_ALTO_URL) -> None:
        self.source_url = source_url

    def load_file(self, path: Path) -> StandardizedDataset:
        return self.load_bytes(path.read_bytes())

    def load_bytes(self, raw_bytes: bytes) -> StandardizedDataset:
        sha256 = compute_sha256_bytes(raw_bytes)
        text = raw_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))

        sessions: list[StandardizedSession] = []
        skipped = 0

        for idx, row in enumerate(reader):
            start_raw = (row.get("Start Date") or "").strip()
            end_raw = (row.get("End Date") or "").strip()
            energy_raw = (row.get("Energy (kWh)") or "").strip()

            if not start_raw or not end_raw or not energy_raw:
                skipped += 1
                continue

            try:
                energy_kwh = float(energy_raw)
                arrival = _parse_palo_alto_dt(start_raw)
                departure = _parse_palo_alto_dt(end_raw)
            except ValueError:
                skipped += 1
                continue

            if energy_kwh <= 0.0 or departure <= arrival:
                skipped += 1
                continue

            port_type = (row.get("Port Type") or "Level 2").strip().lower()
            plug_type = (row.get("Plug Type") or "").strip().upper()
            max_power_kw = 22.0 if "dc" in port_type or "fast" in port_type else 7.4
            connector = ConnectorType.CCS if "CCS" in plug_type else ConnectorType.J1772

            station_id = (
                (row.get("EVSE ID") or "").strip()
                or (row.get("Station Name") or "").strip()
                or f"PA-S{idx + 1}"
            )
            session_id = (row.get("Plug In Event Id") or "").strip() or f"pa-{idx + 1}"

            charge_secs = _parse_hhmmss_seconds(row.get("Charging Time (hh:mm:ss)") or "")
            done_dt: datetime | None = None
            if charge_secs is not None and charge_secs > 0:
                from datetime import timedelta

                candidate = arrival + timedelta(seconds=charge_secs)
                if candidate <= departure:
                    done_dt = candidate

            sessions.append(
                StandardizedSession(
                    session_id=session_id,
                    station_id=station_id,
                    arrival_time=arrival,
                    departure_time=departure,
                    done_charging_time=done_dt,
                    energy_delivered_kwh=round(energy_kwh, 4),
                    max_power_kw=max_power_kw,
                    connector_type=connector,
                    source=DataSource.REAL,
                )
            )

        sessions.sort(key=lambda s: s.arrival_time)
        provenance = DatasetProvenance(
            dataset_name="PaloAlto-EV",
            source_url=self.source_url,
            fetched_at=datetime.now(tz=UTC),
            sha256=sha256,
            preprocessing_steps=(
                "parse_csv_utf8_sig",
                "convert_pacific_to_utc",
                "filter_positive_kwh_and_valid_window",
                "map_port_type_to_power_kw",
                f"skipped_invalid_rows:{skipped}",
                "sort_chronologically",
            ),
            source=DataSource.REAL,
        )
        return StandardizedDataset(provenance=provenance, sessions=tuple(sessions))
