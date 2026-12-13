"""End-to-end Firebase Emulator integration & Firestore Security Rules test suite.

Requires Firebase Auth + Firestore Emulators running (via `docker compose up firebase-emulators`).
Fails explicitly if emulators are unreachable—never fakes emulator success.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import httpx
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
for p in (
    BACKEND_ROOT / "apps" / "api",
    BACKEND_ROOT / "packages" / "optimizer" / "src",
    BACKEND_ROOT / "packages" / "forecast" / "src",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.firebase import get_firebase_app  # noqa: E402
from app.main import create_app  # noqa: E402

AUTH_HOST = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "localhost:9099")
FS_HOST = os.environ.get("FIRESTORE_EMULATOR_HOST", "localhost:8080")
PROJECT_ID = os.environ.get("FIREBASE_PROJECT_ID", "voltiq-local")


def _require_emulators() -> None:
    try:
        r_auth = httpx.get(f"http://{AUTH_HOST}/", timeout=2.0)
        r_fs = httpx.get(f"http://{FS_HOST}/", timeout=2.0)
        if r_auth.status_code >= 500 or r_fs.status_code >= 500:
            raise RuntimeError("Emulator returned 5xx")
    except Exception as exc:
        pytest.fail(
            f"Firebase Emulators not reachable at auth={AUTH_HOST}, firestore={FS_HOST}. "
            f"Start them via `docker compose up -d firebase-emulators`. Error: {exc}"
        )


def _sign_up_emulator_user(email: str, password: str) -> tuple[str, str]:
    url = f"http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-key"
    resp = httpx.post(
        url,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=5.0,
    )
    resp.raise_for_status()
    data = resp.json()
    return str(data["localId"]), str(data["idToken"])


def _sign_in_emulator_user(email: str, password: str) -> str:
    url = (
        f"http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/"
        "accounts:signInWithPassword?key=demo-key"
    )
    resp = httpx.post(
        url,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=5.0,
    )
    resp.raise_for_status()
    return str(resp.json()["idToken"])


async def _api_flow() -> None:
    app = create_app()
    get_firebase_app()
    suffix = uuid.uuid4().hex[:6]
    email_a = f"admin-{suffix}@voltiq.test"
    email_b = f"other-{suffix}@voltiq.test"
    password = "TestPassword123!"

    _, token_a = _sign_up_emulator_user(email_a, password)
    _, token_b = _sign_up_emulator_user(email_b, password)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Onboard Org A and Org B with real Firebase ID tokens
        onb_a = await client.post(
            "/api/v1/auth/onboard",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"orgName": "Org Alpha", "displayName": "Admin A"},
        )
        assert onb_a.status_code == 201, onb_a.text
        org_a = onb_a.json()["data"]["orgId"]

        onb_b = await client.post(
            "/api/v1/auth/onboard",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"orgName": "Org Beta", "displayName": "Admin B"},
        )
        assert onb_b.status_code == 201, onb_b.text
        org_b = onb_b.json()["data"]["orgId"]

        # Refresh tokens so custom claims (orgId, role) are present
        token_a = _sign_in_emulator_user(email_a, password)
        token_b = _sign_in_emulator_user(email_b, password)
        auth_a = {"Authorization": f"Bearer {token_a}"}

        # 2. Empty dashboard analytics check
        dash0 = await client.get("/api/v1/analytics/dashboard", headers=auth_a)
        assert dash0.status_code == 200
        assert dash0.json()["data"]["hasData"] is False

        # 3. Create station + vehicle + provision device key
        st_resp = await client.post(
            "/api/v1/stations",
            headers=auth_a,
            json={
                "stationId": f"ST-{suffix}",
                "label": "Bay 1",
                "lot": "North",
                "maxKw": 22.0,
                "connectorType": "Type2",
            },
        )
        assert st_resp.status_code == 201
        station_id = st_resp.json()["data"]["stationId"]

        key_resp = await client.post(
            f"/api/v1/stations/{station_id}/device-key",
            headers=auth_a,
        )
        assert key_resp.status_code == 200
        device_key = key_resp.json()["data"]["deviceKey"]

        # 4. Telemetry ingestion + replay protection
        tel_payload = {
            "stationId": station_id,
            "sequenceId": 1,
            "voltageV": 230.0,
            "currentA": 32.0,
            "powerKw": 7.4,
            "energyKwh": 1.85,
            "status": "CHARGING",
            "vehicleConnected": True,
            "timestamp": "2026-12-09T09:00:00Z",
            "source": "simulated",
        }
        tel_headers = {
            "X-Org-Id": org_a,
            "X-Device-Id": station_id,
            "X-Device-Key": device_key,
        }
        ing1 = await client.post("/api/v1/telemetry/ingest", headers=tel_headers, json=tel_payload)
        assert ing1.status_code == 201
        ing_replay = await client.post(
            "/api/v1/telemetry/ingest", headers=tel_headers, json=tel_payload
        )
        assert ing_replay.status_code == 409
        assert ing_replay.json()["error"]["code"] == "REPLAY_SEQUENCE_REJECTED"

        # 5. Firestore Security Rules check via Firestore REST API using real Firebase tokens
        fs_base = (
            f"http://{FS_HOST}/v1/projects/{PROJECT_ID}/databases/(default)/documents"
        )
        # Admin A can read Org A stations
        fs_ok = httpx.get(
            f"{fs_base}/orgs/{org_a}/stations/{station_id}",
            headers={"Authorization": f"Bearer {token_a}"},
            timeout=5.0,
        )
        assert fs_ok.status_code == 200

        # Admin B CANNOT read Org A stations (cross-org isolation)
        fs_cross = httpx.get(
            f"{fs_base}/orgs/{org_a}/stations/{station_id}",
            headers={"Authorization": f"Bearer {token_b}"},
            timeout=5.0,
        )
        assert fs_cross.status_code == 403

        # Admin A CANNOT read server-only devices collection
        fs_dev = httpx.get(
            f"{fs_base}/orgs/{org_a}/devices/{station_id}",
            headers={"Authorization": f"Bearer {token_a}"},
            timeout=5.0,
        )
        assert fs_dev.status_code == 403

        # Admin A CANNOT write directly to telemetry collection from client SDK
        fs_tel_write = httpx.patch(
            f"{fs_base}/orgs/{org_a}/telemetry/forged_doc",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"fields": {"powerKw": {"doubleValue": 99.0}}},
            timeout=5.0,
        )
        assert fs_tel_write.status_code == 403
        assert org_b != org_a


def test_emulator_integration_and_firestore_rules() -> None:
    _require_emulators()
    asyncio.run(_api_flow())
