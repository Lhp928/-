"""物品（Item）及其凭证、时间线的请求/响应模型。"""

from __future__ import annotations

from enum import Enum

from pydantic import Field, model_validator, ConfigDict

from .base import RequestModel, ResponseModel
from .validators import (
    DateField,
    DurationField,
    NameField,
    PriceField,
    QuoteField,
    Text60,
    RevisionField,
)


class Category(str, Enum):
    UNSPECIFIED = "未分类"
    DIGITAL = "数码"
    APPLIANCE = "家电"
    HOME = "家居"
    OTHER = "其他"


class EvidenceFileOut(ResponseModel):
    id: str
    name: str
    kind: str
    mime_type: str
    size_bytes: int
    sha256: str
    uploaded_at: str


class TimelineEventOut(ResponseModel):
    id: str
    date: str
    title: str
    note: str


class Counts(ResponseModel):
    all: int
    pending: int
    confirmed: int


class ItemOut(ResponseModel):
    name: str
    model: str
    category: str
    merchant: str
    price_in_cents: int | None
    purchase_date: str | None
    quote: str
    duration: str
    deadline: str | None
    id: str
    status: str
    source: str
    missing: str
    icon: str
    art: str
    files: list[EvidenceFileOut]
    events: list[TimelineEventOut]
    revision: int
    created_at: str
    updated_at: str


class ItemListData(ResponseModel):
    items: list[ItemOut]
    counts: Counts


class CreateItemRequest(RequestModel):
    name: NameField
    model: Text60 = ""
    category: Category = Category.UNSPECIFIED
    merchant: Text60 = ""
    price_in_cents: PriceField | None = None
    purchase_date: DateField | None = None
    quote: QuoteField = ""


class ItemChanges(RequestModel):
    # Omitted fields use an unset default; explicit null is only legal for price/date.
    model_config = ConfigDict(json_schema_extra={"minProperties": 1})
    name: NameField = Field(default_factory=lambda: None)
    model: Text60 = Field(default_factory=lambda: None)
    category: Category = Field(default_factory=lambda: None)
    merchant: Text60 = Field(default_factory=lambda: None)
    price_in_cents: PriceField | None = None
    purchase_date: DateField | None = None
    quote: QuoteField = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _nonempty(self):
        if not self.model_fields_set:
            raise ValueError("changes 必须包含至少一个修改字段")
        return self


class PatchItemRequest(RequestModel):
    expected_revision: RevisionField
    changes: ItemChanges


class DeleteItemRequest(RequestModel):
    expected_revision: RevisionField


class DeleteItemData(ResponseModel):
    deleted_item_id: str
