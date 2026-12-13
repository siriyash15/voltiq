"""Auth & organization onboarding routes."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import AuthenticatedUser, UserRole, get_verified_user
from app.core.exceptions import AppError
from app.core.firebase import set_custom_claims
from app.core.schemas import ApiResponse
from app.models.domain import AuthMePayload, OnboardOrgPayload, OnboardOrgRequest
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get(
    "/me",
    response_model=ApiResponse[AuthMePayload],
    operation_id="getAuthMe",
)
async def get_me(
    request: Request,
    user: AuthenticatedUser = Depends(get_verified_user),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[AuthMePayload]:
    org_name = repo.get_org_name(user.org_id) if user.org_id else None
    return ok_envelope(
        request,
        AuthMePayload(
            uid=user.uid,
            email=user.email,
            org_id=user.org_id,
            org_name=org_name,
            role=user.role,
            onboarded=bool(user.org_id and user.role),
        ),
    )


@router.post(
    "/onboard",
    response_model=ApiResponse[OnboardOrgPayload],
    status_code=status.HTTP_201_CREATED,
    operation_id="onboardOrganization",
)
async def onboard_organization(
    request: Request,
    body: OnboardOrgRequest,
    user: AuthenticatedUser = Depends(get_verified_user),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[OnboardOrgPayload]:
    if user.org_id:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="ALREADY_ONBOARDED",
            message=f"User already belongs to org {user.org_id}",
        )

    org_id = f"org_{secrets.token_hex(6)}"
    repo.initialize_org(
        org_id=org_id,
        org_name=body.org_name,
        uid=user.uid,
        email=user.email,
        display_name=body.display_name,
    )
    set_custom_claims(user.uid, org_id=org_id, role=UserRole.ADMIN.value)
    return ok_envelope(
        request,
        OnboardOrgPayload(
            org_id=org_id,
            org_name=body.org_name,
            role=UserRole.ADMIN,
            requires_token_refresh=True,
        ),
    )
