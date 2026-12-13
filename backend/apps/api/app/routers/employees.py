"""Employees / corporate EV drivers CRUD routes."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, UserRole, get_org_context, require_roles
from app.core.firebase import create_firebase_user
from app.core.schemas import ApiResponse
from app.models.domain import EmployeeCreate, EmployeeRecord, EmployeeUpdate
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/employees", tags=["employees"])


@router.get(
    "",
    response_model=ApiResponse[list[EmployeeRecord]],
    operation_id="listEmployees",
)
async def list_employees(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[EmployeeRecord]]:
    return ok_envelope(request, repo.list_employees(ctx.org_id))


@router.post(
    "",
    response_model=ApiResponse[EmployeeRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="createEmployee",
)
async def create_employee(
    request: Request,
    body: EmployeeCreate,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[EmployeeRecord]:
    uid = create_firebase_user(
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        org_id=ctx.org_id,
        role=body.role.value,
    )
    payload = {
        "employeeId": uid,
        "uid": uid,
        "email": body.email,
        "displayName": body.display_name,
        "department": body.department,
        "role": body.role.value,
        "active": True,
        "createdAt": datetime.now(tz=UTC),
    }
    return ok_envelope(request, repo.create_employee(ctx.org_id, payload))


@router.patch(
    "/{employee_id}",
    response_model=ApiResponse[EmployeeRecord],
    operation_id="updateEmployee",
)
async def update_employee(
    request: Request,
    employee_id: str,
    body: EmployeeUpdate,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[EmployeeRecord]:
    updates = body.model_dump(mode="json", by_alias=True, exclude_none=True)
    return ok_envelope(request, repo.update_employee(ctx.org_id, employee_id, updates))


@router.delete(
    "/{employee_id}",
    response_model=ApiResponse[dict[str, str]],
    operation_id="deleteEmployee",
)
async def delete_employee(
    request: Request,
    employee_id: str,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[dict[str, str]]:
    repo.delete_employee(ctx.org_id, employee_id)
    return ok_envelope(request, {"deleted": employee_id})
