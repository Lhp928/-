"""期限规则模块（纯业务规则，零外部依赖，可独立测试）。

公开 API 仅限下列符号；模块内部不 import adapters / OCR / LLM / 存储，也不做 IO。
"""

from __future__ import annotations

from .domain import (
    DeadlineInput,
    DeadlineResult,
    DeadlineStatus,
    DeadlineType,
    DurationUnit,
    StartBasis,
)
from .rules import add_months, add_years, compute_due_date
from .service import DeadlineService

__all__ = [
    "DeadlineInput",
    "DeadlineResult",
    "DeadlineStatus",
    "DeadlineType",
    "DurationUnit",
    "StartBasis",
    "add_months",
    "add_years",
    "compute_due_date",
    "DeadlineService",
]