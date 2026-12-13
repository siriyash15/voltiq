"""Grounded optimization run explanations router."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, get_org_context
from app.core.exceptions import AppError
from app.core.schemas import ApiResponse
from app.models.domain import ExplanationRecord
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope
from app.services.explanation import explain_optimization_run

router = APIRouter(prefix="/api/v1/explanations", tags=["explanations"])


@router.get(
    "/runs/{run_id}",
    response_model=ApiResponse[ExplanationRecord],
    operation_id="getRunExplanation",
)
async def get_run_explanation(
    request: Request,
    run_id: str,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[ExplanationRecord]:
    existing = repo.get_explanation(ctx.org_id, run_id)
    if existing is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="EXPLANATION_NOT_FOUND",
            message=f"No explanation generated yet for run {run_id}",
        )
    return ok_envelope(request, existing)


@router.post(
    "/runs/{run_id}",
    response_model=ApiResponse[ExplanationRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="generateRunExplanation",
)
async def generate_run_explanation(
    request: Request,
    run_id: str,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[ExplanationRecord]:
    run = repo.get_optimization_run(ctx.org_id, run_id)
    provider, grounded, summary, facts = explain_optimization_run(run)
    record = ExplanationRecord(
        run_id=run_id,
        provider=provider,
        grounded=grounded,
        summary=summary,
        facts=facts,
        created_at=datetime.now(tz=UTC),
    )
    repo.save_explanation(ctx.org_id, record)
    return ok_envelope(request, record)
