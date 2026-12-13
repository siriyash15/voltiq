"""Phase 0 contract tests: envelope, camelCase serialization, errors, and OpenAPI."""

import asyncio

import httpx

from app.main import create_app


async def _get(path: str, headers: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


def test_health_envelope_and_camel_case() -> None:
    response = asyncio.run(_get("/api/v1/health", headers={"X-Request-Id": "req-test-1"}))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["meta"]["requestId"] == "req-test-1"
    assert "timestamp" in body["meta"]
    assert body["data"]["service"] == "voltiq-api"
    assert body["data"]["firebaseProjectId"] == "voltiq-local"
    assert "emulatorMode" in body["data"]


def test_system_contracts_endpoint() -> None:
    response = asyncio.run(_get("/api/v1/meta/contracts"))
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["slotDurationMinutes"] == 15
    assert data["defaultHorizonSlots"] == 40
    assert data["discretePowerLevelsKw"] == [0.0, 7.4, 11.0, 22.0]
    assert data["maxQaoaSubproblemQubits"] == 12
    assert len(data["supportedSolvers"]) == 7


def test_not_found_uses_single_error_envelope() -> None:
    response = asyncio.run(_get("/api/v1/does-not-exist", headers={"X-Request-Id": "req-err-404"}))
    assert response.status_code == 404
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "HTTP_404"
    assert body["meta"]["requestId"] == "req-err-404"


def test_openapi_schema_uses_camel_case_properties() -> None:
    schema = create_app().openapi()
    health_props = schema["components"]["schemas"]["HealthPayload"]["properties"]
    assert "firebaseProjectId" in health_props
    assert "emulatorMode" in health_props
    assert "firebase_project_id" not in health_props
