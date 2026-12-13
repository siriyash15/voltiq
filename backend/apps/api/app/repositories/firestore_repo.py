"""Org-scoped Firestore repository using native Timestamps and deterministic time-series IDs."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from google.cloud import firestore
from google.cloud.firestore import Client as FirestoreClient

from app.core.exceptions import AppError
from app.core.schemas import DataSource
from app.models.domain import (
    ALLOWED_SESSION_TRANSITIONS,
    DashboardAnalyticsPayload,
    DeviceProvisionPayload,
    EmployeeRecord,
    ExplanationRecord,
    ForecastRecord,
    NotificationRecord,
    NotificationSeverity,
    ObjectiveWeightsSchema,
    OptimizationRunRecord,
    OptimizationRunStatus,
    SessionCreate,
    SessionRecord,
    SessionStatus,
    SessionTransitionRequest,
    SiteSettingsRecord,
    SiteSettingsUpdate,
    SolverExecutionStatus,
    SolverTrendPoint,
    StationCreate,
    StationRecord,
    StationStatus,
    StationUpdate,
    TelemetryIngestRequest,
    TelemetryRecord,
    VehicleCreate,
    VehicleRecord,
    VehicleUpdate,
)


def hash_device_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def default_site_settings(now: datetime | None = None) -> dict[str, Any]:
    ts = now or datetime.now(tz=UTC)
    return {
        "siteName": "Corporate HQ Lot A",
        "gridImportLimitKw": 80.0,
        "solarRatedKwp": 45.0,
        "latitude": 34.1377,
        "longitude": -118.1253,
        "touPeriods": [
            {"startHour": 0, "endHour": 8, "ratePerKwh": 0.14, "label": "off-peak"},
            {"startHour": 8, "endHour": 12, "ratePerKwh": 0.21, "label": "mid-peak"},
            {"startHour": 12, "endHour": 16, "ratePerKwh": 0.18, "label": "solar-super-off-peak"},
            {"startHour": 16, "endHour": 21, "ratePerKwh": 0.38, "label": "on-peak"},
            {"startHour": 21, "endHour": 24, "ratePerKwh": 0.16, "label": "off-peak"},
        ],
        "defaultWeights": ObjectiveWeightsSchema().model_dump(by_alias=True),
        "updatedAt": ts,
    }


class OrgFirestoreRepository:
    """Firestore data access strictly scoped to a verified orgId."""

    def __init__(self, db: FirestoreClient) -> None:
        self.db = db

    def _org_ref(self, org_id: str) -> Any:
        return self.db.collection("orgs").document(org_id)

    def _col(self, org_id: str, name: str) -> Any:
        return self._org_ref(org_id).collection(name)

    # --- Onboarding ---

    def initialize_org(
        self,
        *,
        org_id: str,
        org_name: str,
        uid: str,
        email: str | None,
        display_name: str,
    ) -> None:
        now = datetime.now(tz=UTC)
        self._org_ref(org_id).set(
            {
                "orgId": org_id,
                "orgName": org_name,
                "createdBy": uid,
                "createdAt": now,
            }
        )
        self._col(org_id, "settings").document("site").set(default_site_settings(now))
        self._col(org_id, "employees").document(uid).set(
            {
                "employeeId": uid,
                "uid": uid,
                "email": email or f"{uid}@org.local",
                "displayName": display_name,
                "department": "Operations",
                "role": "admin",
                "active": True,
                "createdAt": now,
            }
        )

    def get_org_name(self, org_id: str) -> str | None:
        snap = self._org_ref(org_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        name = data.get("orgName")
        return str(name) if isinstance(name, str) and name else None

    # --- Employees ---

    def list_employees(self, org_id: str) -> list[EmployeeRecord]:
        docs = self._col(org_id, "employees").stream()
        return [EmployeeRecord.model_validate(d.to_dict()) for d in docs]

    def create_employee(self, org_id: str, payload: dict[str, Any]) -> EmployeeRecord:
        emp_id = str(payload["employeeId"])
        self._col(org_id, "employees").document(emp_id).set(payload)
        return EmployeeRecord.model_validate(payload)

    def update_employee(
        self,
        org_id: str,
        employee_id: str,
        updates: dict[str, Any],
    ) -> EmployeeRecord:
        ref = self._col(org_id, "employees").document(employee_id)
        snap = ref.get()
        if not snap.exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EMPLOYEE_NOT_FOUND",
                message=f"Employee {employee_id} not found",
            )
        if updates:
            ref.update(updates)
        return EmployeeRecord.model_validate(ref.get().to_dict())

    def delete_employee(self, org_id: str, employee_id: str) -> None:
        ref = self._col(org_id, "employees").document(employee_id)
        if not ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EMPLOYEE_NOT_FOUND",
                message=f"Employee {employee_id} not found",
            )
        ref.delete()

    # --- Vehicles ---

    def list_vehicles(self, org_id: str) -> list[VehicleRecord]:
        docs = self._col(org_id, "vehicles").stream()
        return [VehicleRecord.model_validate(d.to_dict()) for d in docs]

    def create_vehicle(self, org_id: str, vehicle_id: str, body: VehicleCreate) -> VehicleRecord:
        if body.default_target_soc < body.default_arrival_soc:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="INVALID_SOC_RANGE",
                message="defaultTargetSoc must be >= defaultArrivalSoc",
            )
        if body.deadline_slot <= body.arrival_slot:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="INVALID_SLOT_WINDOW",
                message="deadlineSlot must be > arrivalSlot",
            )
        data = body.model_dump(mode="json", by_alias=True)
        data["vehicleId"] = vehicle_id
        data["createdAt"] = datetime.now(tz=UTC)
        self._col(org_id, "vehicles").document(vehicle_id).set(data)
        return VehicleRecord.model_validate(data)

    def update_vehicle(
        self, org_id: str, vehicle_id: str, body: VehicleUpdate
    ) -> VehicleRecord:
        ref = self._col(org_id, "vehicles").document(vehicle_id)
        snap = ref.get()
        if not snap.exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="VEHICLE_NOT_FOUND",
                message=f"Vehicle {vehicle_id} not found",
            )
        updates = body.model_dump(mode="json", by_alias=True, exclude_none=True)
        if updates:
            ref.update(updates)
        return VehicleRecord.model_validate(ref.get().to_dict())

    def delete_vehicle(self, org_id: str, vehicle_id: str) -> None:
        ref = self._col(org_id, "vehicles").document(vehicle_id)
        if not ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="VEHICLE_NOT_FOUND",
                message=f"Vehicle {vehicle_id} not found",
            )
        ref.delete()

    # --- Stations & Device Provisioning ---

    def list_stations(self, org_id: str) -> list[StationRecord]:
        docs = self._col(org_id, "stations").stream()
        return [StationRecord.model_validate(d.to_dict()) for d in docs]

    def create_station(self, org_id: str, body: StationCreate) -> StationRecord:
        ref = self._col(org_id, "stations").document(body.station_id)
        if ref.get().exists:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STATION_EXISTS",
                message=f"Station {body.station_id} already exists",
            )
        return self._write_station(ref, body)

    def upsert_station(self, org_id: str, body: StationCreate) -> tuple[StationRecord, bool]:
        ref = self._col(org_id, "stations").document(body.station_id)
        created = not ref.get().exists
        return self._write_station(ref, body), created

    def _write_station(self, ref: Any, body: StationCreate) -> StationRecord:
        data = body.model_dump(mode="json", by_alias=True)
        if not data.get("chargerId"):
            data["chargerId"] = body.station_id
        data.update(
            {
                "status": body.status.value,
                "vehicleConnected": False,
                "latestPowerKw": 0.0,
                "latestEnergyKwh": 0.0,
                "lastTelemetryAt": None,
                "hasDeviceKey": False,
                "createdAt": datetime.now(tz=UTC),
            }
        )
        ref.set(data)
        return StationRecord.model_validate(data)

    def update_station(
        self, org_id: str, station_id: str, body: StationUpdate
    ) -> StationRecord:
        ref = self._col(org_id, "stations").document(station_id)
        if not ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="STATION_NOT_FOUND",
                message=f"Station {station_id} not found",
            )
        updates = body.model_dump(mode="json", by_alias=True, exclude_none=True)
        if updates:
            ref.update(updates)
        return StationRecord.model_validate(ref.get().to_dict())

    def delete_station(self, org_id: str, station_id: str) -> None:
        ref = self._col(org_id, "stations").document(station_id)
        if not ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="STATION_NOT_FOUND",
                message=f"Station {station_id} not found",
            )
        ref.delete()
        self._col(org_id, "devices").document(station_id).delete()

    def provision_device_key(self, org_id: str, station_id: str) -> DeviceProvisionPayload:
        station_ref = self._col(org_id, "stations").document(station_id)
        if not station_ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="STATION_NOT_FOUND",
                message=f"Station {station_id} not found",
            )
        raw_key = f"vqdev_{secrets.token_urlsafe(24)}"
        now = datetime.now(tz=UTC)
        self._col(org_id, "devices").document(station_id).set(
            {
                "deviceId": station_id,
                "stationId": station_id,
                "orgId": org_id,
                "keyHash": hash_device_key(raw_key),
                "lastSequenceId": 0,
                "provisionedAt": now,
            }
        )
        station_ref.update({"hasDeviceKey": True})
        return DeviceProvisionPayload(
            station_id=station_id,
            device_id=station_id,
            device_key=raw_key,
        )

    # --- Sessions (Explicit State Machine) ---

    def list_sessions(self, org_id: str) -> list[SessionRecord]:
        docs = self._col(org_id, "sessions").stream()
        records = [SessionRecord.model_validate(d.to_dict()) for d in docs]
        records.sort(key=lambda r: r.created_at, reverse=True)
        return records

    def create_session(
        self, org_id: str, session_id: str, body: SessionCreate
    ) -> SessionRecord:
        if not self._col(org_id, "vehicles").document(body.vehicle_id).get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="VEHICLE_NOT_FOUND",
                message=f"Vehicle {body.vehicle_id} not found",
            )
        if not self._col(org_id, "stations").document(body.station_id).get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="STATION_NOT_FOUND",
                message=f"Station {body.station_id} not found",
            )
        now = datetime.now(tz=UTC)
        data = {
            "sessionId": session_id,
            "vehicleId": body.vehicle_id,
            "stationId": body.station_id,
            "status": SessionStatus.REQUESTED.value,
            "targetEnergyKwh": body.target_energy_kwh,
            "deliveredKwh": 0.0,
            "source": body.source.value,
            "createdAt": now,
            "updatedAt": now,
            "history": [f"{now.isoformat()} -> REQUESTED"],
        }
        self._col(org_id, "sessions").document(session_id).set(data)
        return SessionRecord.model_validate(data)

    def transition_session(
        self, org_id: str, session_id: str, body: SessionTransitionRequest
    ) -> SessionRecord:
        ref = self._col(org_id, "sessions").document(session_id)
        snap = ref.get()
        if not snap.exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SESSION_NOT_FOUND",
                message=f"Session {session_id} not found",
            )
        current = SessionRecord.model_validate(snap.to_dict())
        allowed = ALLOWED_SESSION_TRANSITIONS[current.status]
        if body.target_status not in allowed:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="INVALID_SESSION_TRANSITION",
                message=(
                    f"Cannot transition session from {current.status.value} "
                    f"to {body.target_status.value}"
                ),
            )
        now = datetime.now(tz=UTC)
        note = f" ({body.reason})" if body.reason else ""
        history = [*current.history, f"{now.isoformat()} -> {body.target_status.value}{note}"]
        updates: dict[str, Any] = {
            "status": body.target_status.value,
            "updatedAt": now,
            "history": history,
        }
        if body.delivered_kwh is not None:
            updates["deliveredKwh"] = body.delivered_kwh
        ref.update(updates)
        return SessionRecord.model_validate(ref.get().to_dict())

    # --- Telemetry Ingestion (Device Key + Sequence Replay Protection) ---

    def ingest_telemetry(
        self,
        *,
        org_id: str,
        device_id: str,
        device_key: str,
        body: TelemetryIngestRequest,
    ) -> TelemetryRecord:
        device_ref = self._col(org_id, "devices").document(device_id)
        station_ref = self._col(org_id, "stations").document(body.station_id)
        doc_id = f"{body.station_id}_{body.sequence_id:010d}"
        telemetry_ref = self._col(org_id, "telemetry").document(doc_id)

        now = datetime.now(tz=UTC)
        provided_hash = hash_device_key(device_key)

        @firestore.transactional
        def _txn(transaction: firestore.Transaction) -> dict[str, Any]:
            dev_snap = device_ref.get(transaction=transaction)
            if not dev_snap.exists:
                raise AppError(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    code="UNKNOWN_DEVICE",
                    message=f"Device {device_id} is not provisioned for org {org_id}",
                )
            dev_data = dev_snap.to_dict() or {}
            if dev_data.get("keyHash") != provided_hash:
                raise AppError(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    code="INVALID_DEVICE_KEY",
                    message="Device key verification failed",
                )
            if dev_data.get("stationId") != body.station_id:
                raise AppError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="DEVICE_STATION_MISMATCH",
                    message="Device is not bound to the target stationId",
                )

            last_seq = int(dev_data.get("lastSequenceId", 0))
            if body.sequence_id <= last_seq:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="REPLAY_SEQUENCE_REJECTED",
                    message=(
                        f"sequenceId {body.sequence_id} <= last accepted {last_seq}"
                    ),
                )

            record = {
                "docId": doc_id,
                "stationId": body.station_id,
                "sequenceId": body.sequence_id,
                "voltageV": body.voltage_v,
                "currentA": body.current_a,
                "powerKw": body.power_kw,
                "energyKwh": body.energy_kwh,
                "status": body.status.value,
                "vehicleConnected": body.vehicle_connected,
                "timestamp": body.timestamp.astimezone(UTC)
                if body.timestamp.tzinfo
                else body.timestamp.replace(tzinfo=UTC),
                "ingestedAt": now,
                "source": body.source.value,
            }
            transaction.set(telemetry_ref, record)
            transaction.update(device_ref, {"lastSequenceId": body.sequence_id})
            transaction.update(
                station_ref,
                {
                    "status": body.status.value,
                    "vehicleConnected": body.vehicle_connected,
                    "latestPowerKw": body.power_kw,
                    "latestEnergyKwh": body.energy_kwh,
                    "lastTelemetryAt": record["timestamp"],
                },
            )
            return record

        result = _txn(self.db.transaction())

        if body.status == StationStatus.FAULT:
            self.create_notification(
                org_id,
                severity=NotificationSeverity.CRITICAL,
                title=f"Charger fault on {body.station_id}",
                message=(
                    f"Station {body.station_id} reported FAULT at sequence {body.sequence_id}."
                ),
            )
        return TelemetryRecord.model_validate(result)

    def list_telemetry(
        self,
        org_id: str,
        *,
        station_id: str | None = None,
        limit: int = 100,
    ) -> list[TelemetryRecord]:
        query = self._col(org_id, "telemetry")
        if station_id:
            query = query.where("stationId", "==", station_id)
        docs = query.stream()
        records = [TelemetryRecord.model_validate(d.to_dict()) for d in docs]
        records.sort(key=lambda r: r.timestamp, reverse=True)
        return records[:limit]

    # --- Optimization Runs ---

    def save_optimization_run(self, org_id: str, run: OptimizationRunRecord) -> None:
        data = run.model_dump(mode="json", by_alias=True)
        data["createdAt"] = run.created_at
        if run.completed_at is not None:
            data["completedAt"] = run.completed_at
        self._col(org_id, "optimizationRuns").document(run.run_id).set(data)

    def get_optimization_run(self, org_id: str, run_id: str) -> OptimizationRunRecord:
        snap = self._col(org_id, "optimizationRuns").document(run_id).get()
        if not snap.exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="OPTIMIZATION_RUN_NOT_FOUND",
                message=f"Optimization run {run_id} not found",
            )
        return OptimizationRunRecord.model_validate(snap.to_dict())

    def list_optimization_runs(self, org_id: str) -> list[OptimizationRunRecord]:
        docs = self._col(org_id, "optimizationRuns").stream()
        runs = [OptimizationRunRecord.model_validate(d.to_dict()) for d in docs]
        runs.sort(key=lambda r: r.created_at, reverse=True)
        return runs

    # --- Forecasts ---

    def save_forecast(self, org_id: str, record: ForecastRecord) -> None:
        data = record.model_dump(mode="json", by_alias=True)
        data["createdAt"] = record.created_at
        self._col(org_id, "forecasts").document(record.forecast_id).set(data)

    def get_latest_forecast(self, org_id: str) -> ForecastRecord | None:
        docs = self._col(org_id, "forecasts").stream()
        items = [ForecastRecord.model_validate(d.to_dict()) for d in docs]
        if not items:
            return None
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[0]

    # --- Explanations ---

    def save_explanation(self, org_id: str, record: ExplanationRecord) -> None:
        data = record.model_dump(mode="json", by_alias=True)
        data["createdAt"] = record.created_at
        self._col(org_id, "explanations").document(record.run_id).set(data)

    def get_explanation(self, org_id: str, run_id: str) -> ExplanationRecord | None:
        snap = self._col(org_id, "explanations").document(run_id).get()
        if not snap.exists:
            return None
        return ExplanationRecord.model_validate(snap.to_dict())

    # --- Notifications ---

    def create_notification(
        self,
        org_id: str,
        *,
        severity: NotificationSeverity,
        title: str,
        message: str,
    ) -> NotificationRecord:
        nid = f"notif-{secrets.token_hex(6)}"
        now = datetime.now(tz=UTC)
        data = {
            "notificationId": nid,
            "severity": severity.value,
            "title": title,
            "message": message,
            "read": False,
            "createdAt": now,
        }
        self._col(org_id, "notifications").document(nid).set(data)
        return NotificationRecord.model_validate(data)

    def list_notifications(self, org_id: str) -> list[NotificationRecord]:
        docs = self._col(org_id, "notifications").stream()
        items = [NotificationRecord.model_validate(d.to_dict()) for d in docs]
        items.sort(key=lambda n: n.created_at, reverse=True)
        return items

    def mark_notification_read(self, org_id: str, notification_id: str) -> NotificationRecord:
        ref = self._col(org_id, "notifications").document(notification_id)
        if not ref.get().exists:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="NOTIFICATION_NOT_FOUND",
                message=f"Notification {notification_id} not found",
            )
        ref.update({"read": True})
        return NotificationRecord.model_validate(ref.get().to_dict())

    # --- Settings ---

    def get_settings(self, org_id: str) -> SiteSettingsRecord:
        ref = self._col(org_id, "settings").document("site")
        snap = ref.get()
        if not snap.exists:
            defaults = default_site_settings()
            ref.set(defaults)
            return SiteSettingsRecord.model_validate(defaults)
        return SiteSettingsRecord.model_validate(snap.to_dict())

    def update_settings(self, org_id: str, body: SiteSettingsUpdate) -> SiteSettingsRecord:
        now = datetime.now(tz=UTC)
        data = body.model_dump(mode="json", by_alias=True)
        data["updatedAt"] = now
        self._col(org_id, "settings").document("site").set(data)
        return SiteSettingsRecord.model_validate(data)

    # --- Computed Analytics (ZERO hardcoded metrics or deltas) ---

    def compute_dashboard_analytics(self, org_id: str) -> DashboardAnalyticsPayload:
        stations = self.list_stations(org_id)
        vehicles = self.list_vehicles(org_id)
        sessions = self.list_sessions(org_id)
        runs = self.list_optimization_runs(org_id)
        notifications = self.list_notifications(org_id)

        completed_runs = [r for r in runs if r.status == OptimizationRunStatus.COMPLETED]
        has_data = bool(stations or vehicles or sessions or completed_runs)

        active_charging = sum(1 for s in stations if s.status == StationStatus.CHARGING)
        active_sessions = sum(
            1
            for sess in sessions
            if sess.status in (SessionStatus.AUTHORIZED, SessionStatus.CHARGING)
        )
        total_energy = round(sum(sess.delivered_kwh for sess in sessions), 4)
        live_power = round(sum(s.latest_power_kw for s in stations), 4)
        unread_notifs = sum(1 for n in notifications if not n.read)

        latest_best_solver = None
        latest_best_score = None
        latest_cost = None
        latest_peak = None
        latest_ren = None
        latest_fair = None
        data_source: DataSource | None = None

        comparison: list[SolverTrendPoint] = []
        if completed_runs:
            latest = completed_runs[0]
            data_source = latest.data_source
            if latest.best_solver_id is not None:
                best_res = next(
                    (
                        r
                        for r in latest.results
                        if r.solver_id == latest.best_solver_id
                        and r.status == SolverExecutionStatus.DONE
                        and r.metrics is not None
                    ),
                    None,
                )
                if best_res is not None and best_res.metrics is not None:
                    latest_best_solver = best_res.solver_id
                    latest_best_score = best_res.metrics.weighted_score
                    latest_cost = best_res.metrics.total_energy_cost
                    latest_peak = best_res.metrics.peak_grid_kw
                    latest_ren = best_res.metrics.renewable_utilization
                    latest_fair = best_res.metrics.jains_fairness_index
            for res in latest.results:
                if res.status != SolverExecutionStatus.DONE or res.metrics is None:
                    continue
                comparison.append(
                    SolverTrendPoint(
                        run_id=latest.run_id,
                        created_at=latest.created_at,
                        solver_id=res.solver_id,
                        weighted_score=res.metrics.weighted_score,
                        total_energy_cost=res.metrics.total_energy_cost,
                        peak_grid_kw=res.metrics.peak_grid_kw,
                        renewable_utilization=res.metrics.renewable_utilization,
                        jains_fairness_index=res.metrics.jains_fairness_index,
                        feasible=res.feasible,
                    )
                )

        return DashboardAnalyticsPayload(
            has_data=has_data,
            station_count=len(stations),
            active_charging_stations=active_charging,
            vehicle_count=len(vehicles),
            total_sessions=len(sessions),
            active_sessions=active_sessions,
            total_energy_delivered_kwh=total_energy,
            latest_live_power_kw=live_power,
            completed_optimization_runs=len(completed_runs),
            latest_best_solver_id=latest_best_solver,
            latest_best_score=latest_best_score,
            latest_energy_cost=latest_cost,
            latest_peak_grid_kw=latest_peak,
            latest_renewable_utilization=latest_ren,
            latest_fairness_index=latest_fair,
            unread_notifications=unread_notifs,
            solver_comparison=comparison,
            data_source=data_source,
        )
