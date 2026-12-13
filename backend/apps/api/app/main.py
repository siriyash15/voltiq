"""FastAPI entrypoint registering all 12 VoltIQ modules and system contracts."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.schemas import (
    ApiErrorResponse,
    ApiResponse,
    CamelModel,
    DataSource,
    ResponseMeta,
)
from app.routers import (
    analytics,
    auth,
    datasets,
    employees,
    explanations,
    forecasts,
    notifications,
    optimization,
    sessions,
    stations,
    telemetry,
    vehicles,
)
from app.routers import settings as settings_router
from optimizer.contracts import (
    DEFAULT_HORIZON_END_TIME,
    DEFAULT_HORIZON_SLOTS,
    DEFAULT_HORIZON_START_TIME,
    DEFAULT_POWER_LEVELS_KW,
    DEFAULT_SLOT_DURATION_MINUTES,
    MAX_QAOA_SUBPROBLEM_QUBITS,
    SolverId,
)


class HealthPayload(CamelModel):
    service: str
    status: str
    environment: str
    firebase_project_id: str
    emulator_mode: bool


class SystemContractsPayload(CamelModel):
    slot_duration_minutes: int
    default_horizon_start_time: str
    default_horizon_end_time: str
    default_horizon_slots: int
    discrete_power_levels_kw: list[float]
    max_qaoa_subproblem_qubits: int
    supported_solvers: list[SolverId]
    supported_data_sources: list[DataSource]


def create_app() -> FastAPI:
    app_settings = get_settings()

    app = FastAPI(
        title="VoltIQ API",
        version="0.1.0",
        description="Corporate-office EV charging scheduler API",
        responses={
            401: {"model": ApiErrorResponse},
            403: {"model": ApiErrorResponse},
            404: {"model": ApiErrorResponse},
            409: {"model": ApiErrorResponse},
            422: {"model": ApiErrorResponse},
            500: {"model": ApiErrorResponse},
        },
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-Id") or str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    register_exception_handlers(app)

    @app.get(
        "/api/v1/health",
        response_model=ApiResponse[HealthPayload],
        tags=["system"],
        operation_id="getHealth",
    )
    async def get_health(request: Request) -> ApiResponse[HealthPayload]:
        rid = getattr(request.state, "request_id", str(uuid4()))
        emulator_mode = bool(
            app_settings.firebase_auth_emulator_host or app_settings.firestore_emulator_host
        )
        return ApiResponse(
            data=HealthPayload(
                service="voltiq-api",
                status="healthy",
                environment=app_settings.environment,
                firebase_project_id=app_settings.firebase_project_id,
                emulator_mode=emulator_mode,
            ),
            meta=ResponseMeta(request_id=rid, timestamp=datetime.now(tz=UTC)),
        )

    @app.get(
        "/api/v1/meta/contracts",
        response_model=ApiResponse[SystemContractsPayload],
        tags=["system"],
        operation_id="getSystemContracts",
    )
    async def get_system_contracts(request: Request) -> ApiResponse[SystemContractsPayload]:
        rid = getattr(request.state, "request_id", str(uuid4()))
        return ApiResponse(
            data=SystemContractsPayload(
                slot_duration_minutes=DEFAULT_SLOT_DURATION_MINUTES,
                default_horizon_start_time=DEFAULT_HORIZON_START_TIME,
                default_horizon_end_time=DEFAULT_HORIZON_END_TIME,
                default_horizon_slots=DEFAULT_HORIZON_SLOTS,
                discrete_power_levels_kw=list(DEFAULT_POWER_LEVELS_KW),
                max_qaoa_subproblem_qubits=MAX_QAOA_SUBPROBLEM_QUBITS,
                supported_solvers=list(SolverId),
                supported_data_sources=list(DataSource),
            ),
            meta=ResponseMeta(request_id=rid, timestamp=datetime.now(tz=UTC)),
        )

    for router in (
        auth.router,
        datasets.router,
        employees.router,
        vehicles.router,
        stations.router,
        sessions.router,
        telemetry.router,
        optimization.router,
        forecasts.router,
        analytics.router,
        explanations.router,
        notifications.router,
        settings_router.router,
    ):
        app.include_router(router)

    return app


app = create_app()
