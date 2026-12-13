"""Dataset catalog, snapshot import, and file upload routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status

from app.core.auth import OrgContext, UserRole, get_org_context, require_roles
from app.core.schemas import ApiResponse
from app.models.domain import (
    DatasetCatalogItem,
    DatasetImportRequest,
    DatasetImportResult,
    DatasetUploadRequest,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope
from app.services.dataset_service import (
    import_catalog_dataset,
    import_uploaded_dataset,
    list_dataset_catalog,
)

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])


@router.get(
    "/catalog",
    response_model=ApiResponse[list[DatasetCatalogItem]],
    operation_id="listDatasetCatalog",
)
async def get_catalog(
    request: Request,
    _ctx: OrgContext = Depends(get_org_context),
) -> ApiResponse[list[DatasetCatalogItem]]:
    return ok_envelope(request, list_dataset_catalog())


@router.post(
    "/import",
    response_model=ApiResponse[DatasetImportResult],
    status_code=status.HTTP_201_CREATED,
    operation_id="importCatalogDataset",
)
async def import_catalog(
    request: Request,
    body: DatasetImportRequest,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[DatasetImportResult]:
    return ok_envelope(request, import_catalog_dataset(repo, ctx.org_id, body))


@router.post(
    "/upload",
    response_model=ApiResponse[DatasetImportResult],
    status_code=status.HTTP_201_CREATED,
    operation_id="uploadDataset",
)
async def upload_dataset(
    request: Request,
    body: DatasetUploadRequest,
    ctx: OrgContext = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[DatasetImportResult]:
    return ok_envelope(request, import_uploaded_dataset(repo, ctx.org_id, body))
