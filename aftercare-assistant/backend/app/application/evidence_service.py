"""Owned evidence content read use case; HTTP only presents the result."""

from dataclasses import dataclass

from app.core import errors
from app.integrations.storage import EvidenceFileStorage
from app.repositories.database import Database
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository


@dataclass(frozen=True)
class EvidenceContent:
    data: bytes
    name: str
    mime_type: str


class EvidenceReadService:
    def __init__(self, db: Database, items: ItemRepository, files: FileRepository, storage: EvidenceFileStorage) -> None:
        self._db, self._items, self._files, self._storage = db, items, files, storage

    def read(self, owner_id: str, item_id: str, file_id: str) -> EvidenceContent:
        with self._db.read() as conn:
            item = self._items.get(conn, item_id, owner_id)
            row = self._files.get(conn, file_id, owner_id)
            if item is None or row is None or row["item_id"] != item_id:
                raise errors.not_found("凭证不存在或不属于当前用户")
            try:
                data = self._storage.read(row["storage_key"])
            except FileNotFoundError as exc:
                raise errors.not_found("凭证原文件缺失") from exc
            return EvidenceContent(data, row["name"], row["mime_type"])
