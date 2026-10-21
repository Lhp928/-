"""基于单个 JSON 文件的凭证仓库（实现 ``EvidenceRepository``）。

落盘结构::

    {"evidence": {"<evidence_id>": {<Evidence.to_primitive()>}, ...}}

配置契约中未单独提供“凭证元数据文件”字段，因此由 bootstrap 指定具体路径
（建议放在受控目录内，如 ``evidence_dir / "evidence.json"``）。本类只关心传入的 ``path``。
"""

from __future__ import annotations

from pathlib import Path

from ...modules.evidence.domain import Evidence
from .json_store import JsonStore

_ROOT_KEY = "evidence"


class LocalEvidenceRepository:
    """用 ``JsonStore`` 持久化凭证元数据。"""

    def __init__(self, store: JsonStore, path: Path) -> None:
        self._store = store
        self._path = Path(path)

    def _load(self) -> dict[str, dict]:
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

    def save(self, evidence: Evidence) -> None:
        records = self._load()
        records[evidence.evidence_id] = evidence.to_primitive()
        self._store.write(self._path, {_ROOT_KEY: records})

    def get(self, evidence_id: str) -> Evidence | None:
        raw = self._load().get(evidence_id)
        if raw is None:
            return None
        return Evidence.from_primitive(raw)

    def list_by_dossier(self, dossier_id: str) -> list[Evidence]:
        return [
            Evidence.from_primitive(raw)
            for raw in self._load().values()
            if raw.get("dossier_id") == dossier_id
        ]

    def find_by_hash(self, dossier_id: str, sha256: str) -> Evidence | None:
        for raw in self._load().values():
            if raw.get("dossier_id") == dossier_id and raw.get("sha256") == sha256:
                return Evidence.from_primitive(raw)
        return None