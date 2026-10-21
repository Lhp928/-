"""人工核对（confirm）模型。"""

from __future__ import annotations

from pydantic import Field, field_validator

from .base import RequestModel
from .item import Category
from .validators import (
    DateField,
    DurationField,
    NameField,
    PriceField,
    QuoteField,
    Text60,
    RevisionField,
)

_USED_FIELD_ENUM = [
    "name",
    "model",
    "category",
    "merchant",
    "priceInCents",
    "purchaseDate",
    "quote",
    "duration",
    "deadline",
]


class ConfirmFields(RequestModel):
    name: NameField
    model: Text60
    category: Category
    merchant: Text60
    price_in_cents: PriceField | None
    purchase_date: DateField | None
    quote: QuoteField
    duration: DurationField
    deadline: DateField | None


class ConfirmRequest(RequestModel):
    expected_revision: RevisionField
    fields: ConfirmFields
    extraction_job_id: str | None = None
    used_suggestion_fields: list[str] = Field(default_factory=list)

    def used_fields(self) -> list[str]:
        return list(self.used_suggestion_fields)

    @field_validator("used_suggestion_fields")
    @classmethod
    def _validate_used(cls, value: list[str]) -> list[str]:
        from .extraction import EXTRACTION_FIELD_NAMES

        unknown = [f for f in value if f not in EXTRACTION_FIELD_NAMES]
        if unknown:
            raise ValueError(f"未知的建议字段：{unknown}")
        if len(set(value)) != len(value):
            raise ValueError("usedSuggestionFields 不能重复")
        return value


USED_SUGGESTION_FIELD_ENUM = _USED_FIELD_ENUM
