"""Clearly labeled demo seeder for Firebase Emulator testing (never imported by product code)."""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

import httpx


def seed_demo_org(
    *,
    api_url: str,
    auth_emulator_host: str,
    email: str,
    password: str,
    org_name: str,
) -> dict[str, Any]:
    """Create a demo org via Firebase Auth Emulator + API onboarding and provision stations/EVs."""
    # 1. Sign up or sign in against Firebase Auth Emulator
    sign_up_url = (
        f"http://{auth_emulator_host}/identitytoolkit.googleapis.com/v1/"
        "accounts:signUp?key=demo-emulator-api-key"
    )
    resp = httpx.post(
        sign_up_url,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=10.0,
    )
    if resp.status_code == 400 and "EMAIL_EXISTS" in resp.text:
        sign_in_url = (
            f"http://{auth_emulator_host}/identitytoolkit.googleapis.com/v1/"
            "accounts:signInWithPassword?key=demo-emulator-api-key"
        )
        resp = httpx.post(
            sign_in_url,
            json={"email": email, "password": password, "returnSecureToken": True},
            timeout=10.0,
        )
    resp.raise_for_status()
    id_token = str(resp.json()["idToken"])

    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {id_token}"},
        ).json()["data"]
        if not me["onboarded"]:
            onb = client.post(
                "/api/v1/auth/onboard",
                headers={"Authorization": f"Bearer {id_token}"},
                json={"orgName": org_name, "displayName": "Demo Facility Admin"},
            )
            onb.raise_for_status()
            # Refresh token to obtain custom claims (orgId, role)
            sign_in_url = (
                f"http://{auth_emulator_host}/identitytoolkit.googleapis.com/v1/"
                "accounts:signInWithPassword?key=demo-emulator-api-key"
            )
            r2 = httpx.post(
                sign_in_url,
                json={"email": email, "password": password, "returnSecureToken": True},
                timeout=10.0,
            )
            r2.raise_for_status()
            id_token = str(r2.json()["idToken"])
            me = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {id_token}"},
            ).json()["data"]

        auth_h = {"Authorization": f"Bearer {id_token}"}
        org_id = str(me["orgId"])

        # 2. Seed labeled demo stations
        existing_stations = {
            s["stationId"]
            for s in client.get("/api/v1/stations", headers=auth_h).json()["data"]
        }
        station_specs = [
            {
                "stationId": "ST-01",
                "label": "Demo Bay 1",
                "lot": "Lot-A",
                "maxKw": 22.0,
                "connectorType": "Type2",
            },
            {
                "stationId": "ST-02",
                "label": "Demo Bay 2",
                "lot": "Lot-A",
                "maxKw": 11.0,
                "connectorType": "CCS",
            },
            {
                "stationId": "ST-03",
                "label": "Demo Bay 3",
                "lot": "Lot-B",
                "maxKw": 22.0,
                "connectorType": "NACS",
            },
        ]
        for spec in station_specs:
            if spec["stationId"] not in existing_stations:
                r = client.post("/api/v1/stations", headers=auth_h, json=spec)
                r.raise_for_status()

        # 3. Provision device key for ST-01
        key_resp = client.post("/api/v1/stations/ST-01/device-key", headers=auth_h)
        key_resp.raise_for_status()
        device_creds = key_resp.json()["data"]

        # 4. Seed labeled demo vehicles if empty
        existing_vehicles = client.get("/api/v1/vehicles", headers=auth_h).json()["data"]
        if not existing_vehicles:
            for v in (
                {
                    "label": "Demo Fleet EV-1",
                    "batteryKwh": 60.0,
                    "maxChargeKw": 11.0,
                    "connectorType": "Type2",
                    "defaultArrivalSoc": 0.25,
                    "defaultTargetSoc": 0.50,
                    "arrivalSlot": 0,
                    "deadlineSlot": 16,
                },
                {
                    "label": "Demo Fleet EV-2",
                    "batteryKwh": 75.0,
                    "maxChargeKw": 22.0,
                    "connectorType": "CCS",
                    "defaultArrivalSoc": 0.30,
                    "defaultTargetSoc": 0.50,
                    "arrivalSlot": 2,
                    "deadlineSlot": 20,
                },
            ):
                r = client.post("/api/v1/vehicles", headers=auth_h, json=v)
                r.raise_for_status()

    return {
        "orgId": org_id,
        "email": email,
        "stationId": "ST-01",
        "deviceId": device_creds["deviceId"],
        "deviceKey": device_creds["deviceKey"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed labeled VoltIQ demo org into Firebase Emulators"
    )
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument(
        "--auth-emulator-host",
        default=os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "localhost:9099"),
    )
    parser.add_argument("--email", default="demo-admin@voltiq.local")
    parser.add_argument("--password", default="DemoPass123!")
    parser.add_argument("--org-name", default="VoltIQ Demo Campus (SYNTHETIC)")
    args = parser.parse_args()

    result = seed_demo_org(
        api_url=args.api_url,
        auth_emulator_host=args.auth_emulator_host,
        email=args.email,
        password=args.password,
        org_name=args.org_name,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
