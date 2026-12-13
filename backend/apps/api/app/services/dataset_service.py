"""Dataset catalog, real snapshot import, and multi-table CSV upload service."""

from __future__ import annotations

import csv
import hashlib
import io
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import status

from app.core.exceptions import AppError
from app.core.schemas import DataSource
from app.models.domain import (
    DatasetCatalogItem,
    DatasetImportRequest,
    DatasetImportResult,
    DatasetUploadRequest,
    StationCreate,
    StationStatus,
    VehicleCreate,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from forecast.adapters import AcnDataAdapter, PaloAltoAdapter, StandardizedDataset
from optimizer.domain import ConnectorType

BACKEND_ROOT = Path(__file__).resolve().parents[4]
RAW_DATA_DIR = BACKEND_ROOT / "data" / "raw"
SYNTHETIC_DATA_DIR = BACKEND_ROOT / "data" / "synthetic"

CATALOG_DEFS: tuple[tuple[str, str, str, DataSource, str, Path], ...] = (
    (
        "acn_office_01",
        "ACN-Data-Static (Office_01)",
        "Real Caltech/ACN corporate office EV charging sessions (Parking_Lot_01).",
        DataSource.REAL,
        "acn_csv_dir",
        RAW_DATA_DIR / "acn_office_01",
    ),
    (
        "palo_alto_ev",
        "City of Palo Alto EV Charging",
        "Real municipal ChargePoint EV charging session logs (2011-2021).",
        DataSource.REAL,
        "palo_alto_csv",
        RAW_DATA_DIR / "palo_alto_ev.csv",
    ),
    (
        "synthetic_small_10ev",
        "Small Office Fleet (10 EVs)",
        "Synthetic 10 EVs, 4 chargers, and 10 shift workers across 2 parking lots.",
        DataSource.SYNTHETIC,
        "fleet_multi_csv",
        SYNTHETIC_DATA_DIR / "corporate_small_10ev.csv",
    ),
    (
        "synthetic_medium_30ev",
        "Medium Corporate Campus (30 EVs)",
        "Synthetic 30 EVs, 8 chargers, and 30 shift workers across 3 parking lots.",
        DataSource.SYNTHETIC,
        "fleet_multi_csv",
        SYNTHETIC_DATA_DIR / "corporate_medium_30ev.csv",
    ),
    (
        "synthetic_large_50ev",
        "Large Enterprise Fleet (50 EVs)",
        "Synthetic 50 EVs, 14 chargers, and 50 shift workers across 4 parking lots.",
        DataSource.SYNTHETIC,
        "fleet_multi_csv",
        SYNTHETIC_DATA_DIR / "corporate_large_50ev.csv",
    ),
)

_CONNECTOR_MAP: dict[str, ConnectorType] = {c.value.lower(): c for c in ConnectorType}
_STATUS_MAP: dict[str, StationStatus] = {
    "available": StationStatus.AVAILABLE,
    "occupied": StationStatus.OCCUPIED,
    "charging": StationStatus.CHARGING,
    "offline": StationStatus.OFFLINE,
    "fault": StationStatus.FAULT,
    "faulted": StationStatus.FAULT,
}
_SOURCE_MAP: dict[str, DataSource] = {s.value.lower(): s for s in DataSource}


def list_dataset_catalog() -> list[DatasetCatalogItem]:
    items: list[DatasetCatalogItem] = []
    for key, name, desc, source, fmt, path in CATALOG_DEFS:
        has_data = (
            any(path.iterdir())
            if path.is_dir()
            else (path.exists() and path.stat().st_size > 0)
        )
        available = path.exists() and has_data
        items.append(
            DatasetCatalogItem(
                dataset_key=key,
                name=name,
                description=desc,
                available=available,
                source=source,
                format=fmt,
            )
        )
    return items


def _parse_connector(raw: str) -> ConnectorType:
    key = raw.strip().lower()
    if key not in _CONNECTOR_MAP:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_CONNECTOR_TYPE",
            message=(
                f"Unsupported connectorType '{raw}'. Expected Type2, CCS, CCS2, J1772, or NACS."
            ),
        )
    return _CONNECTOR_MAP[key]


def _parse_station_status(raw: str) -> StationStatus:
    key = raw.strip().lower()
    if not key:
        return StationStatus.AVAILABLE
    if key not in _STATUS_MAP:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_STATION_STATUS",
            message=f"Unsupported charger status '{raw}'.",
        )
    return _STATUS_MAP[key]


def _parse_data_source(raw: str | None) -> DataSource:
    if not raw or not raw.strip():
        return DataSource.SYNTHETIC
    key = raw.strip().lower()
    if key not in _SOURCE_MAP:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_DATA_SOURCE",
            message=f"Unsupported source '{raw}'. Must be real, simulated, or synthetic.",
        )
    return _SOURCE_MAP[key]


def _detect_section(header_cells: list[str]) -> str | None:
    cols = {c.strip() for c in header_cells if c.strip()}
    if {"vehicleId", "batteryKwh", "arrivalSlot", "deadlineSlot"}.issubset(cols):
        return "vehicles"
    if {"chargerId", "stationId", "maxKw"}.issubset(cols):
        return "chargers"
    if {"workerId", "workerName", "email"}.issubset(cols):
        return "workers"
    return None


def _read_csv_sections(text: str) -> dict[str, list[dict[str, str]]]:
    sections: dict[str, list[dict[str, str]]] = {
        "vehicles": [],
        "chargers": [],
        "workers": [],
    }
    cleaned = text.lstrip("\ufeff")
    if not cleaned.strip():
        return sections

    reader = csv.reader(io.StringIO(cleaned))
    current_section: str | None = None
    current_headers: list[str] = []

    for row in reader:
        if not row or all(not cell.strip() for cell in row):
            continue
        detected = _detect_section(row)
        if detected is not None:
            current_section = detected
            current_headers = [cell.strip() for cell in row]
            continue
        if current_section is None:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="UNRECOGNIZED_CSV_HEADER",
                message=(
                    "CSV must start with vehicleId,..., chargerId,..., or workerId,... headers"
                ),
            )
        record = {
            current_headers[i]: row[i].strip() if i < len(row) else ""
            for i in range(len(current_headers))
        }
        sections[current_section].append(record)

    return sections


def _import_fleet_csv_dataset(
    repo: OrgFirestoreRepository,
    org_id: str,
    *,
    dataset_name: str,
    combined_content: str,
    vehicles_content: str | None = None,
    chargers_content: str | None = None,
    workers_content: str | None = None,
    max_vehicles: int | None = None,
    replace_existing_vehicles: bool = False,
) -> DatasetImportResult:
    all_parts = [combined_content]
    parsed_vehicles: list[dict[str, str]] = []
    parsed_chargers: list[dict[str, str]] = []
    parsed_workers: list[dict[str, str]] = []

    if combined_content.strip():
        sec = _read_csv_sections(combined_content)
        parsed_vehicles.extend(sec["vehicles"])
        parsed_chargers.extend(sec["chargers"])
        parsed_workers.extend(sec["workers"])

    for label, part in (
        ("vehicles", vehicles_content),
        ("chargers", chargers_content),
        ("workers", workers_content),
    ):
        if part and part.strip():
            all_parts.append(part)
            sec = _read_csv_sections(part)
            parsed_vehicles.extend(sec["vehicles"])
            parsed_chargers.extend(sec["chargers"])
            parsed_workers.extend(sec["workers"])
            if label == "vehicles" and not sec["vehicles"]:
                raise AppError(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    code="MISSING_VEHICLE_ROWS",
                    message="Vehicles CSV did not contain a valid vehicleId header or rows",
                )
            if label == "chargers" and not sec["chargers"]:
                raise AppError(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    code="MISSING_CHARGER_ROWS",
                    message="Chargers CSV did not contain a valid chargerId header or rows",
                )
            if label == "workers" and not sec["workers"]:
                raise AppError(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    code="MISSING_WORKER_ROWS",
                    message="Workers CSV did not contain a valid workerId header or rows",
                )

    if not parsed_vehicles and not parsed_chargers and not parsed_workers:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="EMPTY_DATASET",
            message="CSV payload contained zero vehicle, charger, or worker rows",
        )

    if max_vehicles is not None and len(parsed_vehicles) > max_vehicles:
        parsed_vehicles = parsed_vehicles[:max_vehicles]

    if replace_existing_vehicles:
        for existing_v in repo.list_vehicles(org_id):
            repo.delete_vehicle(org_id, existing_v.vehicle_id)
        if parsed_chargers:
            for existing_s in repo.list_stations(org_id):
                repo.delete_station(org_id, existing_s.station_id)
        if parsed_workers:
            for existing_e in repo.list_employees(org_id):
                if existing_e.source is not None:
                    repo.delete_employee(org_id, existing_e.employee_id)

    sources_seen: set[DataSource] = set()
    stations_created = 0
    for row in parsed_chargers:
        sid = row["stationId"] or row["chargerId"]
        cid = row["chargerId"] or sid
        src = _parse_data_source(row.get("source"))
        sources_seen.add(src)
        voltage_raw = row.get("voltageV", "")
        current_raw = row.get("maxCurrentA", "")
        _, created = repo.upsert_station(
            org_id,
            StationCreate(
                station_id=sid,
                charger_id=cid,
                label=f"{cid} ({row.get('lot') or 'Lot-A'})",
                lot=row.get("lot") or "Lot-A",
                max_kw=float(row["maxKw"]),
                connector_type=_parse_connector(row["connectorType"]),
                voltage_v=float(voltage_raw) if voltage_raw else None,
                max_current_a=float(current_raw) if current_raw else None,
                status=_parse_station_status(row.get("status", "available")),
                source=src,
            ),
        )
        if created:
            stations_created += 1

    worker_by_id = {
        row["workerId"]: row
        for row in parsed_workers
        if row.get("workerId")
    }
    vehicles_created = 0
    for idx, row in enumerate(parsed_vehicles):
        vid = row["vehicleId"]
        wrk_id = row.get("workerId") or None
        src = _parse_data_source(row.get("source"))
        sources_seen.add(src)
        worker_meta = worker_by_id.get(wrk_id) if wrk_id else None
        if worker_meta and worker_meta.get("workerName"):
            dept = worker_meta.get("department")
            label = (
                f"{worker_meta['workerName']} ({dept} EV)"
                if dept
                else f"{worker_meta['workerName']} EV"
            )
        elif wrk_id:
            label = f"Driver {wrk_id} EV"
        else:
            label = f"Fleet Vehicle #{idx + 1}"
        repo.create_vehicle(
            org_id,
            vid,
            VehicleCreate(
                label=label,
                owner_employee_id=wrk_id,
                battery_kwh=float(row["batteryKwh"]),
                max_charge_kw=float(row["maxChargeKw"]),
                connector_type=_parse_connector(row["connectorType"]),
                default_arrival_soc=float(row["arrivalSoc"]),
                default_target_soc=float(row["targetSoc"]),
                arrival_slot=int(row["arrivalSlot"]),
                deadline_slot=int(row["deadlineSlot"]),
                source=src,
            ),
        )
        vehicles_created += 1

    employees_created = 0
    now = datetime.now(tz=UTC)
    for row in parsed_workers:
        wrk_id = row["workerId"]
        src = _parse_data_source(row.get("source"))
        sources_seen.add(src)
        repo.create_employee(
            org_id,
            {
                "employeeId": wrk_id,
                "uid": wrk_id,
                "email": row["email"],
                "displayName": row["workerName"],
                "department": row.get("department") or "Operations",
                "role": "employee",
                "active": True,
                "workShiftStart": row.get("workShiftStart") or None,
                "workShiftEnd": row.get("workShiftEnd") or None,
                "preferredDeparture": row.get("preferredDeparture") or None,
                "vehicleId": row.get("vehicleId") or None,
                "source": src.value,
                "createdAt": now,
            },
        )
        employees_created += 1

    sha256 = hashlib.sha256("\n".join(all_parts).encode("utf-8")).hexdigest()
    dominant_source = next(iter(sources_seen)) if len(sources_seen) == 1 else DataSource.SYNTHETIC
    steps = [
        "parse_fleet_multi_csv_sections",
        f"vehicles:{len(parsed_vehicles)}",
        f"chargers:{len(parsed_chargers)}",
        f"workers:{len(parsed_workers)}",
    ]

    return DatasetImportResult(
        dataset_name=dataset_name,
        source=dominant_source,
        sha256=sha256,
        target_date=datetime.now(tz=UTC).date().isoformat(),
        sessions_parsed=len(parsed_vehicles) + len(parsed_chargers) + len(parsed_workers),
        stations_created=stations_created,
        vehicles_created=vehicles_created,
        employees_created=employees_created,
        preprocessing_steps=steps,
    )


def _import_standardized_dataset(
    repo: OrgFirestoreRepository,
    org_id: str,
    dataset: StandardizedDataset,
    *,
    max_vehicles: int,
    target_date: str | None,
    replace_existing_vehicles: bool,
    group_by_time_of_day: bool = False,
) -> DatasetImportResult:
    if not dataset.sessions:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="EMPTY_DATASET",
            message="Dataset contained zero valid positive-energy EV sessions",
        )

    steps = list(dataset.provenance.preprocessing_steps)
    if target_date:
        try:
            chosen_date = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="INVALID_TARGET_DATE",
                message="targetDate must use YYYY-MM-DD format",
            ) from exc
        selected = [
            s for s in dataset.sessions if s.arrival_time.date() == chosen_date
        ][:max_vehicles]
        chosen_date_str = target_date
    elif group_by_time_of_day:
        selected = list(dataset.sessions[:max_vehicles])
        chosen_date_str = selected[0].arrival_time.date().isoformat()
        steps.append("align_sessions_by_time_of_day_to_horizon")
    else:
        day_counts = Counter(s.arrival_time.date() for s in dataset.sessions)
        chosen_date = max(day_counts, key=lambda d: day_counts[d])
        selected = [
            s for s in dataset.sessions if s.arrival_time.date() == chosen_date
        ][:max_vehicles]
        chosen_date_str = chosen_date.isoformat()
        steps.append(f"select_peak_day:{chosen_date_str}")

    if not selected:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="NO_SESSIONS_ON_DATE",
            message=f"No valid EV sessions found for date {chosen_date_str}",
        )

    if replace_existing_vehicles:
        for existing_v in repo.list_vehicles(org_id):
            repo.delete_vehicle(org_id, existing_v.vehicle_id)

    src_enum = DataSource(dataset.provenance.source.value)
    existing_stations = {s.station_id for s in repo.list_stations(org_id)}
    stations_created = 0
    for idx, sess in enumerate(selected):
        clean_sid = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in sess.station_id
        )[:32]
        if not clean_sid:
            clean_sid = f"DS-ST-{idx + 1}"
        if clean_sid not in existing_stations:
            repo.create_station(
                org_id,
                StationCreate(
                    station_id=clean_sid,
                    label=f"{dataset.provenance.dataset_name} {clean_sid}",
                    lot="Imported-Dataset",
                    max_kw=max(7.4, sess.max_power_kw),
                    connector_type=sess.connector_type,
                    source=src_enum,
                ),
            )
            existing_stations.add(clean_sid)
            stations_created += 1

    avg_hour = sum(s.arrival_time.hour for s in selected) / len(selected)
    horizon_hour = 15 if avg_hour >= 13.0 else 8

    vehicles_created = 0
    for idx, sess in enumerate(selected):
        day_base = sess.arrival_time.replace(
            hour=horizon_hour,
            minute=0,
            second=0,
            microsecond=0,
        )
        if sess.arrival_time < day_base and horizon_hour >= 13:
            day_base = day_base - timedelta(days=1)

        arr_min = (sess.arrival_time - day_base).total_seconds() / 60.0
        dep_min = (sess.departure_time - day_base).total_seconds() / 60.0
        arr_slot = max(0, min(36, int(arr_min // 15)))
        dep_slot = max(arr_slot + 2, min(40, int((dep_min + 14.9) // 15)))

        max_possible_kwh = (dep_slot - arr_slot) * 0.25 * max(7.4, sess.max_power_kw)
        energy_kwh = min(sess.energy_delivered_kwh, max(3.0, max_possible_kwh * 0.85))
        battery_kwh = max(55.0, round(energy_kwh / 0.65, 1))
        arrival_soc = 0.25
        target_soc = round(min(0.95, arrival_soc + energy_kwh / battery_kwh), 3)
        if target_soc <= arrival_soc:
            target_soc = round(min(0.95, arrival_soc + 0.08), 3)

        short_tag = dataset.provenance.dataset_name.split("-")[0]
        veh_id = f"{short_tag.lower()}-ev-{idx + 1:02d}"
        clean_sid = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in sess.station_id
        )[:20]

        repo.create_vehicle(
            org_id,
            veh_id,
            VehicleCreate(
                label=f"{short_tag} Driver #{idx + 1} · {clean_sid}",
                battery_kwh=battery_kwh,
                max_charge_kw=max(7.4, sess.max_power_kw),
                connector_type=ConnectorType(sess.connector_type.value),
                default_arrival_soc=arrival_soc,
                default_target_soc=target_soc,
                arrival_slot=arr_slot,
                deadline_slot=dep_slot,
                source=src_enum,
            ),
        )
        vehicles_created += 1

    return DatasetImportResult(
        dataset_name=dataset.provenance.dataset_name,
        source=src_enum,
        sha256=dataset.provenance.sha256,
        target_date=chosen_date_str,
        sessions_parsed=len(dataset.sessions),
        stations_created=stations_created,
        vehicles_created=vehicles_created,
        employees_created=0,
        preprocessing_steps=steps,
    )


def import_catalog_dataset(
    repo: OrgFirestoreRepository,
    org_id: str,
    body: DatasetImportRequest,
) -> DatasetImportResult:
    match = next((item for item in CATALOG_DEFS if item[0] == body.dataset_key), None)
    if match is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="UNKNOWN_DATASET_KEY",
            message=f"Unknown datasetKey: {body.dataset_key}",
        )
    key, name, _desc, _source, fmt, path = match
    if not path.exists():
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DATASET_SNAPSHOT_MISSING",
            message=f"Snapshot for {key} is not downloaded at {path}",
        )

    if fmt == "fleet_multi_csv":
        return _import_fleet_csv_dataset(
            repo,
            org_id,
            dataset_name=name,
            combined_content=path.read_text(encoding="utf-8"),
            max_vehicles=body.max_vehicles,
            replace_existing_vehicles=body.replace_existing_vehicles,
        )

    effective_max = body.max_vehicles if body.max_vehicles is not None else 8
    if key == "acn_office_01":
        ds = AcnDataAdapter().load_static_csv_dir(path)
        return _import_standardized_dataset(
            repo,
            org_id,
            ds,
            max_vehicles=effective_max,
            target_date=body.target_date,
            replace_existing_vehicles=body.replace_existing_vehicles,
            group_by_time_of_day=(body.target_date is None),
        )

    ds = PaloAltoAdapter().load_file(path)
    return _import_standardized_dataset(
        repo,
        org_id,
        ds,
        max_vehicles=effective_max,
        target_date=body.target_date,
        replace_existing_vehicles=body.replace_existing_vehicles,
    )


def import_uploaded_dataset(
    repo: OrgFirestoreRepository,
    org_id: str,
    body: DatasetUploadRequest,
) -> DatasetImportResult:
    if body.format == "fleet_multi_csv":
        return _import_fleet_csv_dataset(
            repo,
            org_id,
            dataset_name=body.filename,
            combined_content=body.content,
            vehicles_content=body.vehicles_content,
            chargers_content=body.chargers_content,
            workers_content=body.workers_content,
            max_vehicles=body.max_vehicles,
            replace_existing_vehicles=body.replace_existing_vehicles,
        )

    raw_bytes = body.content.encode("utf-8")
    try:
        ds = (
            AcnDataAdapter().load_bytes(raw_bytes)
            if body.format == "acn_json"
            else PaloAltoAdapter().load_bytes(raw_bytes)
        )
    except Exception as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="DATASET_PARSE_ERROR",
            message=f"Failed to parse uploaded {body.format} file '{body.filename}': {exc}",
        ) from exc

    return _import_standardized_dataset(
        repo,
        org_id,
        ds,
        max_vehicles=body.max_vehicles if body.max_vehicles is not None else 8,
        target_date=body.target_date,
        replace_existing_vehicles=body.replace_existing_vehicles,
    )
