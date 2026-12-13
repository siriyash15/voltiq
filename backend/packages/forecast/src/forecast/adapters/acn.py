"""ACN-Data (Caltech/JPL/Office_01) JSON & ACN-Data-Static CSV.GZ adapter."""

from __future__ import annotations

import csv
import gzip
import io
import json
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from forecast.adapters.base import (
    DatasetProvenance,
    StandardizedDataset,
    StandardizedSession,
    compute_sha256_bytes,
)
from optimizer.contracts import DataSource
from optimizer.domain import ConnectorType

DEFAULT_ACN_SOURCE_URL = "https://github.com/tongxin-li/ACN-Data-Static"


def _parse_acn_timestamp(raw: str) -> datetime:
    cleaned = raw.strip()
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        dt = parsedate_to_datetime(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _infer_power_tier(avg_or_peak_kw: float) -> float:
    if avg_or_peak_kw > 11.0:
        return 22.0
    if avg_or_peak_kw > 7.4:
        return 11.0
    return 7.4


class AcnDataAdapter:
    """Adapter for ACN-Data JSON exports and ACN-Data-Static `.csv.gz` session files."""

    def __init__(self, source_url: str = DEFAULT_ACN_SOURCE_URL) -> None:
        self.source_url = source_url

    def load_file(self, path: Path) -> StandardizedDataset:
        if path.is_dir():
            return self.load_static_csv_dir(path)
        if path.name.endswith(".csv.gz") or path.name.endswith(".csv"):
            session = self.parse_static_csv_bytes(path.read_bytes(), filename=path.name)
            sessions = (session,) if session is not None else ()
            return StandardizedDataset(
                provenance=DatasetProvenance(
                    dataset_name="ACN-Data-Static",
                    source_url=self.source_url,
                    fetched_at=datetime.now(tz=UTC),
                    sha256=compute_sha256_bytes(path.read_bytes()),
                    preprocessing_steps=(
                        "decompress_csv_gz_if_needed",
                        "extract_arrival_departure_and_peak_power",
                        "filter_positive_kwh",
                    ),
                    source=DataSource.REAL,
                ),
                sessions=sessions,
            )
        return self.load_bytes(path.read_bytes())

    def parse_static_csv_bytes(
        self,
        raw_bytes: bytes,
        *,
        filename: str,
    ) -> StandardizedSession | None:
        """Parse a single ACN-Data-Static `.csv` or `.csv.gz` time-series session file."""
        text_bytes = gzip.decompress(raw_bytes) if filename.endswith(".gz") else raw_bytes
        reader = csv.DictReader(io.StringIO(text_bytes.decode("utf-8")))

        first_ts: datetime | None = None
        last_ts: datetime | None = None
        done_ts: datetime | None = None
        max_energy_kwh = 0.0
        max_power_kw = 0.0

        for row in reader:
            ts_raw = row.get("") or next(iter(row.values()), None)
            if not isinstance(ts_raw, str) or not ts_raw.strip():
                continue
            try:
                ts = _parse_acn_timestamp(ts_raw)
            except (TypeError, ValueError):
                continue

            if first_ts is None or ts < first_ts:
                first_ts = ts
            if last_ts is None or ts > last_ts:
                last_ts = ts

            try:
                energy = float(row.get("Energy Delivered (kWh)") or 0.0)
                power = float(row.get("Power (kW)") or 0.0)
            except ValueError:
                energy = 0.0
                power = 0.0

            if energy > max_energy_kwh:
                max_energy_kwh = energy
            if power > max_power_kw:
                max_power_kw = power
            if power > 0.05:
                done_ts = ts

        if first_ts is None or last_ts is None or last_ts <= first_ts or max_energy_kwh <= 0.0:
            return None

        stem = filename.removesuffix(".gz").removesuffix(".csv")
        parts = stem.split("-")
        station_id = "-".join(parts[:3]) if len(parts) >= 3 else stem
        return StandardizedSession(
            session_id=stem,
            station_id=station_id,
            arrival_time=first_ts,
            departure_time=last_ts,
            done_charging_time=done_ts,
            energy_delivered_kwh=round(max_energy_kwh, 4),
            max_power_kw=_infer_power_tier(max_power_kw),
            connector_type=ConnectorType.J1772,
            source=DataSource.REAL,
        )

    def load_static_csv_dir(self, directory: Path) -> StandardizedDataset:
        """Load all `.csv.gz` / `.csv` session files from a local ACN-Data-Static folder."""
        files = sorted(
            [*directory.glob("*.csv.gz"), *directory.glob("*.csv")],
            key=lambda p: p.name,
        )
        sessions: list[StandardizedSession] = []
        skipped = 0
        hasher_input = bytearray()
        for file_path in files:
            raw = file_path.read_bytes()
            hasher_input.extend(raw[:256])
            sess = self.parse_static_csv_bytes(raw, filename=file_path.name)
            if sess is None:
                skipped += 1
            else:
                sessions.append(sess)

        sessions.sort(key=lambda s: s.arrival_time)
        provenance = DatasetProvenance(
            dataset_name="ACN-Data-Static",
            source_url=self.source_url,
            fetched_at=datetime.now(tz=UTC),
            sha256=compute_sha256_bytes(bytes(hasher_input)),
            preprocessing_steps=(
                "scan_static_csv_gz_directory",
                "extract_arrival_departure_and_peak_power",
                "filter_positive_kwh_and_valid_window",
                f"skipped_invalid_files:{skipped}",
                "sort_chronologically",
            ),
            source=DataSource.REAL,
        )
        return StandardizedDataset(provenance=provenance, sessions=tuple(sessions))

    def load_bytes(self, raw_bytes: bytes) -> StandardizedDataset:
        sha256 = compute_sha256_bytes(raw_bytes)
        payload = json.loads(raw_bytes.decode("utf-8"))
        items: list[dict[str, Any]]
        if isinstance(payload, dict) and isinstance(payload.get("_items"), list):
            items = payload["_items"]
        elif isinstance(payload, list):
            items = payload
        else:
            raise ValueError("ACN-Data JSON must be a list or contain an '_items' list")

        sessions: list[StandardizedSession] = []
        skipped = 0

        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                skipped += 1
                continue

            conn_raw = item.get("connectionTime")
            disc_raw = item.get("disconnectTime")
            kwh_raw = item.get("kWhDelivered")
            if not isinstance(conn_raw, str) or not isinstance(disc_raw, str):
                skipped += 1
                continue
            if not isinstance(kwh_raw, (int, float)) or float(kwh_raw) <= 0.0:
                skipped += 1
                continue

            try:
                arrival = _parse_acn_timestamp(conn_raw)
                departure = _parse_acn_timestamp(disc_raw)
            except (TypeError, ValueError):
                skipped += 1
                continue

            if departure <= arrival:
                skipped += 1
                continue

            done_raw = item.get("doneChargingTime")
            done_dt: datetime | None = None
            if isinstance(done_raw, str) and done_raw.strip():
                try:
                    done_dt = _parse_acn_timestamp(done_raw)
                except (TypeError, ValueError):
                    done_dt = None

            station_id = str(item.get("stationID") or item.get("spaceID") or f"ACN-S{idx + 1}")
            session_id = str(item.get("sessionID") or item.get("_id") or f"acn-{idx + 1}")

            active_end = done_dt if (done_dt is not None and done_dt > arrival) else departure
            active_hours = max(0.25, (active_end - arrival).total_seconds() / 3600.0)
            avg_kw = float(kwh_raw) / active_hours

            sessions.append(
                StandardizedSession(
                    session_id=session_id,
                    station_id=station_id,
                    arrival_time=arrival,
                    departure_time=departure,
                    done_charging_time=done_dt,
                    energy_delivered_kwh=round(float(kwh_raw), 4),
                    max_power_kw=_infer_power_tier(avg_kw),
                    connector_type=ConnectorType.J1772,
                    source=DataSource.REAL,
                )
            )

        sessions.sort(key=lambda s: s.arrival_time)
        provenance = DatasetProvenance(
            dataset_name="ACN-Data",
            source_url=self.source_url,
            fetched_at=datetime.now(tz=UTC),
            sha256=sha256,
            preprocessing_steps=(
                "parse_json_items",
                "parse_connection_and_disconnect_utc",
                "filter_positive_kwh_and_valid_window",
                "infer_acn_evse_power_tier",
                f"skipped_invalid_rows:{skipped}",
                "sort_chronologically",
            ),
            source=DataSource.REAL,
        )
        return StandardizedDataset(provenance=provenance, sessions=tuple(sessions))
