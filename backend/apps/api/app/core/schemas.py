"""Core API schemas: camelCase base model, single response envelope, and error model."""

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from optimizer.contracts import DataSource

__all__ = [
    "ApiErrorDetail",
    "ApiErrorResponse",
    "ApiResponse",
    "CamelModel",
    "DataSource",
    "ResponseMeta",
]


class CamelModel(BaseModel):
    """Base schema enforcing camelCase JSON serialization across all endpoints."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class ResponseMeta(CamelModel):
    request_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))


class ApiErrorDetail(CamelModel):
    code: str
    message: str
    details: dict[str, Any] | list[Any] | None = None


class ApiResponse[T](CamelModel):
    ok: Literal[True] = True
    data: T
    meta: ResponseMeta


class ApiErrorResponse(CamelModel):
    ok: Literal[False] = False
    error: ApiErrorDetail
    meta: ResponseMeta
