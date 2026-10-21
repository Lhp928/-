"""凭证上传用例：真实类型校验 -> 落盘 -> 事务写库（revision+1、status=pending）。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from app.application.mappers import file_out, item_out
from app.core import errors
from app.core.clock import shanghai_today, to_rfc3339_z
from app.integrations.storage import EvidenceFileStorage, inspect_image
from app.modules.items import domain
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.item import EvidenceFileOut, ItemOut


def safe_display_name(filename: str, extension: str) -> str:
    """仅取基名并清理，绝不用作用户可控的磁盘路径。"""
    base = Path(filename or "").name
    base = "".join(ch for ch in base if ch.isprintable()).strip().strip(".")
    if not base:
        base = f"evidence{extension}"
    return base[:255]


class UploadService:
    def __init__(
        self,
        db: Database,
        items: ItemRepository,
        files: FileRepository,
        events: EventRepository,
        storage: EvidenceFileStorage,
        id_factory: Callable[[], str],
        clock: Callable[[], object],
        max_bytes: int,
        max_pixels: int,
    ) -> None:
        self._db = db
        self._items = items
        self._files = files
        self._events = events
        self._storage = storage
        self._id = id_factory
        self._clock = clock
        self._max_bytes = max_bytes
        self._max_pixels = max_pixels

    def upload(
        self,
        owner_id: str,
        item_id: str,
        expected_revision: int,
        kind: str,
        filename: str,
        data: bytes,
    ) -> tuple[EvidenceFileOut, ItemOut]:
        meta = inspect_image(data, self._max_bytes, self._max_pixels)
        now = self._clock()
        ts = to_rfc3339_z(now)
        file_id = self._id()
        storage_key = f"{now.year:04d}/{now.month:02d}/{file_id}{meta.extension}"
        display_name = safe_display_name(filename, meta.extension)

        try:
            self._storage.save(data, storage_key)
            with self._db.transaction() as conn:
                # 内层返回不代表外层幂等事务已提交；失败时仅清理本次新文件。
                self._db.on_rollback(lambda: self._storage.delete(storage_key))
                item = self._items.get(conn, item_id, owner_id)
                if item is None:
                    raise errors.not_found("物品不存在或不属于当前用户")
                if item["revision"] != expected_revision:
                    raise errors.revision_conflict()

                self._files.insert(
                    conn,
                    {
                        "id": file_id,
                        "item_id": item_id,
                        "owner_id": owner_id,
                        "name": display_name,
                        "kind": kind,
                        "mime_type": meta.mime_type,
                        "size_bytes": meta.size_bytes,
                        "sha256": meta.sha256,
                        "storage_key": storage_key,
                        "uploaded_at": ts,
                    },
                )
                self._events.insert(
                    conn,
                    {
                        "id": self._id(),
                        "item_id": item_id,
                        "owner_id": owner_id,
                        "date": shanghai_today().isoformat(),
                        "title": domain.EVENT_UPLOAD,
                        "note": display_name,
                        "created_at": ts,
                    },
                )
                values = {
                    "status": domain.STATUS_PENDING,
                    "revision": item["revision"] + 1,
                    "updated_at": ts,
                }
                if self._items.apply_update(
                    conn, item_id, owner_id, expected_revision, values
                ) == 0:
                    raise errors.revision_conflict()
                updated = self._items.get(conn, item_id, owner_id)
                file_row = self._files.get(conn, file_id, owner_id)
                return file_out(file_row), item_out(
                    updated,
                    self._files.list_by_item(conn, item_id),
                    self._events.list_by_item(conn, item_id),
                )
        except BaseException:
            self._storage.delete(storage_key)
            raise
