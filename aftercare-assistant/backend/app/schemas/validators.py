"""字段级严格校验：UTF-16 长度、整数分、真实日期。

契约要求：
- 文本先 trim，长度按 UTF-16 code unit 计算；
- 金额为人民币整数分，拒绝字符串 / 布尔值 / 小数；范围 0–99,999,999；
- 日期为 ``YYYY-MM-DD`` 且必须真实存在。
"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def utf16_len(value: str) -> int:
    """按 UTF-16 code unit 计算长度（中文每字 1，补充平面字符 2）。"""
    return len(value.encode("utf-16-le")) // 2


def trim_text(value: str) -> str:
    """Trim mixed whitespace/BOM edges while preserving the text's interior."""
    return re.sub(r"^[\s\ufeff]+|[\s\ufeff]+$", "", value)


def _make_utf16_validator(min_len: int, max_len: int):
    def _validate(value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("必须是字符串")
        text = trim_text(value)
        length = utf16_len(text)
        if length < min_len:
            raise ValueError(f"长度不足（至少 {min_len} 个字符）")
        if length > max_len:
            raise ValueError(f"长度超限（最多 {max_len} 个字符）")
        return text

    return _validate


def _coerce_price(value: object) -> int:
    if value is None:
        raise ValueError("金额不能为空值")
    if isinstance(value, bool):
        raise ValueError("金额必须为整数分，禁止布尔值")
    if isinstance(value, int):
        return value
    raise ValueError("金额必须为整数分，禁止字符串或小数")


def _coerce_date(value: object) -> date:
    if isinstance(value, str) and _DATE_RE.match(value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError("日期不存在") from exc
    raise ValueError("日期必须为 YYYY-MM-DD 且真实存在")


NameField = Annotated[str, AfterValidator(_make_utf16_validator(1, 60)), Field(json_schema_extra={"minLength": 1, "maxLength": 60})]
Text60 = Annotated[str, AfterValidator(_make_utf16_validator(0, 60)), Field(json_schema_extra={"maxLength": 60})]
QuoteField = Annotated[str, AfterValidator(_make_utf16_validator(0, 500)), Field(json_schema_extra={"maxLength": 500})]
DurationField = Annotated[str, AfterValidator(_make_utf16_validator(0, 120)), Field(json_schema_extra={"maxLength": 120})]

PriceField = Annotated[
    int,
    BeforeValidator(_coerce_price),
    Field(ge=0, le=99_999_999),
]

DateField = Annotated[date, BeforeValidator(_coerce_date)]

RevisionField = Annotated[int, Field(strict=True, ge=1)]
