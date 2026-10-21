"""期限规则模块单元测试。

覆盖契约 ``docs/core_architecture.md`` 第 4.6 节的全部计算约定：
天 / 月 / 年、当天计入与次日起算、月底、闰年、跨年、缺关键条件返回 PENDING、
非法输入处理、以及硬性规则（1 个月 != 30 天、不套用七日无理由、仅日期型）。

本测试零外部依赖，仅依赖标准库与被测模块。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from buycare.modules.deadlines import (
    DeadlineInput,
    DeadlineResult,
    DeadlineService,
    DeadlineStatus,
    DeadlineType,
    DurationUnit,
    StartBasis,
    add_months,
    add_years,
    compute_due_date,
)


# --------------------------------------------------------------------------- #
# 通用构造助手
# --------------------------------------------------------------------------- #
def make_input(
    *,
    deadline_type: DeadlineType,
    explicit_date: date | None = None,
    start_date: date | None = None,
    duration_quantity: int | None = None,
    duration_unit: DurationUnit | None = None,
    start_basis: StartBasis = StartBasis.SAME_DAY,
    source: str = "manual_input",
    confirmation_version: int = 1,
    dossier_id: str = "d-001",
) -> DeadlineInput:
    return DeadlineInput(
        dossier_id=dossier_id,
        confirmation_version=confirmation_version,
        deadline_type=deadline_type,
        explicit_date=explicit_date,
        start_date=start_date,
        duration_quantity=duration_quantity,
        duration_unit=duration_unit,
        start_basis=start_basis,
        source=source,
    )


def assert_resolved(result: DeadlineResult, expected_due: date) -> None:
    assert result.status is DeadlineStatus.RESOLVED
    assert result.due_date == expected_due
    assert result.pending_reason is None
    # 仅日期型：必须是 date 且不是 datetime（不含具体时刻）
    assert isinstance(result.due_date, date)
    assert not isinstance(result.due_date, datetime)


def assert_pending(result: DeadlineResult) -> None:
    assert result.status is DeadlineStatus.PENDING
    assert result.due_date is None
    assert isinstance(result.pending_reason, str) and result.pending_reason


# --------------------------------------------------------------------------- #
# add_months 纯函数
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2026, 1, 15), 1, date(2026, 2, 15)),
        (date(2026, 1, 15), 12, date(2027, 1, 15)),
        (date(2026, 1, 15), 0, date(2026, 1, 15)),
        # 月底：平年 2 月退到 28
        (date(2025, 1, 31), 1, date(2025, 2, 28)),
        # 月底：闰年 2 月退到 29
        (date(2024, 1, 31), 1, date(2024, 2, 29)),
        # 31 日 -> 30 日月
        (date(2026, 3, 31), 1, date(2026, 4, 30)),
        # 跨年
        (date(2025, 12, 31), 1, date(2026, 1, 31)),
        (date(2025, 11, 30), 3, date(2026, 2, 28)),
        # 负数（减月）
        (date(2026, 3, 31), -1, date(2026, 2, 28)),
        (date(2026, 1, 15), -13, date(2024, 12, 15)),
    ],
)
def test_add_months(start: date, months: int, expected: date) -> None:
    assert add_months(start, months) == expected


@pytest.mark.parametrize("bad", [1.5, "1", None, True])
def test_add_months_rejects_non_int(bad: object) -> None:
    with pytest.raises(TypeError):
        add_months(date(2026, 1, 1), bad)  # type: ignore[arg-type]


def test_add_months_rejects_non_date() -> None:
    with pytest.raises(TypeError):
        add_months("2026-01-01", 1)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# add_years 纯函数
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "years", "expected"),
    [
        (date(2026, 6, 15), 2, date(2028, 6, 15)),
        (date(2026, 6, 15), 0, date(2026, 6, 15)),
        # 闰日 + 非闰年 -> 2/28
        (date(2024, 2, 29), 1, date(2025, 2, 28)),
        # 闰日 + 闰年 -> 保持 2/29
        (date(2024, 2, 29), 4, date(2028, 2, 29)),
        # 闰日 + 跨非闰年链
        (date(2024, 2, 29), 3, date(2027, 2, 28)),
        # 负数（减年）
        (date(2026, 5, 20), -1, date(2025, 5, 20)),
    ],
)
def test_add_years(start: date, years: int, expected: date) -> None:
    assert add_years(start, years) == expected


@pytest.mark.parametrize("bad", [1.5, "1", None, True])
def test_add_years_rejects_non_int(bad: object) -> None:
    with pytest.raises(TypeError):
        add_years(date(2026, 1, 1), bad)  # type: ignore[arg-type]


def test_add_years_rejects_non_date() -> None:
    with pytest.raises(TypeError):
        add_years(2026, 1)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# EXPLICIT_EXPIRY / MANUAL_EXPIRY
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "deadline_type",
    [DeadlineType.EXPLICIT_EXPIRY, DeadlineType.MANUAL_EXPIRY],
)
def test_explicit_like_resolved(deadline_type: DeadlineType) -> None:
    inp = make_input(
        deadline_type=deadline_type,
        explicit_date=date(2026, 12, 31),
        confirmation_version=3,
        source="extracted_confirmed",
    )
    result = compute_due_date(inp)
    assert_resolved(result, date(2026, 12, 31))
    assert result.deadline_type is deadline_type
    assert result.start_basis is None          # 明确到期日与起算基准无关
    assert result.duration_quantity is None
    assert result.duration_unit is None
    assert result.source == "extracted_confirmed"
    assert result.confirmation_version == 3


@pytest.mark.parametrize(
    "deadline_type",
    [DeadlineType.EXPLICIT_EXPIRY, DeadlineType.MANUAL_EXPIRY],
)
def test_explicit_missing_date_is_pending(deadline_type: DeadlineType) -> None:
    result = compute_due_date(make_input(deadline_type=deadline_type))
    assert_pending(result)
    assert result.deadline_type is deadline_type


def test_explicit_ignores_duration_fields() -> None:
    """明确到期日分支不因携带 duration 字段而改变。"""
    inp = make_input(
        deadline_type=DeadlineType.EXPLICIT_EXPIRY,
        explicit_date=date(2026, 7, 1),
        duration_quantity=30,
        duration_unit=DurationUnit.DAY,
    )
    assert_resolved(compute_due_date(inp), date(2026, 7, 1))


# --------------------------------------------------------------------------- #
# DURATION · DAY
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "quantity", "expected"),
    [
        (date(2026, 1, 1), 1, date(2026, 1, 1)),    # 当天计入：1 天 = 当天
        (date(2026, 1, 1), 7, date(2026, 1, 7)),
        (date(2026, 3, 1), 2, date(2026, 3, 2)),
        (date(2025, 12, 30), 3, date(2026, 1, 1)),  # 跨年
        (date(2024, 2, 28), 2, date(2024, 2, 29)),  # 跨闰日
    ],
)
def test_duration_day_same_day(start: date, quantity: int, expected: date) -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=start,
        duration_quantity=quantity,
        duration_unit=DurationUnit.DAY,
        start_basis=StartBasis.SAME_DAY,
    )
    result = compute_due_date(inp)
    assert_resolved(result, expected)
    assert result.start_basis is StartBasis.SAME_DAY
    assert result.duration_quantity == quantity
    assert result.duration_unit is DurationUnit.DAY


@pytest.mark.parametrize(
    ("start", "quantity", "expected"),
    [
        (date(2026, 1, 1), 1, date(2026, 1, 2)),    # 次日起算：1 天 = 次日
        (date(2026, 1, 1), 7, date(2026, 1, 8)),
        (date(2025, 12, 31), 1, date(2026, 1, 1)),  # 跨年
    ],
)
def test_duration_day_next_day(start: date, quantity: int, expected: date) -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=start,
        duration_quantity=quantity,
        duration_unit=DurationUnit.DAY,
        start_basis=StartBasis.NEXT_DAY,
    )
    result = compute_due_date(inp)
    assert_resolved(result, expected)
    assert result.start_basis is StartBasis.NEXT_DAY


# --------------------------------------------------------------------------- #
# DURATION · MONTH
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "quantity", "expected"),
    [
        (date(2026, 1, 15), 1, date(2026, 2, 15)),
        (date(2026, 1, 15), 12, date(2027, 1, 15)),
        (date(2025, 1, 31), 1, date(2025, 2, 28)),   # 平年月底
        (date(2024, 1, 31), 1, date(2024, 2, 29)),   # 闰年月底
        (date(2025, 12, 31), 2, date(2026, 2, 28)),  # 跨年 + 月底
        (date(2025, 11, 30), 3, date(2026, 2, 28)),
    ],
)
def test_duration_month_same_day(start: date, quantity: int, expected: date) -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=start,
        duration_quantity=quantity,
        duration_unit=DurationUnit.MONTH,
    )
    assert_resolved(compute_due_date(inp), expected)


def test_duration_month_next_day_uses_next_day_base() -> None:
    """次日起算：基准日 = start + 1，再 add_months。"""
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2025, 1, 30),  # 基准日 = 2025-01-31
        duration_quantity=1,
        duration_unit=DurationUnit.MONTH,
        start_basis=StartBasis.NEXT_DAY,
    )
    assert_resolved(compute_due_date(inp), date(2025, 2, 28))


# --------------------------------------------------------------------------- #
# DURATION · YEAR
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "quantity", "expected"),
    [
        (date(2026, 6, 15), 2, date(2028, 6, 15)),
        (date(2024, 2, 29), 1, date(2025, 2, 28)),   # 闰日 -> 非闰年
        (date(2024, 2, 29), 4, date(2028, 2, 29)),   # 闰日 -> 闰年
        (date(2024, 2, 29), 3, date(2027, 2, 28)),
    ],
)
def test_duration_year_same_day(start: date, quantity: int, expected: date) -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=start,
        duration_quantity=quantity,
        duration_unit=DurationUnit.YEAR,
    )
    assert_resolved(compute_due_date(inp), expected)


def test_duration_year_next_day_uses_next_day_base() -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2024, 2, 28),  # 基准日 = 2024-02-29（闰日）
        duration_quantity=1,
        duration_unit=DurationUnit.YEAR,
        start_basis=StartBasis.NEXT_DAY,
    )
    assert_resolved(compute_due_date(inp), date(2025, 2, 28))


# --------------------------------------------------------------------------- #
# PENDING：缺关键条件 / 未确认
# --------------------------------------------------------------------------- #
def test_duration_missing_start_date_is_pending() -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        duration_quantity=7,
        duration_unit=DurationUnit.DAY,
    )
    result = compute_due_date(inp)
    assert_pending(result)
    assert "start_date" in result.pending_reason  # type: ignore[operator]
    assert result.duration_quantity == 7
    assert result.duration_unit is DurationUnit.DAY


def test_duration_missing_quantity_is_pending() -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_unit=DurationUnit.MONTH,
    )
    result = compute_due_date(inp)
    assert_pending(result)
    assert "duration_quantity" in result.pending_reason  # type: ignore[operator]


def test_duration_missing_unit_is_pending() -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_quantity=1,
    )
    result = compute_due_date(inp)
    assert_pending(result)
    assert "duration_unit" in result.pending_reason  # type: ignore[operator]


# --------------------------------------------------------------------------- #
# 非法输入：选定"返回 PENDING"策略（已在测试中固化）
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("bad_quantity", [0, -1, -30])
def test_duration_non_positive_quantity_is_pending(bad_quantity: int) -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_quantity=bad_quantity,
        duration_unit=DurationUnit.DAY,
    )
    result = compute_due_date(inp)
    assert_pending(result)
    assert result.duration_quantity is None  # 非法数量不保留


def test_duration_invalid_unit_is_pending() -> None:
    """unit 与 type 不匹配（非 DurationUnit 成员）-> PENDING。"""
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_quantity=3,
    )
    inp.duration_unit = "WEEK"  # type: ignore[assignment]
    result = compute_due_date(inp)
    assert_pending(result)
    assert result.duration_unit is None


def test_duration_invalid_start_basis_is_pending() -> None:
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_quantity=3,
        duration_unit=DurationUnit.DAY,
    )
    inp.start_basis = "SOMETIME"  # type: ignore[assignment]
    result = compute_due_date(inp)
    assert_pending(result)
    assert result.start_basis is None


def test_unknown_deadline_type_is_pending() -> None:
    inp = make_input(deadline_type=DeadlineType.EXPLICIT_EXPIRY)
    inp.deadline_type = "NONSENSE"  # type: ignore[assignment]
    result = compute_due_date(inp)
    assert_pending(result)


# --------------------------------------------------------------------------- #
# 硬性规则
# --------------------------------------------------------------------------- #
def test_one_month_is_not_30_days() -> None:
    """1 个月 != 30 天：自然月推进与固定 30 天必须区分。"""
    base = date(2026, 1, 1)
    assert add_months(base, 1) == date(2026, 2, 1)
    assert add_months(base, 1) != base + timedelta(days=30)
    # 2 月（28 天）时差异更明显
    assert add_months(date(2025, 2, 1), 1) == date(2025, 3, 1)
    assert add_months(date(2025, 2, 1), 1) != date(2025, 2, 1) + timedelta(days=30)


def test_no_automatic_seven_day_return_window() -> None:
    """缺明确到期日时不自动套用"七日无理由退货"。"""
    result = compute_due_date(make_input(deadline_type=DeadlineType.EXPLICIT_EXPIRY))
    assert_pending(result)
    assert result.due_date is None
    assert "7" not in result.pending_reason  # type: ignore[operator]
    assert "七日" not in result.pending_reason  # type: ignore[operator]


def test_does_not_emit_legal_conclusion() -> None:
    """pending_reason 仅描述缺失条件，不含法律裁定措辞。"""
    result = compute_due_date(
        make_input(
            deadline_type=DeadlineType.DURATION,
            duration_unit=DurationUnit.DAY,
        )
    )
    assert_pending(result)
    assert "法律" not in result.pending_reason  # type: ignore[operator]
    assert "裁定" not in result.pending_reason  # type: ignore[operator]


# --------------------------------------------------------------------------- #
# 结果契约字段与序列化
# --------------------------------------------------------------------------- #
def test_result_contains_all_contract_fields() -> None:
    result = compute_due_date(
        make_input(
            deadline_type=DeadlineType.DURATION,
            start_date=date(2026, 1, 1),
            duration_quantity=2,
            duration_unit=DurationUnit.MONTH,
            source="manual_input",
            confirmation_version=5,
        )
    )
    primitive = result.to_primitive()
    for key in (
        "deadline_type",
        "start_basis",
        "duration_quantity",
        "duration_unit",
        "due_date",
        "pending_reason",
        "source",
        "confirmation_version",
    ):
        assert key in primitive
    assert primitive["due_date"] == "2026-03-01"
    assert primitive["deadline_type"] == "DURATION"
    assert primitive["status"] == "RESOLVED"
    assert primitive["start_basis"] == "SAME_DAY"
    assert primitive["duration_quantity"] == 2
    assert primitive["duration_unit"] == "MONTH"
    assert primitive["pending_reason"] is None
    assert primitive["confirmation_version"] == 5


def test_pending_result_serialization() -> None:
    result = compute_due_date(make_input(deadline_type=DeadlineType.MANUAL_EXPIRY))
    primitive = result.to_primitive()
    assert primitive["status"] == "PENDING"
    assert primitive["due_date"] is None
    assert primitive["pending_reason"]
    assert primitive["deadline_type"] == "MANUAL_EXPIRY"


def test_to_primitive_returns_plain_json_types() -> None:
    import json

    result = compute_due_date(
        make_input(deadline_type=DeadlineType.EXPLICIT_EXPIRY, explicit_date=date(2026, 8, 8))
    )
    payload = result.to_primitive()
    # 必须可直接 JSON 序列化（无 date / Enum 对象）
    assert json.loads(json.dumps(payload)) == payload


# --------------------------------------------------------------------------- #
# DeadlineInput 默认值 & DeadlineService 薄封装
# --------------------------------------------------------------------------- #
def test_start_basis_defaults_to_same_day() -> None:
    inp = DeadlineInput(
        dossier_id="d-1",
        confirmation_version=1,
        deadline_type=DeadlineType.DURATION,
    )
    assert inp.start_basis is StartBasis.SAME_DAY
    assert inp.source == ""


@pytest.mark.parametrize(
    "inp",
    [
        make_input(deadline_type=DeadlineType.EXPLICIT_EXPIRY, explicit_date=date(2026, 1, 2)),
        make_input(deadline_type=DeadlineType.MANUAL_EXPIRY),
        make_input(
            deadline_type=DeadlineType.DURATION,
            start_date=date(2026, 1, 1),
            duration_quantity=1,
            duration_unit=DurationUnit.MONTH,
        ),
        make_input(deadline_type=DeadlineType.DURATION),
    ],
)
def test_service_delegates_to_pure_rules(inp: DeadlineInput) -> None:
    service = DeadlineService()
    assert service.calculate(inp) == compute_due_date(inp)


def test_service_preserves_context() -> None:
    service = DeadlineService()
    inp = make_input(
        deadline_type=DeadlineType.DURATION,
        start_date=date(2026, 1, 1),
        duration_quantity=1,
        duration_unit=DurationUnit.YEAR,
        source="extracted_confirmed",
        confirmation_version=9,
        dossier_id="dossier-xyz",
    )
    result = service.calculate(inp)
    assert result.dossier_id == "dossier-xyz"
    assert result.confirmation_version == 9
    assert result.source == "extracted_confirmed"
    assert result.deadline_type is DeadlineType.DURATION