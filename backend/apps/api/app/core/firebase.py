"""Firebase Admin SDK initialization (Auth + Firestore) shared across dev and prod."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials as fb_credentials
from firebase_admin import firestore as fb_firestore
from google.auth.credentials import AnonymousCredentials
from google.cloud.firestore import Client as FirestoreClient

from app.core.config import get_settings


def _sync_emulator_env() -> None:
    settings = get_settings()
    if settings.firebase_auth_emulator_host:
        os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", settings.firebase_auth_emulator_host)
    if settings.firestore_emulator_host:
        os.environ.setdefault("FIRESTORE_EMULATOR_HOST", settings.firestore_emulator_host)
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT", settings.firebase_project_id)


@lru_cache(maxsize=1)
def get_firebase_app() -> firebase_admin.App:
    _sync_emulator_env()
    settings = get_settings()
    try:
        return firebase_admin.get_app()
    except ValueError:
        cred: fb_credentials.Base | None = None
        if settings.firebase_service_account_json:
            info = json.loads(settings.firebase_service_account_json)
            cred = fb_credentials.Certificate(info)
        return firebase_admin.initialize_app(
            credential=cred,
            options={"projectId": settings.firebase_project_id},
        )


def get_firestore_client() -> FirestoreClient:
    app = get_firebase_app()
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        settings = get_settings()
        return FirestoreClient(
            project=settings.firebase_project_id,
            credentials=AnonymousCredentials(),  # type: ignore[no-untyped-call]
        )
    client: FirestoreClient = fb_firestore.client(app=app)
    return client


def verify_firebase_id_token(id_token: str) -> dict[str, Any]:
    """Verify a real Firebase ID token via Firebase Admin SDK (emulator or prod)."""
    app = get_firebase_app()
    claims: dict[str, Any] = fb_auth.verify_id_token(id_token, app=app, check_revoked=False)
    return claims


def set_custom_claims(uid: str, *, org_id: str, role: str) -> None:
    """Attach orgId and role custom claims to a Firebase Auth user."""
    app = get_firebase_app()
    fb_auth.set_custom_user_claims(uid, {"orgId": org_id, "role": role}, app=app)


def create_firebase_user(
    *,
    email: str,
    password: str,
    display_name: str,
    org_id: str,
    role: str,
) -> str:
    """Create a Firebase Auth user and immediately assign org custom claims."""
    app = get_firebase_app()
    user_record = fb_auth.create_user(
        email=email,
        password=password,
        display_name=display_name,
        app=app,
    )
    fb_auth.set_custom_user_claims(
        user_record.uid,
        {"orgId": org_id, "role": role},
        app=app,
    )
    return str(user_record.uid)
