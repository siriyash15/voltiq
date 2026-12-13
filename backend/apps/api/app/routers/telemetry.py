"""Device telemetry ingestion (key-hashed + sequence replay guard) & query routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.core.auth import OrgContext, get_org_context
from app.core.exceptions import AppError
from app.core.schemas import ApiResponse
from app.models.domain import TelemetryIngestAck, TelemetryIngestRequest, TelemetryRecord
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope

router = APIRouter(prefix="/api/v1/telemetry", tags=["telemetry"])


def _require_device_credentials(
    x_org_id: str | None = Header(default=None),
    x_device_id: str | None = Header(default=None),
    x_device_key: str | None = Header(default=None),
) -> tuple[str, str, str]:
    if not x_org_id or not x_device_id or not x_device_key:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="MISSING_DEVICE_CREDENTIALS",
            message="Headers X-Org-Id, X-Device-Id, and X-Device-Key are required",
        )
    return x_org_id, x_device_id, x_device_key


@router.post(
    "/ingest",
    response_model=ApiResponse[TelemetryIngestAck],
    status_code=status.HTTP_201_CREATED,
    operation_id="ingestDeviceTelemetry",
)
async def ingest_telemetry(
    request: Request,
    body: TelemetryIngestRequest,
    creds: tuple[str, str, str] = Depends(_require_device_credentials),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[TelemetryIngestAck]:
    org_id, device_id, device_key = creds
    record = repo.ingest_telemetry(
        org_id=org_id,
        device_id=device_id,
        device_key=device_key,
        body=body,
    )
    return ok_envelope(
        request,
        TelemetryIngestAck(
            doc_id=record.doc_id,
            station_id=record.station_id,
            sequence_id=record.sequence_id,
            accepted=True,
        ),
    )


@router.get(
    "",
    response_model=ApiResponse[list[TelemetryRecord]],
    operation_id="listTelemetry",
)
async def list_telemetry(
    request: Request,
    station_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[TelemetryRecord]]:
    return ok_envelope(
        request,
        repo.list_telemetry(ctx.org_id, station_id=station_id, limit=limit),
    )
