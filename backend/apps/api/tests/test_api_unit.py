"""Phase 4 unit & contract tests for auth guards, session state machine, and OpenAPI."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.core.auth import AuthenticatedUser, UserRole, get_org_context, get_verified_user
from app.core.exceptions import AppError
from app.main import create_app
from app.models.domain import ALLOWED_SESSION_TRANSITIONS, SessionStatus
from app.repositories.firestore_repo import hash_device_key


async def _request(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, object] | None = None,
    app_override: object | None = None,
) -> httpx.Response:
    app = app_override or create_app()
    transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, path, headers=headers, json=json_body)


def test_protected_routes_reject_missing_and_invalid_tokens() -> None:
    resp = asyncio.run(_request("GET", "/api/v1/auth/me"))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "MISSING_AUTH_HEADER"

    resp_bad = asyncio.run(
        _request(
            "GET",
            "/api/v1/stations",
            headers={"Authorization": "Bearer not-a-real-firebase-token"},
        )
    )
    assert resp_bad.status_code == 401
    assert resp_bad.json()["error"]["code"] == "INVALID_FIREBASE_TOKEN"


def test_org_claim_and_role_enforcement() -> None:
    app = create_app()
    # Simulate a verified Firebase user who has not yet onboarded (no orgId claim)
    app.dependency_overrides[get_verified_user] = lambda: AuthenticatedUser(
        uid="u-no-org",
        email="new@corp.io",
        org_id=None,
        role=None,
    )
    resp = asyncio.run(_request("GET", "/api/v1/stations", app_override=app))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "ORG_CLAIM_REQUIRED"

    # Simulate an employee attempting admin-only settings mutation
    app.dependency_overrides[get_verified_user] = lambda: AuthenticatedUser(
        uid="u-emp",
        email="emp@corp.io",
        org_id="org_123",
        role=UserRole.EMPLOYEE,
    )
    resp_role = asyncio.run(
        _request(
            "DELETE",
            "/api/v1/stations/ST-1",
            app_override=app,
        )
    )
    assert resp_role.status_code == 403
    assert resp_role.json()["error"]["code"] == "INSUFFICIENT_ROLE"


def test_session_state_machine_transitions() -> None:
    assert SessionStatus.AUTHORIZED in ALLOWED_SESSION_TRANSITIONS[SessionStatus.REQUESTED]
    assert SessionStatus.CHARGING in ALLOWED_SESSION_TRANSITIONS[SessionStatus.AUTHORIZED]
    assert SessionStatus.COMPLETED in ALLOWED_SESSION_TRANSITIONS[SessionStatus.CHARGING]
    # Cannot jump directly from REQUESTED to COMPLETED or reopen terminal states
    assert SessionStatus.COMPLETED not in ALLOWED_SESSION_TRANSITIONS[SessionStatus.REQUESTED]
    assert ALLOWED_SESSION_TRANSITIONS[SessionStatus.COMPLETED] == set()
    assert ALLOWED_SESSION_TRANSITIONS[SessionStatus.FAULTED] == set()


def test_device_key_hashing_is_deterministic_and_non_plaintext() -> None:
    raw = "vqdev_secret_key_123"
    h1 = hash_device_key(raw)
    h2 = hash_device_key(raw)
    assert h1 == h2
    assert len(h1) == 64
    assert raw not in h1


def test_telemetry_ingest_requires_device_headers() -> None:
    resp = asyncio.run(
        _request(
            "POST",
            "/api/v1/telemetry/ingest",
            json_body={
                "stationId": "ST-1",
                "sequenceId": 1,
                "voltageV": 230.0,
                "currentA": 32.0,
                "powerKw": 7.4,
                "energyKwh": 1.2,
                "status": "CHARGING",
                "vehicleConnected": True,
                "timestamp": "2026-12-09T10:00:00Z",
                "source": "simulated",
            },
        )
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "MISSING_DEVICE_CREDENTIALS"


def test_openapi_covers_all_12_modules_in_camel_case() -> None:
    schema = create_app().openapi()
    paths = schema["paths"]
    expected_prefixes = (
        "/api/v1/auth/me",
        "/api/v1/auth/onboard",
        "/api/v1/employees",
        "/api/v1/vehicles",
        "/api/v1/stations",
        "/api/v1/sessions",
        "/api/v1/telemetry/ingest",
        "/api/v1/optimization/runs",
        "/api/v1/forecasts/generate",
        "/api/v1/analytics/dashboard",
        "/api/v1/explanations/runs/{run_id}",
        "/api/v1/notifications",
        "/api/v1/settings",
    )
    for prefix in expected_prefixes:
        assert prefix in paths, f"Missing route {prefix} in OpenAPI"

    # Check camelCase properties on core domain schemas
    run_props = schema["components"]["schemas"]["OptimizationRunRecord"]["properties"]
    assert "runId" in run_props
    assert "bestSolverId" in run_props
    assert "run_id" not in run_props

    # Confirm get_org_context rejects missing claims via direct call
    with pytest.raises(AppError) as err:
        get_org_context(AuthenticatedUser(uid="u1", org_id=None, role=None))
    assert err.value.code == "ORG_CLAIM_REQUIRED"
