"""基于本地 JSON 的核对仓库（实现 ``ReviewRepository``，契约 4.8）。

落盘结构：
- 待核对草稿：``review_dir/<draft_id>.json``（每个草稿一个文件，便于用户直接编辑）；
- 确认记录：``review_dir/confirmations.json``，结构为::

      {"confirmations": {"<dossier_id>": [ {<ConfirmationRecord.to_primitive()>}, ... ]}}

  ``current_version`` 取该档案最后一条确认记录的 ``new_version``；未确认为 ``0``。
"""

from __future__ import annotations

from pathlib import Path

from ...modules.review.domain import ConfirmationRecord, ReviewDraft
from .json_store import JsonStore

_DRAFT_SUFFIX = ".json"
_CONFIRMATIONS_KEY = "confirmations"
_DEFAULT_CONFIRMATIONS_NAME = "confirmations.json"

# 非法 draft_id 片段：draft_id 由 uuid 生成，仍显式拒绝路径分隔符以防目录穿越。
_FORBIDDEN_ID_FRAGMENTS = ("/", "\\", "..", ":")


class LocalReviewRepository:
    """用 ``JsonStore`` 持久化待核对草稿与确认记录。"""

    def __init__(
        self,
        store: JsonStore,
        review_dir: Path,
        confirmations_file: Path | None = None,
    ) -> None:
        self._store = store
        self._review_dir = Path(review_dir)
        self._confirmations_path = (
            Path(confirmations_file)
            if confirmations_file is not None
            else self._review_dir / _DEFAULT_CONFIRMATIONS_NAME
        )

    @property
    def confirmations_path(self) -> Path:
        """确认记录文件路径（供需要直接定位的调用方使用）。"""
        return self._confirmations_path

    # ------------------------------------------------------------------ drafts
    def save_draft(self, draft: ReviewDraft) -> None:
        self._store.write(self._draft_path(draft.draft_id), draft.to_primitive())

    def get_draft(self, draft_id: str) -> ReviewDraft | None:
        path = self._draft_path(draft_id)
        try:
            data = self._store.read(path)
        except FileNotFoundError:
            return None
        return ReviewDraft.from_primitive(data)

    # ----------------------------------------------------------- confirmations
    def save_confirmation(self, record: ConfirmationRecord) -> None:
        records = self._load_confirmations()
        records.setdefault(record.dossier_id, []).append(record.to_primitive())
        self._store.write(self._confirmations_path, {_CONFIRMATIONS_KEY: records})

    def get_latest_confirmation(self, dossier_id: str) -> ConfirmationRecord | None:
        entries = self._load_confirmations().get(dossier_id)
        if not entries:
            return None
        return ConfirmationRecord.from_primitive(entries[-1])

    def current_version(self, dossier_id: str) -> int:
        latest = self.get_latest_confirmation(dossier_id)
        return latest.new_version if latest is not None else 0

    # ----------------------------------------------------------------- private
    def _draft_path(self, draft_id: str) -> Path:
        if not draft_id or any(fragment in draft_id for fragment in _FORBIDDEN_ID_FRAGMENTS):
            raise ValueError(f"非法 draft_id：{draft_id!r}")
        return self._review_dir / f"{draft_id}{_DRAFT_SUFFIX}"

    def _load_confirmations(self) -> dict[str, list[dict]]:
        try:
            data = self._store.read(self._confirmations_path)
        except FileNotFoundError:
            return {}
        records = data.get(_CONFIRMATIONS_KEY)
        if records is None:
            return {}
        if not isinstance(records, dict):
            raise ValueError(f"{self._confirmations_path} 中 {_CONFIRMATIONS_KEY!r} 必须是对象(dict)")
        return records