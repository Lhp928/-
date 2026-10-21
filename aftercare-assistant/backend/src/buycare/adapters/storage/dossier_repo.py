"""基于单个 JSON 文件的档案仓库（实现 ``DossierRepository``）。

落盘结构::

    {"dossiers": {"<dossier_id>": {<Dossier.to_primitive()>}, ...}}

写入使用 ``JsonStore`` 的原子替换。
"""

from __future__ import annotations

from pathlib import Path

from ...modules.dossiers.domain import Dossier
from .json_store import JsonStore

_ROOT_KEY = "dossiers"


class LocalDossierRepository:
    """用 ``JsonStore`` 持久化档案。"""

    def __init__(self, store: JsonStore, path: Path) -> None:
        self._store = store
        self._path = Path(path)

    def _load(self) -> dict:
        try:
            data = self._store.read(self._path)
        except FileNotFoundError:
            return {_ROOT_KEY: {}}
        records = data.get(_ROOT_KEY)
        if records is None:
            return {_ROOT_KEY: {}}
        if not isinstance(records, dict):
            raise ValueError(f"{self._path} 中 {_ROOT_KEY!r} 必须是对象(dict)")
        return {_ROOT_KEY: records}

    def save(self, dossier: Dossier) -> None:
        data = self._load()
        data[_ROOT_KEY][dossier.dossier_id] = dossier.to_primitive()
        self._store.write(self._path, data)

    def get(self, dossier_id: str) -> Dossier | None:
        raw = self._load()[_ROOT_KEY].get(dossier_id)
        if raw is None:
            return None
        return Dossier.from_primitive(raw)

    def list(self) -> list[Dossier]:
        return [Dossier.from_primitive(raw) for raw in self._load()[_ROOT_KEY].values()]

    def exists(self, dossier_id: str) -> bool:
        return dossier_id in self._load()[_ROOT_KEY]