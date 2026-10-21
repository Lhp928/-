"""dossiers 服务（契约 4.2）。

仅依赖注入的端口与工厂 / 时钟，不做任何 IO，也不 import adapters。
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from .domain import ConfirmedFact, Dossier, Money, SemanticDate, VersionInfo
from .ports import DossierNotFound, DossierRepository

# 新建档案的初始确认版本（未确认），与 review.current_version 的“未确认 -> 0”对齐。
_INITIAL_VERSION = 0


class DossierService:
    """购买档案的创建、读取与已确认信息写回。"""

    def __init__(
        self,
        repo: DossierRepository,
        id_factory: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._id_factory = id_factory
        self._clock = clock

    def create(
        self,
        product_name: str,
        merchant: str | None = None,
        channel: str | None = None,
        amount: Money | None = None,
    ) -> Dossier:
        """创建并持久化一个新档案。"""
        now = self._clock()
        dossier = Dossier(
            dossier_id=self._id_factory(),
            product_name=product_name,
            merchant=merchant,
            channel=channel,
            amount=amount,
            dates=[],
            facts={},
            version=VersionInfo(version=_INITIAL_VERSION, updated_at=now),
            evidence_ids=[],
            deadline_result_ref=None,
            created_at=now,
        )
        self._repo.save(dossier)
        return dossier

    def get(self, dossier_id: str) -> Dossier:
        dossier = self._repo.get(dossier_id)
        if dossier is None:
            raise DossierNotFound(dossier_id)
        return dossier

    def attach_evidence(self, dossier_id: str, evidence_id: str) -> Dossier:
        """把凭证 id 回挂到档案；重复 id 不产生重复项。"""
        dossier = self.get(dossier_id)
        if evidence_id not in dossier.evidence_ids:
            dossier.evidence_ids.append(evidence_id)
            self._repo.save(dossier)
        return dossier

    def apply_confirmed_facts(
        self,
        dossier_id: str,
        new_version: int,
        product_name: str | None,
        merchant: str | None,
        channel: str | None,
        amount: Money | None,
        dates: list[SemanticDate],
        facts: dict[str, ConfirmedFact],
        updated_at: datetime,
    ) -> Dossier:
        """用“新确认”覆盖档案的已确认信息。

        覆盖规则（“新确认驱动覆盖”，且保证重提取不会覆盖已确认信息）：
        - 标量字段（product_name / merchant / channel / amount）为 ``None`` 时视为“本次未确认”，保留原值；
        - ``dates`` 非空时整体替换，为空时保留既有日期（避免误清空已确认日期）；
        - ``facts`` 逐键合并（新确认更新 / 新增，未涉及的既有事实保留）；
        - 版本推进为 ``new_version``。
        """
        dossier = self.get(dossier_id)
        if product_name is not None:
            dossier.product_name = product_name
        if merchant is not None:
            dossier.merchant = merchant
        if channel is not None:
            dossier.channel = channel
        if amount is not None:
            dossier.amount = amount
        if dates:
            dossier.dates = list(dates)
        if facts:
            dossier.facts.update(facts)
        dossier.version = VersionInfo(version=new_version, updated_at=updated_at)
        self._repo.save(dossier)
        return dossier

    def link_deadline_result(self, dossier_id: str, ref: str) -> Dossier:
        """关联期限结果引用。"""
        dossier = self.get(dossier_id)
        dossier.deadline_result_ref = ref
        self._repo.save(dossier)
        return dossier