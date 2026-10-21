"""通用信封与错误结构。"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import Field

from .base import ResponseModel

T = TypeVar("T")


class Envelope(ResponseModel, Generic[T]):
    data: T
    request_id: str = Field(min_length=1, max_length=128)


class ErrorDetail(ResponseModel):
    code: str
    message: str
    field_errors: dict[str, str]
    details: dict[str, Any]


class ErrorEnvelope(ResponseModel):
    error: ErrorDetail
    request_id: str = Field(min_length=1, max_length=128)


class HealthData(ResponseModel):
    status: str
    database: str
