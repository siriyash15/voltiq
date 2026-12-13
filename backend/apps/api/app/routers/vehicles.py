"""EV fleet vehicles CRUD routes."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, UserRole, get_org_context, require_roles
from app.core.schemas import ApiResponse
from app.models.domain import VehicleCreate, VehicleRecord, VehicleUpdate
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/vehicles", tags=["vehicles"])


@router.get(
    "",
    response_model=ApiResponse[list[VehicleRecord]],
    operation_id="listVehicles",
)
async def list_vehicles(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[VehicleRecord]]:
    return ok_envelope(request, repo.list_vehicles(ctx.org_id))


@router.post(
    "",
    response_model=ApiResponse[VehicleRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="createVehicle",
)
async def create_vehicle(
    request: Request,
    body: VehicleCreate,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[VehicleRecord]:
    vehicle_id = f"ev-{secrets.token_hex(4)}"
    return ok_envelope(request, repo.create_vehicle(ctx.org_id, vehicle_id, body))


@router.patch(
    "/{vehicle_id}",
    response_model=ApiResponse[VehicleRecord],
    operation_id="updateVehicle",
)
async def update_vehicle(
    request: Request,
    vehicle_id: str,
    body: VehicleUpdate,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[VehicleRecord]:
    return ok_envelope(request, repo.update_vehicle(ctx.org_id, vehicle_id, body))


@router.delete(
    "/{vehicle_id}",
    response_model=ApiResponse[dict[str, str]],
    operation_id="deleteVehicle",
)
async def delete_vehicle(
    request: Request,
    vehicle_id: str,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[dict[str, str]]:
    repo.delete_vehicle(ctx.org_id, vehicle_id)
    return ok_envelope(request, {"deleted": vehicle_id})
