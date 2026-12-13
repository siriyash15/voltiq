"""Live end-to-end integration test: ESP32 Simulator -> API -> Firestore -> Dashboard & Web.

Requires the Docker Compose stack (`firebase-emulators`, `api`, `web`) running on localhost.
Fails explicitly if services are unreachable.
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from simulator.cli import run_simulation
from simulator.esp32 import Esp32ChargerSimulator, Esp32DeviceConfig

API_URL = os.environ.get("VOLTIQ_API_URL", "http://localhost:8000")
WEB_URL = os.environ.get("VOLTIQ_WEB_URL", "http://localhost:5173")
AUTH_HOST = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "localhost:9099")


def _require_stack() -> None:
    try:
        r_api = httpx.get(f"{API_URL}/api/v1/health", timeout=3.0)
        r_api.raise_for_status()
        r_web = httpx.get(WEB_URL, timeout=3.0)
        r_web.raise_for_status()
    except Exception as exc:
        pytest.fail(
            f"Live VoltIQ stack not reachable (api={API_URL}, web={WEB_URL}). "
            f"Start via `docker compose up -d`. Error: {exc}"
        )


def _auth_token_for_fresh_org() -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:6]
    email = f"sim-e2e-{suffix}@voltiq.test"
    password = "SimPassword123!"

    signup_url = (
        f"http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/"
        "accounts:signUp?key=demo-emulator-api-key"
    )
    r_up = httpx.post(
        signup_url,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=5.0,
    )
    r_up.raise_for_status()
    token = str(r_up.json()["idToken"])

    onb = httpx.post(
        f"{API_URL}/api/v1/auth/onboard",
        headers={"Authorization": f"Bearer {token}"},
        json={"orgName": f"Sim Live Org {suffix}", "displayName": "Sim Operator"},
        timeout=10.0,
    )
    onb.raise_for_status()
    org_id = str(onb.json()["data"]["orgId"])

    signin_url = (
        f"http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/"
        "accounts:signInWithPassword?key=demo-emulator-api-key"
    )
    r_in = httpx.post(
        signin_url,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=5.0,
    )
    r_in.raise_for_status()
    return org_id, str(r_in.json()["idToken"])


def test_live_esp32_pipeline_reaches_api_and_dashboard_analytics() -> None:
    _require_stack()
    org_id, token = _auth_token_for_fresh_org()
    auth_headers = {"Authorization": f"Bearer {token}"}

    station_id = f"ST-SIM-{uuid.uuid4().hex[:4]}"
    with httpx.Client(base_url=API_URL, timeout=10.0) as client:
        # 1. Create station and provision device key
        st = client.post(
            "/api/v1/stations",
            headers=auth_headers,
            json={
                "stationId": station_id,
                "label": "Live Sim Bay",
                "lot": "Lot-Sim",
                "maxKw": 22.0,
                "connectorType": "Type2",
            },
        )
        assert st.status_code == 201, st.text

        key_resp = client.post(f"/api/v1/stations/{station_id}/device-key", headers=auth_headers)
        assert key_resp.status_code == 200, key_resp.text
        device_key = str(key_resp.json()["data"]["deviceKey"])

        # 2. Stream 4 simulated packets (step 3 injects FAULT -> triggers alert notification)
        cfg = Esp32DeviceConfig(
            org_id=org_id,
            station_id=station_id,
            device_id=station_id,
            device_key=device_key,
            max_kw=22.0,
            start_sequence_id=1,
        )
        statuses = run_simulation(
            api_url=API_URL,
            config=cfg,
            steps=4,
            interval_seconds=0.0,
            step_energy_seconds=120.0,
            inject_fault_at=3,
        )
        assert statuses == [201, 201, 201, 201]

        # 3. Verify replay protection rejects sequenceId=1
        sim = Esp32ChargerSimulator(cfg)
        sim.plug_in(target_kw=7.4)
        stale_packet = sim.next_packet()
        assert stale_packet.sequence_id == 1
        replay_resp = sim.post_packet(client, API_URL, stale_packet)
        assert replay_resp.status_code == 409
        assert replay_resp.json()["error"]["code"] == "REPLAY_SEQUENCE_REJECTED"

        # 4. Verify telemetry, station live state, dashboard KPIs, and fault notification
        tel_list = client.get(
            f"/api/v1/telemetry?stationId={station_id}",
            headers=auth_headers,
        )
        assert tel_list.status_code == 200
        tel_data = tel_list.json()["data"]
        assert len(tel_data) == 4
        assert tel_data[0]["source"] == "simulated"

        stations_list = client.get("/api/v1/stations", headers=auth_headers)
        assert stations_list.status_code == 200
        st_rec = next(s for s in stations_list.json()["data"] if s["stationId"] == station_id)
        assert st_rec["status"] == "CHARGING"
        assert st_rec["latestPowerKw"] > 5.0
        assert st_rec["latestEnergyKwh"] > 0.0

        dash = client.get("/api/v1/analytics/dashboard", headers=auth_headers)
        assert dash.status_code == 200
        dash_data = dash.json()["data"]
        assert dash_data["hasData"] is True
        assert dash_data["activeChargingStations"] == 1
        assert dash_data["latestLivePowerKw"] > 5.0
        assert dash_data["unreadNotifications"] >= 1

