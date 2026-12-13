"""Org-scoped notifications routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.auth import OrgContext, get_org_context
from app.core.schemas import ApiResponse
from app.models.domain import NotificationRecord
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=ApiResponse[list[NotificationRecord]],
    operation_id="listNotifications",
)
async def list_notifications(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[NotificationRecord]]:
    return ok_envelope(request, repo.list_notifications(ctx.org_id))


@router.post(
    "/{notification_id}/read",
    response_model=ApiResponse[NotificationRecord],
    operation_id="markNotificationRead",
)
async def mark_read(
    request: Request,
    notification_id: str,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[NotificationRecord]:
    return ok_envelope(request, repo.mark_notification_read(ctx.org_id, notification_id))
