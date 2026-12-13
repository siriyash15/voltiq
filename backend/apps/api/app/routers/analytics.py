"""Analytics & computed dashboard KPI routes (zero hardcoded placeholders)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.auth import OrgContext, get_org_context
from app.core.schemas import ApiResponse
from app.models.domain import DashboardAnalyticsPayload
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get(
    "/dashboard",
    response_model=ApiResponse[DashboardAnalyticsPayload],
    operation_id="getDashboardAnalytics",
)
async def get_dashboard_analytics(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[DashboardAnalyticsPayload]:
    return ok_envelope(request, repo.compute_dashboard_analytics(ctx.org_id))
