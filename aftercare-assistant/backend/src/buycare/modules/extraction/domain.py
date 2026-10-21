"""extraction 模块的领域数据对象（纯数据，无 IO、无第三方依赖）。

严格对齐 docs/core_architecture.md 第 4.4 节契约。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

# ---------------------------------------------------------------------------
# 字段名常量（契约 4.4）
# ---------------------------------------------------------------------------
FIELD_PRODUCT_NAME = "product_name"
FIELD_PRODUCT_MODEL = "product_model"
FIELD_MERCHANT = "merchant"
FIELD_AMOUNT = "amount"
FIELD_ORDER_DATE = "order_date"
FIELD_PAYMENT_DATE = "payment_date"
FIELD_DELIVERY_DATE = "delivery_date"
FIELD_STATED_EXPIRY_DATE = "stated_expiry_date"
FIELD_WARRANTY_DURATION_VALUE = "warranty_duration_value"
FIELD_WARRANTY_DURATION_UNIT = "warranty_duration_unit"
FIELD_WARRANTY_START_DATE = "warranty_start_date"
FIELD_WARRANTY_START_BASIS = "warranty_start_basis"
FIELD_MERCHANT_COMMITMENT = "merchant_commitment"
FIELD_COMMITMENT_CONDITIONS = "commitment_conditions"

#: 契约规定的全部合法字段名（顺序即展示顺序）。
ALL_FIELD_NAMES: tuple[str, ...] = (
    FIELD_PRODUCT_NAME,
    FIELD_PRODUCT_MODEL,
    FIELD_MERCHANT,
    FIELD_AMOUNT,
    FIELD_ORDER_DATE,
    FIELD_PAYMENT_DATE,
    FIELD_DELIVERY_DATE,
    FIELD_STATED_EXPIRY_DATE,
    FIELD_WARRANTY_DURATION_VALUE,
    FIELD_WARRANTY_DURATION_UNIT,
    FIELD_WARRANTY_START_DATE,
    FIELD_WARRANTY_START_BASIS,
    FIELD_MERCHANT_COMMITMENT,
    FIELD_COMMITMENT_CONDITIONS,
)

# 商品类型是推断提示，不加入上面的原文事实字段。
OCR_CATEGORY_NAMES: tuple[str, ...] = ("未分类", "数码", "家电", "家居", "其他")
POLICY_KINDS: tuple[str, ...] = ("return", "price_protection", "other")

#: 需要能被解析为日期的字段。
DATE_FIELD_NAMES: frozenset[str] = frozenset(
    {
        FIELD_ORDER_DATE,
        FIELD_PAYMENT_DATE,
        FIELD_DELIVERY_DATE,
        FIELD_STATED_EXPIRY_DATE,
        FIELD_WARRANTY_START_DATE,
    }
)


class CandidateStatus(Enum):
    """候选字段状态。"""

    PENDING = "PENDING"
    MISSING = "MISSING"
    CONFLICT = "CONFLICT"


def _json_safe(value: Any) -> Any:
    """把域值转换为可 JSON 序列化的原始值（金额->字符串，日期->ISO 字符串）。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)


@dataclass(frozen=True)
class TextBlock:
    """OCR 识别出的一个文本块（像素坐标 + 定位分数）。"""

    evidence_id: str
    text_block_id: str
    text: str
    box: tuple[float, float, float, float]  # x1, y1, x2, y2
    score: float  # 仅作定位参考，不是真实性评分
    image_width: int
    image_height: int
    coord_version: str

    def to_primitive(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "text_block_id": self.text_block_id,
            "text": self.text,
            "box": list(self.box),
            "score": self.score,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "coord_version": self.coord_version,
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "TextBlock":
        return cls(
            evidence_id=d["evidence_id"],
            text_block_id=d["text_block_id"],
            text=d["text"],
            box=tuple(float(x) for x in d["box"]),  # type: ignore[arg-type]
            score=float(d["score"]),
            image_width=int(d["image_width"]),
            image_height=int(d["image_height"]),
            coord_version=d["coord_version"],
        )


@dataclass(frozen=True)
class OcrResult:
    """单张凭证图片的 OCR 结果。"""

    evidence_id: str
    blocks: list[TextBlock] = field(default_factory=list)
    category_hint: CandidateValue | None = None

    def to_primitive(self) -> dict:
        result = {
            "evidence_id": self.evidence_id,
            "blocks": [b.to_primitive() for b in self.blocks],
        }
        if self.category_hint is not None:
            result["category_hint"] = self.category_hint.to_primitive()
        return result

    @classmethod
    def from_primitive(cls, d: dict) -> "OcrResult":
        return cls(
            evidence_id=d["evidence_id"],
            blocks=[TextBlock.from_primitive(b) for b in d.get("blocks", [])],
            category_hint=CandidateValue.from_primitive(d["category_hint"])
            if isinstance(d.get("category_hint"), dict) else None,
        )


@dataclass(frozen=True)
class CandidateValue:
    """候选字段的一个来源取值（用于冲突保留）。"""

    value: Any
    source_evidence_id: str | None = None
    source_block_id: str | None = None
    quote: str | None = None

    def to_primitive(self) -> dict:
        return {
            "value": _json_safe(self.value),
            "source_evidence_id": self.source_evidence_id,
            "source_block_id": self.source_block_id,
            "quote": self.quote,
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "CandidateValue":
        return cls(
            value=d.get("value"),
            source_evidence_id=d.get("source_evidence_id"),
            source_block_id=d.get("source_block_id"),
            quote=d.get("quote"),
        )


@dataclass
class CandidateField:
    """一个待核验的候选字段。"""

    name: str
    status: CandidateStatus
    value: Any | None = None
    source_evidence_id: str | None = None
    source_block_id: str | None = None
    quote: str | None = None
    reason: str | None = None
    alternatives: list[CandidateValue] = field(default_factory=list)

    def to_primitive(self) -> dict:
        return {
            "name": self.name,
            "status": self.status.value,
            "value": _json_safe(self.value),
            "source_evidence_id": self.source_evidence_id,
            "source_block_id": self.source_block_id,
            "quote": self.quote,
            "reason": self.reason,
            "alternatives": [a.to_primitive() for a in self.alternatives],
        }

    @classmethod
    def from_primitive(cls, d: dict) -> "CandidateField":
        return cls(
            name=d["name"],
            status=CandidateStatus(d["status"]),
            value=d.get("value"),
            source_evidence_id=d.get("source_evidence_id"),
            source_block_id=d.get("source_block_id"),
            quote=d.get("quote"),
            reason=d.get("reason"),
            alternatives=[CandidateValue.from_primitive(a) for a in d.get("alternatives", [])],
        )


@dataclass
class PolicyCandidate:
    """One policy and its separately sourced conditions; not a calculated right."""

    kind: str
    status: CandidateStatus
    statements: list[CandidateValue] = field(default_factory=list)
    conditions: list[CandidateValue] = field(default_factory=list)
    reason: str | None = None

    def to_primitive(self) -> dict:
        return {"kind": self.kind, "status": self.status.value,
                "statements": [part.to_primitive() for part in self.statements],
                "conditions": [part.to_primitive() for part in self.conditions], "reason": self.reason}

    @classmethod
    def from_primitive(cls, d: dict) -> "PolicyCandidate":
        return cls(d["kind"], CandidateStatus(d["status"]),
                   [CandidateValue.from_primitive(part) for part in d.get("statements", [])],
                   [CandidateValue.from_primitive(part) for part in d.get("conditions", [])],
                   d.get("reason"))


@dataclass
class ExtractionResult:
    """一次提取的汇总结果。"""

    dossier_id: str
    evidence_ids: list[str]
    fields: list[CandidateField]
    verified: bool
    notes: list[str] = field(default_factory=list)
    category_hints: list[CandidateValue] = field(default_factory=list)
    # None means an older provider/record: only then may HTTP use legacy facts.
    # [] means policies were explicitly supplied but no policy was found.
    policy_candidates: list[PolicyCandidate] | None = None

    def field_map(self) -> dict[str, CandidateField]:
        return {f.name: f for f in self.fields}

    def get_field(self, name: str) -> CandidateField | None:
        for f in self.fields:
            if f.name == name:
                return f
        return None

    def to_primitive(self) -> dict:
        result = {
            "dossier_id": self.dossier_id,
            "evidence_ids": list(self.evidence_ids),
            "fields": [f.to_primitive() for f in self.fields],
            "verified": self.verified,
            "notes": list(self.notes),
        }
        if self.category_hints:
            result["category_hints"] = [hint.to_primitive() for hint in self.category_hints]
        if self.policy_candidates is not None:
            result["policy_candidates"] = [policy.to_primitive() for policy in self.policy_candidates]
        return result

    @classmethod
    def from_primitive(cls, d: dict) -> "ExtractionResult":
        return cls(
            dossier_id=d["dossier_id"],
            evidence_ids=list(d.get("evidence_ids", [])),
            fields=[CandidateField.from_primitive(f) for f in d.get("fields", [])],
            verified=bool(d.get("verified", False)),
            notes=list(d.get("notes", [])),
            category_hints=[CandidateValue.from_primitive(hint) for hint in d.get("category_hints", [])],
            policy_candidates=[PolicyCandidate.from_primitive(policy) for policy in d["policy_candidates"]]
            if d.get("policy_candidates") is not None else None,
        )
