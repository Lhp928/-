"""review 服务：构建待核对草稿、版本检查、提交确认。

设计约束：
- 只依赖注入的 repo / id_factory / clock，不做 IO，不 import adapters。
- 允许单向引用 extraction.domain 的数据类（ExtractionResult / CandidateStatus），
  但绝不调用 extraction 的服务逻辑。
- 旧核对文件（base_version 过期）不得覆盖新结果。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Callable

from ..extraction.domain import CandidateStatus, ExtractionResult
from .domain import (
    ConfirmationRecord,
    ConfirmationSource,
    ConfirmedItem,
    ReviewDraft,
    ReviewItem,
)
from .ports import ReviewRepository

#: 用于“值是否来自原文候选”的比较：只保留字母数字与 CJK 字符（忽略货币符号、分隔符、空白）。
_COMPARE_STRIP_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]")


class VersionConflictError(Exception):
    """提交的草稿基于过期版本，禁止覆盖更新的确认结果。"""


class ReviewService:
    """核对草稿构建与确认提交。"""

    def __init__(
        self,
        repo: ReviewRepository,
        id_factory: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._id_factory = id_factory
        self._clock = clock

    # ------------------------------------------------------------------ public
    def build_draft(
        self,
        dossier_id: str,
        extraction: ExtractionResult,
        base_version: int,
    ) -> ReviewDraft:
        """把提取候选映射为待核对项，selected 默认 False（不落盘）。"""
        items: list[ReviewItem] = []
        for candidate in extraction.fields:
            items.append(
                ReviewItem(
                    name=candidate.name,
                    value=candidate.value,
                    status=candidate.status.value,
                    source_evidence_id=candidate.source_evidence_id,
                    source_block_id=candidate.source_block_id,
                    quote=candidate.quote,
                    reason=candidate.reason,
                    alternatives=list(candidate.alternatives),
                    selected=False,
                    source=None,
                )
            )
        return ReviewDraft(
            draft_id=self._id_factory(),
            dossier_id=dossier_id,
            base_version=base_version,
            items=items,
            created_at=self._clock(),
        )

    def submit(self, draft: ReviewDraft) -> ConfirmationRecord:
        """校验版本 -> 生成确认记录 -> 保存并返回。"""
        record = self.prepare_confirmation(draft)
        return self.commit_prepared(record)

    def prepare_confirmation(self, draft: ReviewDraft) -> ConfirmationRecord:
        """Validate and freeze a confirmation without committing its version."""
        current_version = self._repo.current_version(draft.dossier_id)
        if draft.base_version != current_version:
            raise VersionConflictError(
                "核对草稿版本已过期："
                f"draft.base_version={draft.base_version}, "
                f"current_version={current_version}；请基于最新版本重新核对。"
            )

        now = self._clock()
        new_version = draft.base_version + 1
        confirmed_items = self._confirmed_items(draft, now)

        record = ConfirmationRecord(
            confirmation_id=self._id_factory(),
            dossier_id=draft.dossier_id,
            base_version=draft.base_version,
            new_version=new_version,
            items=confirmed_items,
            submitted_at=now,
        )
        return record

    def _confirmed_items(self, draft: ReviewDraft, now: datetime) -> list[ConfirmedItem]:
        confirmed_items: list[ConfirmedItem] = []
        for item in draft.items:
            if not item.selected:
                continue
            confirmed_items.append(
                ConfirmedItem(
                    name=item.name,
                    value=item.value,
                    source=self._decide_source(item),
                    source_evidence_id=item.source_evidence_id,
                    source_block_id=item.source_block_id,
                    quote=item.quote,
                    confirmed_at=now,
                )
            )

        return confirmed_items

    def validate_prepared(self, draft: ReviewDraft, record: ConfirmationRecord) -> None:
        expected = self._confirmed_items(draft, record.submitted_at)
        if (
            record.dossier_id != draft.dossier_id
            or record.base_version != draft.base_version
            or record.new_version != draft.base_version + 1
            or [item.to_primitive() for item in record.items] != [item.to_primitive() for item in expected]
        ):
            raise VersionConflictError("恢复记录与原草稿的身份、版本或确认内容不一致")

    def commit_prepared(self, record: ConfirmationRecord) -> ConfirmationRecord:
        """Resume only the exact frozen confirmation, never another old draft."""
        latest = self._repo.get_latest_confirmation(record.dossier_id)
        if latest is not None and latest.confirmation_id == record.confirmation_id:
            if latest.to_primitive() != record.to_primitive():
                raise VersionConflictError("已保存确认记录与恢复记录不一致")
            return latest
        current = latest.new_version if latest is not None else 0
        if current != record.base_version:
            raise VersionConflictError("确认版本已改变，禁止恢复旧提交覆盖新结果")
        self._repo.save_confirmation(record)
        return record

    # ----------------------------------------------------------------- private
    def _decide_source(self, item: ReviewItem) -> ConfirmationSource:
        """判定确认来源：值等于候选 quote 对应值且未改动 -> EXTRACTED_CONFIRMED；否则 MANUAL_INPUT。"""
        if item.value is None:
            return ConfirmationSource.MANUAL_INPUT

        candidate_quotes: list[str | None] = []
        # 自身为干净的候选时，引用其 quote；冲突场景则逐一比对各候选来源。
        if item.status == CandidateStatus.PENDING.value:
            candidate_quotes.append(item.quote)
        for alternative in item.alternatives:
            candidate_quotes.append(alternative.quote)

        for quote in candidate_quotes:
            if quote and self._value_matches_quote(item.value, quote):
                return ConfirmationSource.EXTRACTED_CONFIRMED
        return ConfirmationSource.MANUAL_INPUT

    @staticmethod
    def _value_matches_quote(value: object, quote: str) -> bool:
        """判断值是否与候选原文 quote 一致（做去符号/空白归一化后的双向包含）。"""
        normalized_value = _COMPARE_STRIP_RE.sub("", str(value))
        normalized_quote = _COMPARE_STRIP_RE.sub("", quote)
        if not normalized_value or not normalized_quote:
            return False
        return normalized_value in normalized_quote or normalized_quote in normalized_value
