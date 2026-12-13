"""Site settings (grid cap, ToU tariffs, solar config, objective weights) routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.auth import OrgContext, UserRole, get_org_context, require_roles
from app.core.schemas import ApiResponse
from app.models.domain import SiteSettingsRecord, SiteSettingsUpdate
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get(
    "",
    response_model=ApiResponse[SiteSettingsRecord],
    operation_id="getSiteSettings",
)
async def get_settings(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[SiteSettingsRecord]:
    return ok_envelope(request, repo.get_settings(ctx.org_id))


@router.put(
    "",
    response_model=ApiResponse[SiteSettingsRecord],
    operation_id="updateSiteSettings",
)
async def update_settings(
    request: Request,
    body: SiteSettingsUpdate,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[SiteSettingsRecord]:
    return ok_envelope(request, repo.update_settings(ctx.org_id, body))
