"""时间工具：UTC 时间戳与 Asia/Shanghai 当天。

Asia/Shanghai 无夏令时，使用固定 UTC+8 偏移，避免依赖系统 tz 数据库。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

UTC = timezone.utc
SHANGHAI = timezone(timedelta(hours=8))


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_rfc3339_z(value: datetime) -> str:
    """输出契约要求的带时区 RFC 3339 时间戳（UTC ``Z``）。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC).replace(microsecond=0)
    return value.isoformat().replace("+00:00", "Z")


def parse_rfc3339(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def shanghai_today() -> date:
    return datetime.now(SHANGHAI).date()