"""review 模块单元测试：草稿构建 / 提交确认 / 来源判定 / 版本冲突。"""

from __future__ import annotations

import itertools
from datetime import datetime

import pytest

from buycare.modules.extraction.domain import (
    FIELD_AMOUNT,
    FIELD_MERCHANT,
    FIELD_PRODUCT_NAME,
    CandidateField,
    CandidateStatus,
    CandidateValue,
    ExtractionResult,
)
from buycare.modules.review.domain import (
    ConfirmationRecord,
    ConfirmationSource,
    ReviewDraft,
)
from buycare.modules.review.service import ReviewService, VersionConflictError

_FIXED_NOW = datetime(2026, 10, 9, 12, 0, 0)


class InMemoryReviewRepository:
    """ReviewRepository 的内存实现（测试用）。"""

    def __init__(self) -> None:
        self.drafts: dict[str, ReviewDraft] = {}
        self.records: list[ConfirmationRecord] = []

    def save_draft(self, draft: ReviewDraft) -> None:
        self.drafts[draft.draft_id] = draft

    def get_draft(self, draft_id: str):
        return self.drafts.get(draft_id)

    def save_confirmation(self, record: ConfirmationRecord) -> None:
        self.records.append(record)

    def get_latest_confirmation(self, dossier_id: str):
        matched = [r for r in self.records if r.dossier_id == dossier_id]
        return matched[-1] if matched else None

    def current_version(self, dossier_id: str) -> int:
        latest = self.get_latest_confirmation(dossier_id)
        return latest.new_version if latest is not None else 0


def _make_service(repo: InMemoryReviewRepository) -> ReviewService:
    counter = itertools.count(1)
    return ReviewService(
        repo=repo,
        id_factory=lambda: f"id-{next(counter)}",
        clock=lambda: _FIXED_NOW,
    )


def _extraction() -> ExtractionResult:
    return ExtractionResult(
        dossier_id="d1",
        evidence_ids=["ev1"],
        fields=[
            CandidateField(
                name=FIELD_PRODUCT_NAME,
                status=CandidateStatus.PENDING,
                value="智能手表X1运动版",
                source_evidence_id="ev1",
                source_block_id="b1",
                quote="智能手表X1运动版",
            ),
            CandidateField(
                name=FIELD_AMOUNT,
                status=CandidateStatus.PENDING,
                value="1299.00",
                source_evidence_id="ev1",
                source_block_id="b3",
                quote="1299.00",
            ),
            CandidateField(
                name=FIELD_MERCHANT,
                status=CandidateStatus.MISSING,
                reason="未在凭证中找到该信息",
            ),
        ],
        verified=True,
        notes=[],
    )


# --------------------------------------------------------------------------
# 草稿构建
# --------------------------------------------------------------------------
def test_build_draft_maps_candidates_and_defaults_unselected():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)

    assert draft.dossier_id == "d1"
    assert draft.base_version == 0
    assert len(draft.items) == 3
    names = [item.name for item in draft.items]
    assert names == [FIELD_PRODUCT_NAME, FIELD_AMOUNT, FIELD_MERCHANT]

    product = draft.items[0]
    assert product.value == "智能手表X1运动版"
    assert product.status == CandidateStatus.PENDING.value
    assert product.selected is False
    assert product.source is None

    merchant = draft.items[2]
    assert merchant.status == CandidateStatus.MISSING.value
    assert merchant.reason == "未在凭证中找到该信息"


# --------------------------------------------------------------------------
# 提交确认 + 来源判定
# --------------------------------------------------------------------------
def test_submit_extracted_confirmed_when_value_unchanged():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)
    draft.items[0].selected = True  # 商品名，未改动
    draft.items[1].selected = True  # 金额，未改动

    record = service.submit(draft)

    assert record.base_version == 0
    assert record.new_version == 1
    assert len(record.items) == 2
    for item in record.items:
        assert item.source is ConfirmationSource.EXTRACTED_CONFIRMED
    assert repo.current_version("d1") == 1
    assert repo.get_latest_confirmation("d1") is record


def test_submit_manual_input_when_value_edited():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)
    product = draft.items[0]
    product.selected = True
    product.value = "用户手填的商品名"  # 与原文 quote 不一致

    record = service.submit(draft)

    confirmed = record.items[0]
    assert confirmed.source is ConfirmationSource.MANUAL_INPUT
    assert confirmed.value == "用户手填的商品名"


def test_submit_manual_input_when_selecting_missing_field():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)
    merchant = draft.items[2]  # MISSING
    merchant.selected = True
    merchant.value = "手工填写的商家"

    record = service.submit(draft)
    assert record.items[0].source is ConfirmationSource.MANUAL_INPUT


def test_submit_conflict_alternative_counts_as_extracted():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    extraction = ExtractionResult(
        dossier_id="d1",
        evidence_ids=["ev1"],
        fields=[
            CandidateField(
                name=FIELD_AMOUNT,
                status=CandidateStatus.CONFLICT,
                alternatives=[
                    CandidateValue("1299.00", "ev1", "b3", "1299.00"),
                    CandidateValue("1099.00", "ev1", "b4", "1099.00"),
                ],
            )
        ],
        verified=True,
        notes=[],
    )
    draft = service.build_draft("d1", extraction, base_version=0)
    item = draft.items[0]
    item.selected = True
    item.value = "1299.00"  # 用户选择其中一个候选来源

    record = service.submit(draft)
    assert record.items[0].source is ConfirmationSource.EXTRACTED_CONFIRMED


def test_submit_only_creates_confirmed_items_for_selected():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)
    draft.items[1].selected = True  # 只勾选金额

    record = service.submit(draft)
    assert len(record.items) == 1
    assert record.items[0].name == FIELD_AMOUNT


# --------------------------------------------------------------------------
# 版本冲突
# --------------------------------------------------------------------------
def test_stale_draft_submission_raises_version_conflict():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    # 第一次确认，版本 -> 1
    first = service.build_draft("d1", _extraction(), base_version=0)
    first.items[0].selected = True
    service.submit(first)
    assert repo.current_version("d1") == 1

    # 旧草稿（base_version=0）再次提交必须被拒绝
    stale = service.build_draft("d1", _extraction(), base_version=0)
    stale.items[1].selected = True
    with pytest.raises(VersionConflictError):
        service.submit(stale)


def test_fresh_draft_after_confirmation_is_accepted():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    first = service.build_draft("d1", _extraction(), base_version=0)
    first.items[0].selected = True
    service.submit(first)

    fresh = service.build_draft("d1", _extraction(), base_version=repo.current_version("d1"))
    fresh.items[2].selected = True
    fresh.items[2].value = "手工商家"
    record = service.submit(fresh)
    assert record.base_version == 1
    assert record.new_version == 2


# --------------------------------------------------------------------------
# 序列化往返
# --------------------------------------------------------------------------
def test_draft_and_record_roundtrip():
    repo = InMemoryReviewRepository()
    service = _make_service(repo)

    draft = service.build_draft("d1", _extraction(), base_version=0)
    draft.items[0].selected = True
    restored_draft = ReviewDraft.from_primitive(draft.to_primitive())
    assert restored_draft.dossier_id == draft.dossier_id
    assert restored_draft.base_version == draft.base_version
    assert restored_draft.items[0].name == draft.items[0].name
    assert restored_draft.items[0].status == draft.items[0].status

    record = service.submit(draft)
    restored_record = ConfirmationRecord.from_primitive(record.to_primitive())
    assert restored_record.new_version == record.new_version
    assert restored_record.items[0].source is ConfirmationSource.EXTRACTED_CONFIRMED