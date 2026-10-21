"""期限计算的纯函数规则层。

无副作用、无 IO、零外部依赖；严格遵循 ``docs/core_architecture.md`` 第 4.6 节的计算约定：

- 天：``SAME_DAY`` 到期日 = ``start + (N-1)`` 天；``NEXT_DAY`` 先取基准日 ``start + 1``，
  到期日 = ``基准日 + (N-1)`` 天。
- 月：``add_months(基准日, N)``；目标月无该日时取该月最后一天
  （``1/31 + 1M -> 2/28`` 或闰年 ``2/29``）。
- 年：``add_years(基准日, N)``；``2/29 + N`` 年且目标年非闰年时取 ``2/28``。
- 1 个月 != 30 天；不自动套用"七日无理由退货"；不输出法律裁定。
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from .domain import (
    DeadlineInput,
    DeadlineResult,
    DeadlineStatus,
    DeadlineType,
    DurationUnit,
    StartBasis,
)

# EXPLICIT_EXPIRY 与 MANUAL_EXPIRY 的计算语义一致：直接采用已给定的明确到期日。
_EXPLICIT_TYPES = (DeadlineType.EXPLICIT_EXPIRY, DeadlineType.MANUAL_EXPIRY)


def add_months(d: date, months: int) -> date:
    """在 ``d`` 上增加（可为负，即减少）``months`` 个自然月。

    目标月不存在 ``d.day`` 时退到该月最后一天：
    ``2025-01-31 + 1M -> 2025-02-28``，``2024-01-31 + 1M -> 2024-02-29``。
    """
    if not isinstance(d, date):
        raise TypeError("d 必须是 datetime.date")
    if isinstance(months, bool) or not isinstance(months, int):
        raise TypeError("months 必须是整数")

    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def add_years(d: date, years: int) -> date:
    """在 ``d`` 上增加（可为负，即减少）``years`` 个自然年。

    ``2024-02-29 + 1Y -> 2025-02-28``（目标年非闰年，退到 2/28）。
    """
    if not isinstance(d, date):
        raise TypeError("d 必须是 datetime.date")
    if isinstance(years, bool) or not isinstance(years, int):
        raise TypeError("years 必须是整数")

    year = d.year + years
    last_day = calendar.monthrange(year, d.month)[1]
    return date(year, d.month, min(d.day, last_day))


def compute_due_date(inp: DeadlineInput) -> DeadlineResult:
    """计算到期日。

    缺失关键条件时返回 ``PENDING`` 且 ``due_date=None``，绝不猜测、绝不产出确定日期。
    非法输入（期限数量非正、单位与类型不匹配、起算基准非法）同样返回 ``PENDING``。
    """
    deadline_type = inp.deadline_type
    if deadline_type in _EXPLICIT_TYPES:
        return _resolve_explicit(inp)
    if deadline_type == DeadlineType.DURATION:
        return _resolve_duration(inp)
    return _pending(inp, f"未知期限类型: {deadline_type!r}")


def _resolve_explicit(inp: DeadlineInput) -> DeadlineResult:
    """EXPLICIT_EXPIRY / MANUAL_EXPIRY：直接采用已给定的明确到期日。"""
    if inp.explicit_date is None:
        return _pending(inp, "缺少已确认的明确到期日期 explicit_date")
    return DeadlineResult(
        dossier_id=inp.dossier_id,
        deadline_type=inp.deadline_type,
        status=DeadlineStatus.RESOLVED,
        due_date=inp.explicit_date,
        start_basis=None,          # 明确到期日与起算基准无关
        duration_quantity=None,
        duration_unit=None,
        pending_reason=None,
        source=inp.source,
        confirmation_version=inp.confirmation_version,
    )


def _resolve_duration(inp: DeadlineInput) -> DeadlineResult:
    """DURATION：基准日 + (N-1) 天 / add_months / add_years。"""
    if inp.start_date is None:
        return _pending(inp, "缺少起算日期 start_date")

    quantity = inp.duration_quantity
    if quantity is None:
        return _pending(inp, "缺少期限数量 duration_quantity")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        return _pending(inp, "期限数量必须为正整数")

    if inp.duration_unit is None:
        return _pending(inp, "缺少期限单位 duration_unit")
    if not isinstance(inp.duration_unit, DurationUnit):
        return _pending(inp, "期限单位与期限类型不匹配")

    base = _resolve_base(inp.start_date, inp.start_basis)
    if base is None:
        return _pending(inp, "起算基准 start_basis 非法")

    unit = inp.duration_unit
    if unit == DurationUnit.DAY:
        due = base + timedelta(days=quantity - 1)
    elif unit == DurationUnit.MONTH:
        due = add_months(base, quantity)
    else:  # DurationUnit.YEAR
        due = add_years(base, quantity)

    return DeadlineResult(
        dossier_id=inp.dossier_id,
        deadline_type=inp.deadline_type,
        status=DeadlineStatus.RESOLVED,
        due_date=due,
        start_basis=inp.start_basis,
        duration_quantity=quantity,
        duration_unit=unit,
        pending_reason=None,
        source=inp.source,
        confirmation_version=inp.confirmation_version,
    )


def _resolve_base(start_date: date, start_basis: StartBasis) -> date | None:
    """依据起算基准得到"基准日"；非法基准返回 ``None``。"""
    if start_basis == StartBasis.SAME_DAY:
        return start_date
    if start_basis == StartBasis.NEXT_DAY:
        return start_date + timedelta(days=1)
    return None


def _pending(inp: DeadlineInput, reason: str) -> DeadlineResult:
    """构造 PENDING 结果，保留输入上下文以供审计，但不产出任何日期。"""
    basis = inp.start_basis
    if not isinstance(basis, StartBasis) or inp.deadline_type != DeadlineType.DURATION:
        basis = None

    quantity = inp.duration_quantity
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        quantity = None  # 非法数量不回填，避免下游误用

    unit = inp.duration_unit if isinstance(inp.duration_unit, DurationUnit) else None

    return DeadlineResult(
        dossier_id=inp.dossier_id,
        deadline_type=inp.deadline_type,
        status=DeadlineStatus.PENDING,
        due_date=None,
        start_basis=basis,
        duration_quantity=quantity,
        duration_unit=unit,
        pending_reason=reason,
        source=inp.source,
        confirmation_version=inp.confirmation_version,
    )