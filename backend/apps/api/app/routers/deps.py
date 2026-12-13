"""Shared FastAPI dependencies and response-envelope helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Request

from app.core.firebase import get_firestore_client
from app.core.schemas import ApiResponse, ResponseMeta
from app.repositories.firestore_repo import OrgFirestoreRepository


def get_repo() -> OrgFirestoreRepository:
    return OrgFirestoreRepository(get_firestore_client())


def ok_envelope[T](request: Request, data: T) -> ApiResponse[T]:
    rid = getattr(request.state, "request_id", None)
    request_id = rid if isinstance(rid, str) and rid else str(uuid4())
    return ApiResponse(
        data=data,
        meta=ResponseMeta(request_id=request_id, timestamp=datetime.now(tz=UTC)),
    )
