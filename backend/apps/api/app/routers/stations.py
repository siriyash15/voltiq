"""Charging stations CRUD & per-device key provisioning routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, UserRole, get_org_context, require_roles
from app.core.schemas import ApiResponse
from app.models.domain import (
    DeviceProvisionPayload,
    StationCreate,
    StationRecord,
    StationUpdate,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/stations", tags=["stations"])


@router.get(
    "",
    response_model=ApiResponse[list[StationRecord]],
    operation_id="listStations",
)
async def list_stations(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[StationRecord]]:
    return ok_envelope(request, repo.list_stations(ctx.org_id))


@router.post(
    "",
    response_model=ApiResponse[StationRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="createStation",
)
async def create_station(
    request: Request,
    body: StationCreate,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[StationRecord]:
    return ok_envelope(request, repo.create_station(ctx.org_id, body))


@router.patch(
    "/{station_id}",
    response_model=ApiResponse[StationRecord],
    operation_id="updateStation",
)
async def update_station(
    request: Request,
    station_id: str,
    body: StationUpdate,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[StationRecord]:
    return ok_envelope(request, repo.update_station(ctx.org_id, station_id, body))


@router.delete(
    "/{station_id}",
    response_model=ApiResponse[dict[str, str]],
    operation_id="deleteStation",
)
async def delete_station(
    request: Request,
    station_id: str,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[dict[str, str]]:
    repo.delete_station(ctx.org_id, station_id)
    return ok_envelope(request, {"deleted": station_id})


@router.post(
    "/{station_id}/device-key",
    response_model=ApiResponse[DeviceProvisionPayload],
    operation_id="provisionStationDeviceKey",
)
async def provision_device_key(
    request: Request,
    station_id: str,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[DeviceProvisionPayload]:
    return ok_envelope(request, repo.provision_device_key(ctx.org_id, station_id))
