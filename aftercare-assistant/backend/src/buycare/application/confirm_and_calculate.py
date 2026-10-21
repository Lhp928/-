"""用例：提交确认 -> 回写档案 -> 计算期限 -> 保存（契约 4.7）。

编排职责（只做「确认项 -> 期限输入」的映射编排，不含任何识别或期限计算规则）：
1. 读取用户修改后的待核对 JSON -> ``ReviewDraft``；
2. ``review.submit`` 做版本校验并生成 ``ConfirmationRecord``（版本冲突抛 ``VersionConflictError``）；
3. 由 ``ConfirmationRecord.items`` 组装档案字段 / 已确认事实 / ``DeadlineInput``；
4. ``dossiers.apply_confirmed_facts`` 覆盖已确认信息；
5. ``deadlines.calculate`` 计算期限；
6. ``deadline_store`` 保存结果并 ``dossiers.link_deadline_result``。

映射规则（编排，不含计算）见各 ``_build_*`` 方法注释。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..modules.deadlines.domain import (
    DeadlineInput,
    DeadlineResult,
    DeadlineType,
    DurationUnit,
    StartBasis,
)
from ..modules.deadlines.service import DeadlineService
from ..modules.dossiers.domain import (
    ConfirmedFact,
    DateKind,
    Money,
    SemanticDate,
)
from ..modules.dossiers.service import DossierService
from ..modules.extraction.domain import (
    FIELD_AMOUNT,
    FIELD_DELIVERY_DATE,
    FIELD_MERCHANT,
    FIELD_ORDER_DATE,
    FIELD_PAYMENT_DATE,
    FIELD_PRODUCT_NAME,
    FIELD_STATED_EXPIRY_DATE,
    FIELD_WARRANTY_DURATION_UNIT,
    FIELD_WARRANTY_DURATION_VALUE,
    FIELD_WARRANTY_START_BASIS,
    FIELD_WARRANTY_START_DATE,
)
from ..modules.review.domain import ConfirmationRecord, ConfirmationSource, ReviewDraft
from ..modules.review.service import ReviewService, VersionConflictError
from .ports import DeadlineResultStorePort, JsonStorePort

#: 语义日期字段 -> DateKind。
_DATE_KIND_BY_FIELD: dict[str, DateKind] = {
    FIELD_ORDER_DATE: DateKind.ORDER,
    FIELD_PAYMENT_DATE: DateKind.PAYMENT,
    FIELD_DELIVERY_DATE: DateKind.DELIVERY,
    FIELD_STATED_EXPIRY_DATE: DateKind.STATED_EXPIRY,
}

#: 期限单位别名 -> DurationUnit（大小写不敏感，兼容中英文写法）。
_UNIT_ALIASES: dict[str, DurationUnit] = {
    "month": DurationUnit.MONTH,
    "months": DurationUnit.MONTH,
    "个月": DurationUnit.MONTH,
    "月": DurationUnit.MONTH,
    "year": DurationUnit.YEAR,
    "years": DurationUnit.YEAR,
    "年": DurationUnit.YEAR,
    "day": DurationUnit.DAY,
    "days": DurationUnit.DAY,
    "天": DurationUnit.DAY,
    "日": DurationUnit.DAY,
}

#: 起算基准别名 -> StartBasis；未匹配到的一律按 SAME_DAY（当天计入）。
_BASIS_ALIASES: dict[str, StartBasis] = {
    "次日": StartBasis.NEXT_DAY,
    "next_day": StartBasis.NEXT_DAY,
}


@dataclass(frozen=True)
class ConfirmAndCalculateResult:
    """确认并计算的结果。"""

    dossier_id: str
    confirmation_id: str
    new_version: int
    deadline: DeadlineResult
    deadline_path: Path


class ConfirmAndCalculateUseCase:
    """把「提交确认 + 回写档案 + 期限计算 + 保存」编排为一个用例。"""

    def __init__(
        self,
        dossiers: DossierService,
        review: ReviewService,
        deadlines: DeadlineService,
        json_store: JsonStorePort,
        deadline_results_file: Path,
        deadline_store: DeadlineResultStorePort,
    ) -> None:
        self._dossiers = dossiers
        self._review = review
        self._deadlines = deadlines
        self._json_store = json_store
        self._deadline_results_file = Path(deadline_results_file)
        # deadline_store 由 bootstrap 注入（本地适配器）；仅依赖其 save 能力。
        self._deadline_store = deadline_store

    def run(self, draft_path: Path) -> ConfirmAndCalculateResult:
        data = self._json_store.read(Path(draft_path))
        draft = ReviewDraft.from_primitive(data)
        lock_path = self._deadline_results_file.with_name(
            f".{self._deadline_results_file.name}.confirmation.lock"
        )
        with self._json_store.locked(lock_path):
            return self._commit(draft)

    def _commit(self, draft: ReviewDraft) -> ConfirmAndCalculateResult:
        # A safe system-derived key prevents edited dossier IDs becoming paths.
        key = hashlib.sha256(draft.dossier_id.encode("utf-8")).hexdigest()
        intent_path = self._deadline_results_file.parent / "confirmation-intents" / f"{key}.json"
        try:
            intent = self._json_store.read(intent_path)
        except FileNotFoundError:
            intent = None
        primitive = draft.to_primitive()
        if intent is not None and intent.get("draft") == primitive:
            record = ConfirmationRecord.from_primitive(intent["confirmation"])
            self._review.validate_prepared(draft, record)
        else:
            if intent is not None:
                if intent.get("draft", {}).get("draft_id") == draft.draft_id:
                    raise VersionConflictError("同一草稿的内容已改变，不能复用旧提交")
                if not intent.get("complete"):
                    raise VersionConflictError("存在未完成确认，请先使用原草稿恢复提交")
            record = self._review.prepare_confirmation(draft)
            intent = {"draft": primitive, "confirmation": record.to_primitive(), "complete": False}
            # Persist the operation identity before any confirmed business writes.
            self._json_store.write(intent_path, intent)

        dossier_id = record.dossier_id
        current = self._dossiers.get(dossier_id)
        if current.version.version not in (record.base_version, record.new_version):
            raise VersionConflictError("档案版本已改变，禁止恢复旧提交")
        record = self._review.commit_prepared(record)
        deadline_input = self._build_deadline_input(record)
        deadline = self._deadlines.calculate(deadline_input)
        if intent.get("complete"):
            if (
                current.version.version != record.new_version
                or current.deadline_result_ref != intent.get("deadline_ref")
            ):
                raise VersionConflictError("已完成确认与档案状态不一致")
            return ConfirmAndCalculateResult(
                dossier_id, record.confirmation_id, record.new_version,
                deadline, self._deadline_results_file,
            )


        facts = self._build_facts(record)
        dates = self._build_dates(record)
        product_name, merchant, amount = self._build_scalars(record)

        self._dossiers.apply_confirmed_facts(
            dossier_id=dossier_id,
            new_version=record.new_version,
            product_name=product_name,
            merchant=merchant,
            channel=None,
            amount=amount,
            dates=dates,
            facts=facts,
            updated_at=record.submitted_at,
        )

        ref = self._deadline_store.save(deadline)
        self._dossiers.link_deadline_result(dossier_id, ref)
        intent = {**intent, "complete": True, "deadline_ref": ref}
        self._json_store.write(intent_path, intent)

        return ConfirmAndCalculateResult(
            dossier_id=dossier_id,
            confirmation_id=record.confirmation_id,
            new_version=record.new_version,
            deadline=deadline,
            deadline_path=self._deadline_results_file,
        )

    # ----------------------------------------------------------------- private
    @staticmethod

    def _build_facts(record: ConfirmationRecord) -> dict[str, ConfirmedFact]:
        """确认项逐一映射为档案已确认事实（source 保留 extracted_confirmed / manual_input）。"""
        facts: dict[str, ConfirmedFact] = {}
        for item in record.items:
            facts[item.name] = ConfirmedFact(
                name=item.name,
                value=item.value,
                source=item.source.value,
                source_evidence_id=item.source_evidence_id,
                source_block_id=item.source_block_id,
                quote=item.quote,
                confirmed_at=item.confirmed_at,
            )
        return facts

    @staticmethod
    def _build_dates(record: ConfirmationRecord) -> list[SemanticDate]:
        """确认的日期字段映射为语义日期；无法解析为日期的确认值视为未提供（不猜测）。"""
        by_name = {item.name: item for item in record.items}
        dates: list[SemanticDate] = []
        for field_name, kind in _DATE_KIND_BY_FIELD.items():
            item = by_name.get(field_name)
            if item is None:
                continue
            parsed = _parse_date(item.value)
            if parsed is None:
                continue
            dates.append(SemanticDate(kind=kind, value=parsed, source=item.source.value))
        return dates

    @staticmethod
    def _build_scalars(
        record: ConfirmationRecord,
    ) -> tuple[str | None, str | None, Money | None]:
        """确认的标量字段映射为档案字段；未确认或不可解析时返回 None（保留原值）。"""
        by_name = {item.name: item for item in record.items}

        product_name = _optional_str(by_name.get(FIELD_PRODUCT_NAME))
        merchant = _optional_str(by_name.get(FIELD_MERCHANT))

        amount: Money | None = None
        amount_item = by_name.get(FIELD_AMOUNT)
        if amount_item is not None and amount_item.value is not None:
            try:
                amount = Money(amount=Decimal(str(amount_item.value)))
            except (InvalidOperation, ValueError):
                amount = None  # 无法解析 -> 视为未提供，不猜测
        return product_name, merchant, amount

    @staticmethod
    def _build_deadline_input(record: ConfirmationRecord) -> DeadlineInput:
        """把确认项映射为 ``DeadlineInput``（规则计算由 deadlines 模块负责）。

        - 确认了可解析的 ``stated_expiry_date``：
          ``extracted_confirmed`` -> EXPLICIT_EXPIRY，``manual_input`` -> MANUAL_EXPIRY；
        - 否则走 DURATION：``warranty_start_date`` + ``warranty_duration_value`` +
          ``warranty_duration_unit`` 三者齐全且可解析时给出完整输入，否则对应字段留空，
          由规则层产出 PENDING（绝不猜测）。
        """
        by_name = {item.name: item for item in record.items}
        dossier_id = record.dossier_id
        version = record.new_version

        stated_item = by_name.get(FIELD_STATED_EXPIRY_DATE)
        stated_date = _parse_date(stated_item.value) if stated_item is not None else None
        if stated_item is not None and stated_date is not None:
            deadline_type = (
                DeadlineType.EXPLICIT_EXPIRY
                if stated_item.source is ConfirmationSource.EXTRACTED_CONFIRMED
                else DeadlineType.MANUAL_EXPIRY
            )
            return DeadlineInput(
                dossier_id=dossier_id,
                confirmation_version=version,
                deadline_type=deadline_type,
                explicit_date=stated_date,
                source=stated_item.source.value,
            )

        start_item = by_name.get(FIELD_WARRANTY_START_DATE)
        start_date = _parse_date(start_item.value) if start_item is not None else None

        duration_item = by_name.get(FIELD_WARRANTY_DURATION_VALUE)
        duration_quantity = _parse_positive_int(duration_item.value) if duration_item else None

        unit_item = by_name.get(FIELD_WARRANTY_DURATION_UNIT)
        duration_unit = _map_unit(unit_item.value) if unit_item else None

        basis_item = by_name.get(FIELD_WARRANTY_START_BASIS)
        start_basis = _map_basis(basis_item.value) if basis_item else StartBasis.SAME_DAY

        source = start_item.source.value if start_item is not None else "manual_input"
        return DeadlineInput(
            dossier_id=dossier_id,
            confirmation_version=version,
            deadline_type=DeadlineType.DURATION,
            start_date=start_date,
            duration_quantity=duration_quantity,
            duration_unit=duration_unit,
            start_basis=start_basis,
            source=source,
        )


# --------------------------------------------------------------------------- helpers
def _parse_date(value: object) -> date | None:
    """把确认值解析为 ``date``；无法解析返回 ``None``（绝不猜测）。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_positive_int(value: object) -> int | None:
    """解析正整数；非正整数或不可解析返回 ``None``。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        try:
            number = int(text)
        except ValueError:
            return None
        return number if number > 0 else None
    return None


def _map_unit(value: object) -> DurationUnit | None:
    """把确认的期限单位映射为 ``DurationUnit``；无法识别返回 ``None``。"""
    if value is None:
        return None
    return _UNIT_ALIASES.get(str(value).strip().lower())


def _map_basis(value: object) -> StartBasis:
    """把确认的起算基准映射为 ``StartBasis``；未识别一律按 SAME_DAY。"""
    if value is None:
        return StartBasis.SAME_DAY
    return _BASIS_ALIASES.get(str(value).strip().lower(), StartBasis.SAME_DAY)


def _optional_str(item: object) -> str | None:
    """从确认项安全取出非空字符串值。"""
    value = getattr(item, "value", None)
    if isinstance(value, str) and value.strip():
        return value
    return None
