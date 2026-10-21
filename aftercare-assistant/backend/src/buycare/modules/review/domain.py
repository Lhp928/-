"""review 模块的领域数据对象（纯数据，无 IO、无第三方依赖）。

严格对齐 docs/core_architecture.md 第 4.5 节契约。
允许单向引用 extraction.domain 的数据类（CandidateValue）作为协作 DTO。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from ..extraction.domain import CandidateValue


def _json_safe(value: Any) -> Any:
    """把域值转换为可 JSON 序列化的原始值。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _parse_datetime(value: Any) -> datetime:
    """把 ISO 8601 字符串或 datetime 还原为 datetime。"""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise ValueError(f"无法解析时间戳：{value!r}")


class ConfirmationSource(Enum):
    """确认项来源标记。"""

    EXTRACTED_CONFIRMED = "extracted_confirmed"
    MANUAL_INPUT = "manual_input"


@dataclass
class ReviewItem:
    """待核对的单个字段（供用户勾选/编辑）。"""

    name: str
    value: Any | None
    status: str  # 沿用候选状态（CandidateStatus.value）
    source_evidence_id: str | None
    source_block_id: str | None
    quote: str | None
    reason: str | None
    alternatives: list[CandidateValue] = field(default_factory=list)
    selected: bool = False
    source: ConfirmationSource | None = None

    def to_primitive(self) -> dict:
        return {
            "name": self.name,
            "value": _json_safe(self.value),
            "status": self.status,
            "source_evidence_id": self.source_evidence_id,
            "source_block_id": self.source_block_id,
            "quote": self.quote,
            "reason": self.reason,
            "alternatives": [a.to_primitive() for a in self.alternatives],
            "selected": self.selected,
            "source": self.source.value if self.source is not None else None,
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "ReviewItem":
        raw_source = d.get("source")
        return cls(
            name=d["name"],
            value=d.get("value"),
            status=d["status"],
            source_evidence_id=d.get("source_evidence_id"),
            source_block_id=d.get("source_block_id"),
            quote=d.get("quote"),
            reason=d.get("reason"),
            alternatives=[CandidateValue.from_primitive(a) for a in d.get("alternatives", [])],
            selected=bool(d.get("selected", False)),
            source=ConfirmationSource(raw_source) if raw_source is not None else None,
        )


@dataclass
class ReviewDraft:
    """待核对草稿（可落盘、可回读）。"""

    draft_id: str
    dossier_id: str
    base_version: int
    items: list[ReviewItem]
    created_at: datetime

    def to_primitive(self) -> dict:
        return {
            "draft_id": self.draft_id,
            "dossier_id": self.dossier_id,
            "base_version": self.base_version,
            "items": [item.to_primitive() for item in self.items],
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "ReviewDraft":
        return cls(
            draft_id=d["draft_id"],
            dossier_id=d["dossier_id"],
            base_version=int(d["base_version"]),
            items=[ReviewItem.from_primitive(item) for item in d.get("items", [])],
            created_at=_parse_datetime(d["created_at"]),
        )


@dataclass
class ConfirmedItem:
    """用户已确认的单个字段。"""

    name: str
    value: Any
    source: ConfirmationSource
    source_evidence_id: str | None
    source_block_id: str | None
    quote: str | None
    confirmed_at: datetime

    def to_primitive(self) -> dict:
        return {
            "name": self.name,
            "value": _json_safe(self.value),
            "source": self.source.value,
            "source_evidence_id": self.source_evidence_id,
            "source_block_id": self.source_block_id,
            "quote": self.quote,
            "confirmed_at": self.confirmed_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "ConfirmedItem":
        return cls(
            name=d["name"],
            value=d.get("value"),
            source=ConfirmationSource(d["source"]),
            source_evidence_id=d.get("source_evidence_id"),
            source_block_id=d.get("source_block_id"),
            quote=d.get("quote"),
            confirmed_at=_parse_datetime(d["confirmed_at"]),
        )


@dataclass
class ConfirmationRecord:
    """一次确认提交的完整记录（含版本号）。"""

    confirmation_id: str
    dossier_id: str
    base_version: int
    new_version: int
    items: list[ConfirmedItem]
    submitted_at: datetime

    def to_primitive(self) -> dict:
        return {
            "confirmation_id": self.confirmation_id,
            "dossier_id": self.dossier_id,
            "base_version": self.base_version,
            "new_version": self.new_version,
            "items": [item.to_primitive() for item in self.items],
            "submitted_at": self.submitted_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "ConfirmationRecord":
        return cls(
            confirmation_id=d["confirmation_id"],
            dossier_id=d["dossier_id"],
            base_version=int(d["base_version"]),
            new_version=int(d["new_version"]),
            items=[ConfirmedItem.from_primitive(item) for item in d.get("items", [])],
            submitted_at=_parse_datetime(d["submitted_at"]),
        )