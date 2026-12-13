"""Charging sessions routes with explicit state machine."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, get_org_context
from app.core.schemas import ApiResponse
from app.models.domain import SessionCreate, SessionRecord, SessionTransitionRequest
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


@router.get(
    "",
    response_model=ApiResponse[list[SessionRecord]],
    operation_id="listSessions",
)
async def list_sessions(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[SessionRecord]]:
    return ok_envelope(request, repo.list_sessions(ctx.org_id))


@router.post(
    "",
    response_model=ApiResponse[SessionRecord],
    status_code=status.HTTP_201_CREATED,
    operation_id="createSession",
)
async def create_session(
    request: Request,
    body: SessionCreate,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[SessionRecord]:
    session_id = f"sess-{secrets.token_hex(5)}"
    return ok_envelope(request, repo.create_session(ctx.org_id, session_id, body))


@router.post(
    "/{session_id}/transition",
    response_model=ApiResponse[SessionRecord],
    operation_id="transitionSession",
)
async def transition_session(
    request: Request,
    session_id: str,
    body: SessionTransitionRequest,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[SessionRecord]:
    return ok_envelope(request, repo.transition_session(ctx.org_id, session_id, body))
