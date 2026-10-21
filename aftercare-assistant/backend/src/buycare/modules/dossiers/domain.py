"""dossiers 域模型（契约 4.2）。

序列化约定：
- 金额：内存 ``Decimal``，落盘明确字符串 ``{"amount": "1299.00", "currency": "CNY"}``；
- 日期：落盘 ISO ``YYYY-MM-DD``；时间戳：ISO 8601；
- 下单 / 支付 / 签收等语义日期分开保存，绝不合并为单个 ``purchase_date``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any


class DateKind(Enum):
    """语义日期类型。"""

    ORDER = "ORDER"
    PAYMENT = "PAYMENT"
    DELIVERY = "DELIVERY"
    STATED_EXPIRY = "STATED_EXPIRY"


# 已确认事实来源取值（与 review 的 ConfirmationSource 语义一致）
SOURCE_EXTRACTED_CONFIRMED = "extracted_confirmed"
SOURCE_MANUAL_INPUT = "manual_input"


def _encode_value(value: Any) -> Any:
    """把已确认事实的值编码为 JSON 友好结构（带类型标记，保证往返不丢类型）。"""
    if isinstance(value, Decimal):
        return {"__type__": "decimal", "value": str(value)}
    if isinstance(value, datetime):
        return {"__type__": "datetime", "value": value.isoformat()}
    if isinstance(value, date):  # 注意：datetime 是 date 的子类，须先判断 datetime
        return {"__type__": "date", "value": value.isoformat()}
    return value


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict) and "__type__" in value:
        marker = value.get("__type__")
        payload = value.get("value")
        if marker == "decimal":
            return Decimal(payload)
        if marker == "datetime":
            return datetime.fromisoformat(payload)
        if marker == "date":
            return date.fromisoformat(payload)
    return value


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str = "CNY"

    def to_primitive(self) -> dict:
        return {"amount": str(self.amount), "currency": self.currency}

    @classmethod
    def from_primitive(cls, data: dict) -> "Money":
        return cls(amount=Decimal(str(data["amount"])), currency=data.get("currency", "CNY"))


@dataclass(frozen=True)
class SemanticDate:
    """带来源的语义日期。``kind`` 区分下单 / 支付 / 签收 / 明示到期。"""

    kind: DateKind
    value: date
    source: str

    def to_primitive(self) -> dict:
        return {"kind": self.kind.value, "value": self.value.isoformat(), "source": self.source}

    @classmethod
    def from_primitive(cls, data: dict) -> "SemanticDate":
        return cls(
            kind=DateKind(data["kind"]),
            value=date.fromisoformat(data["value"]),
            source=data["source"],
        )


@dataclass(frozen=True)
class ConfirmedFact:
    """用户已确认的事实；可被新确认覆盖，但绝不被重新提取覆盖。"""

    name: str
    value: Any
    source: str  # "extracted_confirmed" | "manual_input"
    source_evidence_id: str | None
    source_block_id: str | None
    quote: str | None
    confirmed_at: datetime

    def to_primitive(self) -> dict:
        return {
            "name": self.name,
            "value": _encode_value(self.value),
            "source": self.source,
            "source_evidence_id": self.source_evidence_id,
            "source_block_id": self.source_block_id,
            "quote": self.quote,
            "confirmed_at": self.confirmed_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, data: dict) -> "ConfirmedFact":
        return cls(
            name=data["name"],
            value=_decode_value(data.get("value")),
            source=data["source"],
            source_evidence_id=data.get("source_evidence_id"),
            source_block_id=data.get("source_block_id"),
            quote=data.get("quote"),
            confirmed_at=datetime.fromisoformat(data["confirmed_at"]),
        )


@dataclass(frozen=True)
class VersionInfo:
    """确认版本信息。初始（未确认）版本为 0，与 review.current_version 对齐。"""

    version: int
    updated_at: datetime

    def to_primitive(self) -> dict:
        return {"version": self.version, "updated_at": self.updated_at.isoformat()}

    @classmethod
    def from_primitive(cls, data: dict) -> "VersionInfo":
        return cls(version=int(data["version"]), updated_at=datetime.fromisoformat(data["updated_at"]))


@dataclass
class Dossier:
    """购买档案聚合。"""

    dossier_id: str
    product_name: str
    merchant: str | None
    channel: str | None
    amount: Money | None
    dates: list[SemanticDate]  # 下单 / 支付 / 签收分开，不合并
    facts: dict[str, ConfirmedFact]  # 已确认事实
    version: VersionInfo
    evidence_ids: list[str]
    deadline_result_ref: str | None
    created_at: datetime

    def to_primitive(self) -> dict:
        return {
            "dossier_id": self.dossier_id,
            "product_name": self.product_name,
            "merchant": self.merchant,
            "channel": self.channel,
            "amount": self.amount.to_primitive() if self.amount is not None else None,
            "dates": [d.to_primitive() for d in self.dates],
            "facts": {name: fact.to_primitive() for name, fact in self.facts.items()},
            "version": self.version.to_primitive(),
            "evidence_ids": list(self.evidence_ids),
            "deadline_result_ref": self.deadline_result_ref,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, data: dict) -> "Dossier":
        amount_raw = data.get("amount")
        return cls(
            dossier_id=data["dossier_id"],
            product_name=data["product_name"],
            merchant=data.get("merchant"),
            channel=data.get("channel"),
            amount=Money.from_primitive(amount_raw) if amount_raw is not None else None,
            dates=[SemanticDate.from_primitive(d) for d in data.get("dates", [])],
            facts={name: ConfirmedFact.from_primitive(f) for name, f in data.get("facts", {}).items()},
            version=VersionInfo.from_primitive(data["version"]),
            evidence_ids=list(data.get("evidence_ids", [])),
            deadline_result_ref=data.get("deadline_result_ref"),
            created_at=datetime.fromisoformat(data["created_at"]),
        )