"""Demand, solar PV, and ToU tariff forecasting routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, get_org_context
from app.core.exceptions import AppError
from app.core.schemas import ApiResponse
from app.models.domain import ForecastGenerateRequest, ForecastRecord
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope
from app.services.forecast_service import generate_and_store_forecast

router = APIRouter(prefix="/api/v1/forecasts", tags=["forecasts"])


@router.get(
    "/latest",
    response_model=ApiResponse[ForecastRecord],
    operation_id="getLatestForecast",
)
async def get_latest_forecast(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[ForecastRecord]:
    latest = repo.get_latest_forecast(ctx.org_id)
    if latest is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="FORECAST_NOT_FOUND",
            message="No forecast generated yet for this organization",
        )
    return ok_envelope(request, latest)


@router.post(
    "/generate",
    response_model=ApiResponse[ForecastRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="generateForecast",
)
async def generate_forecast(
    request: Request,
    body: ForecastGenerateRequest,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[ForecastRecord]:
    record, _, _, _ = generate_and_store_forecast(repo, ctx.org_id, body)
    return ok_envelope(request, record)
