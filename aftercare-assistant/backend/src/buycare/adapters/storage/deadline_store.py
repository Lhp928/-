"""基于本地 JSON 的期限结果存储（本地实现，契约 4.8）。

落盘结构：把每个 ``DeadlineResult.to_primitive()`` 按 ``dossier_id`` **追加**保存::

    {"deadline_results": {"<dossier_id>": [ {<DeadlineResult.to_primitive()>}, ... ]}}

说明：契约 4.6 的 ``DeadlineResult`` 只提供 ``to_primitive()``，无 ``from_primitive``；
因此读取时的反序列化由本适配器负责（adapters 允许依赖领域数据类）。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ...modules.deadlines.domain import (
    DeadlineResult,
    DeadlineStatus,
    DeadlineType,
    DurationUnit,
    StartBasis,
)
from .json_store import JsonStore

_ROOT_KEY = "deadline_results"


class LocalDeadlineResultStore:
    """把期限结果追加写入单个 JSON 文件，并支持按档案读取。"""

    def __init__(self, store: JsonStore, path: Path) -> None:
        self._store = store
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def save(self, result: DeadlineResult) -> str:
        """追加一条结果，返回可用于 ``link_deadline_result`` 的引用字符串。"""
        records = self._load()
        entries = records.setdefault(result.dossier_id, [])
        primitive = result.to_primitive()
        for index, entry in enumerate(entries, 1):
            if entry.get("confirmation_version") == result.confirmation_version:
                if entry != primitive:
                    raise ValueError("同一确认版本的期限结果不一致，拒绝覆盖")
                return f"{self._path.name}#{result.dossier_id}#{index}"
        entries.append(primitive)
        self._store.write(self._path, {_ROOT_KEY: records})
        # 引用格式：<文件名>#<dossier_id>#<序号>，稳定且可人工定位。
        return f"{self._path.name}#{result.dossier_id}#{len(entries)}"

    def list_by_dossier(self, dossier_id: str) -> list[DeadlineResult]:
        raw_entries = self._load().get(dossier_id) or []
        return [self._deserialize(entry) for entry in raw_entries]

    def get_latest(self, dossier_id: str) -> DeadlineResult | None:
        results = self.list_by_dossier(dossier_id)
        return results[-1] if results else None

    # ----------------------------------------------------------------- private
    def _load(self) -> dict[str, list[dict]]:
        try:
            data = self._store.read(self._path)
        except FileNotFoundError:
            return {}
        records = data.get(_ROOT_KEY)
        if records is None:
            return {}
        if not isinstance(records, dict):
            raise ValueError(f"{self._path} 中 {_ROOT_KEY!r} 必须是对象(dict)")
        return records

    @staticmethod
    def _deserialize(data: dict) -> DeadlineResult:
        due_raw = data.get("due_date")
        basis_raw = data.get("start_basis")
        unit_raw = data.get("duration_unit")
        return DeadlineResult(
            dossier_id=data["dossier_id"],
            deadline_type=DeadlineType(data["deadline_type"]),
            status=DeadlineStatus(data["status"]),
            due_date=date.fromisoformat(due_raw) if due_raw else None,
            start_basis=StartBasis(basis_raw) if basis_raw else None,
            duration_quantity=(
                int(data["duration_quantity"])
                if data.get("duration_quantity") is not None
                else None
            ),
            duration_unit=DurationUnit(unit_raw) if unit_raw else None,
            pending_reason=data.get("pending_reason"),
            source=data.get("source", ""),
            confirmation_version=int(data["confirmation_version"]),
        )
