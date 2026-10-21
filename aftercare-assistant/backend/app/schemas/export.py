"""导出任务相关模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import field_validator

from .base import RequestModel, ResponseModel
from .extraction import JobErrorOut
from .validators import RevisionField


class ExportRequest(RequestModel):
    expected_revision: RevisionField
    format: Literal["zip"]

    @field_validator("format")
    @classmethod
    def _zip_only(cls, value: str) -> str:
        if value != "zip":
            raise ValueError("仅支持 zip 格式")
        return value


class ExportJobOut(ResponseModel):
    id: str
    item_id: str
    item_revision: int
    status: Literal["queued", "processing", "succeeded", "failed"]
    error: JobErrorOut | None = None
    created_at: str
    updated_at: str
    expires_at: str | None = None
