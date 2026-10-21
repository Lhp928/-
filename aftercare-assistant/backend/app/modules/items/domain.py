"""物品领域规则（纯函数，无 IO、无 HTTP）。

- 状态 / 来源 / 图标常量；
- 可修改字段集合（PATCH 仅七个基础字段）；
- 变更归一化与"是否有实际变化"判定；
- 事件标题常量（仅记录真实发生的操作）。
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

STATUS_PENDING = "pending"
STATUS_CONFIRMED = "confirmed"

SOURCE_MANUAL = "manual"
SOURCE_SAMPLE = "sample"

DEFAULT_ICON = "package"
DEFAULT_ART = "generic"
DEFAULT_CATEGORY = "未分类"
DEFAULT_MISSING = ""

EVENT_UPLOAD = "上传凭证"
EVENT_DELETE = "删除凭证"
EVENT_EDIT = "修改档案"
EVENT_CONFIRM = "用户核对信息"

PATCHABLE_FIELDS = (
    "name",
    "model",
    "category",
    "merchant",
    "price_in_cents",
    "purchase_date",
    "quote",
)

CONFIRMABLE_FIELDS = (
    "name",
    "model",
    "category",
    "merchant",
    "price_in_cents",
    "purchase_date",
    "quote",
    "duration",
    "deadline",
)

ITEM_LIMIT = 500


def encode_value(value: Any) -> Any:
    """把领域值编码为可入库的标量（日期/枚举 -> 字符串）。"""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


def normalize_changes(changes: dict[str, Any]) -> dict[str, Any]:
    """仅保留可修改字段并编码为入库值。"""
    normalized: dict[str, Any] = {}
    for field in PATCHABLE_FIELDS:
        if field in changes:
            normalized[field] = encode_value(changes[field])
    return normalized


def has_change(current: dict[str, Any], normalized: dict[str, Any]) -> bool:
    """判断归一化后的变更是否存在实际字段差异。"""
    for field, target in normalized.items():
        if current.get(field) != target:
            return True
    return False
