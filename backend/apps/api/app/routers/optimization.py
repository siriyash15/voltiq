"""Async optimization job submission, polling, and comparison routes."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status

from app.core.auth import OrgContext, get_org_context
from app.core.schemas import ApiResponse, DataSource
from app.models.domain import (
    OptimizationRunRecord,
    OptimizationRunRequest,
    OptimizationRunStatus,
    SolverExecutionStatus,
    SolverProgressItem,
)
from app.repositories.firestore_repo import OrgFirestoreRepository
from app.routers.deps import get_repo, ok_envelope
from app.services.optimization_service import execute_optimization_run

router = APIRouter(prefix="/api/v1/optimization", tags=["optimization"])


@router.get(
    "/runs",
    response_model=ApiResponse[list[OptimizationRunRecord]],
    operation_id="listOptimizationRuns",
)
async def list_runs(
    request: Request,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[list[OptimizationRunRecord]]:
    return ok_envelope(request, repo.list_optimization_runs(ctx.org_id))


@router.post(
    "/runs",
    response_model=ApiResponse[OptimizationRunRecord],
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="createOptimizationRun",
)
async def create_run(
    request: Request,
    body: OptimizationRunRequest,
    background_tasks: BackgroundTasks,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[OptimizationRunRecord]:
    run_id = f"run-{secrets.token_hex(5)}"
    now = datetime.now(tz=UTC)
    queued = OptimizationRunRecord(
        run_id=run_id,
        status=OptimizationRunStatus.QUEUED,
        problem_id=run_id,
        data_source=DataSource.REAL,
        vehicle_count=len(body.vehicle_ids or repo.list_vehicles(ctx.org_id)),
        station_count=len(body.station_ids or repo.list_stations(ctx.org_id)),
        num_slots=body.num_slots,
        requested_solvers=body.solvers,
        solver_progress=[
            SolverProgressItem(solver_id=sid, status=SolverExecutionStatus.QUEUED)
            for sid in body.solvers
        ],
        results=[],
        created_at=now,
    )
    repo.save_optimization_run(ctx.org_id, queued)
    background_tasks.add_task(execute_optimization_run, repo, ctx.org_id, run_id, body)
    return ok_envelope(request, queued)


@router.get(
    "/runs/{run_id}",
    response_model=ApiResponse[OptimizationRunRecord],
    operation_id="getOptimizationRun",
)
async def get_run(
    request: Request,
    run_id: str,
    ctx: OrgContext = Depends(get_org_context),
    repo: OrgFirestoreRepository = Depends(get_repo),
) -> ApiResponse[OptimizationRunRecord]:
    return ok_envelope(request, repo.get_optimization_run(ctx.org_id, run_id))
