"""AI 提取任务相关模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator

from .base import RequestModel, ResponseModel
from .validators import RevisionField

_FIELD_NAMES = (
    "name",
    "model",
    "category",
    "merchant",
    "priceInCents",
    "purchaseDate",
    "quote",
    "duration",
    "deadline",
)


class ExtractionRequest(RequestModel):
    expected_revision: RevisionField
    file_ids: list[str] = Field(min_length=1, max_length=5)

    @field_validator("file_ids")
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("fileIds 不能重复")
        for item in value:
            if not (1 <= len(item) <= 128):
                raise ValueError("fileId 长度必须在 1–128 之间")
        return value


class EvidenceReference(ResponseModel):
    file_id: str
    quote: str


class FieldCandidate(ResponseModel):
    value: Any | None = None
    evidence: list[EvidenceReference] = Field(default_factory=list)


class ExtractionFields(ResponseModel):
    name: FieldCandidate
    model: FieldCandidate
    category: FieldCandidate
    merchant: FieldCandidate
    price_in_cents: FieldCandidate
    purchase_date: FieldCandidate
    quote: FieldCandidate
    duration: FieldCandidate
    deadline: FieldCandidate


class ExtractionResultOut(ResponseModel):
    fields: ExtractionFields
    warnings: list[str]


class JobErrorOut(ResponseModel):
    code: str
    message: str


class ExtractionJobOut(ResponseModel):
    id: str
    item_id: str
    item_revision: int
    status: Literal["queued", "processing", "succeeded", "failed"]
    result: ExtractionResultOut | None = None
    error: JobErrorOut | None = None
    created_at: str
    updated_at: str


EXTRACTION_FIELD_NAMES = _FIELD_NAMES
