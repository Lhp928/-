"""期限规则模块的领域模型。

严格对齐 ``docs/core_architecture.md`` 第 4.6 节。

本模块为**纯数据类 + 纯规则**，零外部依赖：
只依赖 Python 标准库，不 import adapters / OCR / LLM / 存储，不做任何 IO。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any


class DeadlineType(str, Enum):
    """期限类型的语义来源。"""

    EXPLICIT_EXPIRY = "EXPLICIT_EXPIRY"  # 凭证上已确认的明确到期日
    MANUAL_EXPIRY = "MANUAL_EXPIRY"      # 用户手动设置的到期日
    DURATION = "DURATION"                # 由起算日 + 时长推算


class DurationUnit(str, Enum):
    """期限时长单位。1 个月 != 30 天，按自然月 / 自然年推进。"""

    DAY = "DAY"
    MONTH = "MONTH"
    YEAR = "YEAR"


class StartBasis(str, Enum):
    """起算基准。"""

    SAME_DAY = "SAME_DAY"  # 当天计入
    NEXT_DAY = "NEXT_DAY"  # 次日起算


class DeadlineStatus(str, Enum):
    """计算结果状态。"""

    RESOLVED = "RESOLVED"  # 已产出确定到期日
    PENDING = "PENDING"    # 条件不足，不产出确定日期


@dataclass
class DeadlineInput:
    """期限计算输入。

    由 ``application`` 依据"已确认事实"组装后传入，业务模块不自行猜测。
    """

    dossier_id: str
    confirmation_version: int
    deadline_type: DeadlineType
    explicit_date: date | None = None          # EXPLICIT_EXPIRY / MANUAL_EXPIRY 使用
    start_date: date | None = None             # DURATION 使用
    duration_quantity: int | None = None
    duration_unit: DurationUnit | None = None
    start_basis: StartBasis = StartBasis.SAME_DAY
    source: str = ""


@dataclass
class DeadlineResult:
    """期限计算结果。

    硬性约束：``due_date`` 与 ``pending_reason`` 互斥——
    ``RESOLVED`` 时给出 ``due_date``，``PENDING`` 时 ``due_date`` 必为 ``None``。
    结果**仅含日期**，不含具体时刻，也不构成任何法律裁定。
    """

    dossier_id: str
    deadline_type: DeadlineType
    status: DeadlineStatus
    due_date: date | None
    start_basis: StartBasis | None
    duration_quantity: int | None
    duration_unit: DurationUnit | None
    pending_reason: str | None
    source: str
    confirmation_version: int

    def to_primitive(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的 dict（纯转换，无 IO）。

        日期使用 ISO ``YYYY-MM-DD``，枚举输出其字符串值。
        """
        return {
            "dossier_id": self.dossier_id,
            "deadline_type": self.deadline_type.value,
            "status": self.status.value,
            "due_date": self.due_date.isoformat() if self.due_date is not None else None,
            "start_basis": self.start_basis.value if self.start_basis is not None else None,
            "duration_quantity": self.duration_quantity,
            "duration_unit": self.duration_unit.value if self.duration_unit is not None else None,
            "pending_reason": self.pending_reason,
            "source": self.source,
            "confirmation_version": self.confirmation_version,
        }