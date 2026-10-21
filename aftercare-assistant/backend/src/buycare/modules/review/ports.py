"""review 模块对外端口（Protocol），由 adapters 实现并在 bootstrap 注入。"""

from __future__ import annotations

from typing import Protocol

from .domain import ConfirmationRecord, ReviewDraft


class ReviewRepository(Protocol):
    """核对草稿与确认记录的持久化端口。"""

    def save_draft(self, draft: ReviewDraft) -> None:
        ...

    def get_draft(self, draft_id: str) -> ReviewDraft | None:
        ...

    def save_confirmation(self, record: ConfirmationRecord) -> None:
        ...

    def get_latest_confirmation(self, dossier_id: str) -> ConfirmationRecord | None:
        ...

    def current_version(self, dossier_id: str) -> int:
        """返回档案当前已确认版本；从未确认返回 0。"""
        ...