"""Authentication & strict custom-claim org/role dependencies."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from fastapi import Depends, Header, status

from app.core.exceptions import AppError
from app.core.firebase import verify_firebase_id_token
from app.core.schemas import CamelModel


class UserRole(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    EMPLOYEE = "employee"


class AuthenticatedUser(CamelModel):
    uid: str
    email: str | None = None
    org_id: str | None = None
    role: UserRole | None = None


class OrgContext(CamelModel):
    uid: str
    email: str | None = None
    org_id: str
    role: UserRole


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="MISSING_AUTH_HEADER",
            message="Authorization: Bearer <token> header is required",
        )
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_AUTH_HEADER",
            message="Authorization header must use Bearer scheme",
        )
    return parts[1].strip()


def get_verified_user(
    authorization: str | None = Header(default=None),
) -> AuthenticatedUser:
    token = _extract_bearer_token(authorization)
    try:
        claims = verify_firebase_id_token(token)
    except Exception as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_FIREBASE_TOKEN",
            message="Failed to verify Firebase ID token",
            details={"reason": type(exc).__name__},
        ) from exc

    uid = claims.get("uid") or claims.get("sub")
    if not isinstance(uid, str) or not uid:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_FIREBASE_TOKEN",
            message="Verified token does not contain a valid uid",
        )

    org_id_raw = claims.get("orgId")
    role_raw = claims.get("role")
    role: UserRole | None = None
    if isinstance(role_raw, str):
        try:
            role = UserRole(role_raw)
        except ValueError:
            role = None

    return AuthenticatedUser(
        uid=uid,
        email=claims.get("email") if isinstance(claims.get("email"), str) else None,
        org_id=org_id_raw if isinstance(org_id_raw, str) and org_id_raw else None,
        role=role,
    )


def get_org_context(
    user: AuthenticatedUser = Depends(get_verified_user),
) -> OrgContext:
    if not user.org_id or user.role is None:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ORG_CLAIM_REQUIRED",
            message="Verified Firebase token is missing orgId or role custom claims",
        )
    return OrgContext(
        uid=user.uid,
        email=user.email,
        org_id=user.org_id,
        role=user.role,
    )


def require_roles(*allowed: UserRole) -> Callable[[OrgContext], OrgContext]:
    allowed_set = set(allowed)

    def _dependency(ctx: OrgContext = Depends(get_org_context)) -> OrgContext:
        if ctx.role not in allowed_set:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="INSUFFICIENT_ROLE",
                message=f"Role '{ctx.role.value}' is not authorized for this action",
            )
        return ctx

    return _dependency
