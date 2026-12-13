"""Unit tests for dataset catalog, multi-table CSV parsing, import mapping, and OpenAPI schema."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.main import create_app
from app.models.domain import (
    DatasetImportRequest,
    DatasetUploadRequest,
    EmployeeRecord,
    StationCreate,
    StationRecord,
    VehicleCreate,
    VehicleRecord,
)
from app.services.dataset_service import (
    import_catalog_dataset,
    import_uploaded_dataset,
    list_dataset_catalog,
)


class _InMemoryFleetRepo:
    def __init__(self) -> None:
        self.vehicles: dict[str, VehicleRecord] = {}
        self.stations: dict[str, StationRecord] = {}
        self.employees: dict[str, EmployeeRecord] = {}

    def list_vehicles(self, _org_id: str) -> list[VehicleRecord]:
        return list(self.vehicles.values())

    def delete_vehicle(self, _org_id: str, vehicle_id: str) -> None:
        self.vehicles.pop(vehicle_id, None)

    def create_vehicle(self, _org_id: str, vehicle_id: str, body: VehicleCreate) -> VehicleRecord:
        rec = VehicleRecord(
            vehicle_id=vehicle_id,
            label=body.label,
            owner_employee_id=body.owner_employee_id,
            battery_kwh=body.battery_kwh,
            max_charge_kw=body.max_charge_kw,
            connector_type=body.connector_type,
            default_arrival_soc=body.default_arrival_soc,
            default_target_soc=body.default_target_soc,
            arrival_slot=body.arrival_slot,
            deadline_slot=body.deadline_slot,
            source=body.source,
            created_at=datetime.now(tz=UTC),
        )
        self.vehicles[vehicle_id] = rec
        return rec

    def list_stations(self, _org_id: str) -> list[StationRecord]:
        return list(self.stations.values())

    def delete_station(self, _org_id: str, station_id: str) -> None:
        self.stations.pop(station_id, None)

    def upsert_station(self, _org_id: str, body: StationCreate) -> tuple[StationRecord, bool]:
        created = body.station_id not in self.stations
        rec = StationRecord(
            station_id=body.station_id,
            charger_id=body.charger_id or body.station_id,
            label=body.label,
            lot=body.lot,
            max_kw=body.max_kw,
            connector_type=body.connector_type,
            voltage_v=body.voltage_v,
            max_current_a=body.max_current_a,
            status=body.status,
            source=body.source,
            created_at=datetime.now(tz=UTC),
        )
        self.stations[body.station_id] = rec
        return rec, created

    def list_employees(self, _org_id: str) -> list[EmployeeRecord]:
        return list(self.employees.values())

    def delete_employee(self, _org_id: str, employee_id: str) -> None:
        self.employees.pop(employee_id, None)

    def create_employee(self, _org_id: str, payload: dict[str, Any]) -> EmployeeRecord:
        rec = EmployeeRecord.model_validate(payload)
        self.employees[rec.employee_id] = rec
        return rec


def test_dataset_catalog_honestly_reports_real_and_synthetic_sources() -> None:
    items = list_dataset_catalog()
    keys = {item.dataset_key: item for item in items}
    assert keys["acn_office_01"].source.value == "real"
    assert keys["palo_alto_ev"].source.value == "real"
    for syn_key in ("synthetic_small_10ev", "synthetic_medium_30ev", "synthetic_large_50ev"):
        assert syn_key in keys
        assert keys[syn_key].source.value == "synthetic"
        assert keys[syn_key].available is True


def test_import_three_synthetic_catalog_scenarios() -> None:
    expected = {
        "synthetic_small_10ev": (10, 4, 10),
        "synthetic_medium_30ev": (30, 8, 30),
        "synthetic_large_50ev": (50, 14, 50),
    }
    for key, (exp_v, exp_s, exp_e) in expected.items():
        repo = _InMemoryFleetRepo()
        res = import_catalog_dataset(
            repo,  # type: ignore[arg-type]
            "org_test",
            DatasetImportRequest(dataset_key=key, replace_existing_vehicles=True),
        )
        assert res.source.value == "synthetic"
        assert res.vehicles_created == exp_v
        assert res.stations_created == exp_s
        assert res.employees_created == exp_e
        assert len(repo.vehicles) == exp_v
        assert len(repo.stations) == exp_s
        assert len(repo.employees) == exp_e

    # Verify medium scenario preserves exact user-specified CCS2/voltage/shift metadata
    med_repo = _InMemoryFleetRepo()
    import_catalog_dataset(
        med_repo,  # type: ignore[arg-type]
        "org_test",
        DatasetImportRequest(dataset_key="synthetic_medium_30ev"),
    )
    assert med_repo.vehicles["VEH003"].connector_type.value == "CCS2"
    assert med_repo.vehicles["VEH003"].label == "Employee 03 (HR EV)"
    assert med_repo.stations["CHG003"].voltage_v == 400.0
    assert med_repo.stations["CHG003"].max_current_a == 55.0
    assert med_repo.employees["WRK003"].preferred_departure == "17:00"
    assert med_repo.employees["WRK003"].vehicle_id == "VEH003"


def test_upload_separate_three_csv_files() -> None:
    repo = _InMemoryFleetRepo()
    vehicles_csv = (
        "vehicleId,workerId,batteryKwh,arrivalSoc,targetSoc,arrivalSlot,deadlineSlot,"
        "maxChargeKw,connectorType,source\n"
        "VEH101,WRK101,65,0.3,0.85,2,26,11.0,CCS2,synthetic\n"
    )
    chargers_csv = (
        "chargerId,stationId,lot,connectorType,maxKw,status,voltageV,maxCurrentA,source\n"
        "CHG101,CHG101,Lot-Z,CCS2,22.0,available,400,55.0,synthetic\n"
    )
    workers_csv = (
        "workerId,workerName,department,email,workShiftStart,workShiftEnd,"
        "preferredDeparture,vehicleId,source\n"
        "WRK101,Alex Mercer,Engineering,alex@example.com,09:00,18:00,17:00,VEH101,synthetic\n"
    )
    res = import_uploaded_dataset(
        repo,  # type: ignore[arg-type]
        "org_test",
        DatasetUploadRequest(
            filename="split-fleet-bundle",
            format="fleet_multi_csv",
            vehicles_content=vehicles_csv,
            chargers_content=chargers_csv,
            workers_content=workers_csv,
        ),
    )
    assert res.vehicles_created == 1
    assert res.stations_created == 1
    assert res.employees_created == 1
    assert repo.stations["CHG101"].lot == "Lot-Z"
    assert repo.employees["WRK101"].display_name == "Alex Mercer"


def test_openapi_exposes_dataset_routes() -> None:
    schema = create_app().openapi()
    paths = schema["paths"]
    assert "/api/v1/datasets/catalog" in paths
    assert "/api/v1/datasets/import" in paths
    assert "/api/v1/datasets/upload" in paths
    props = schema["components"]["schemas"]["DatasetImportResult"]["properties"]
    assert "vehiclesCreated" in props
    assert "stationsCreated" in props
    assert "employeesCreated" in props
    assert "sha256" in props
