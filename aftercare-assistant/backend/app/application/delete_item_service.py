"""删除单个物品及其私有原件、派生任务和旧响应缓存。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from app.core import errors
from app.core.clock import to_rfc3339_z
from app.integrations.deletion_staging import DeletionStaging, export_artifact_keys
from app.integrations.storage import EvidenceFileStorage
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.export_repository import ExportRepository
from app.repositories.extraction_repository import ExtractionRepository
from app.repositories.file_repository import FileRepository
from app.repositories.idempotency_repository import IdempotencyRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.item import DeleteItemData


class DeleteItemService:
    def __init__(
        self, db: Database, items: ItemRepository, files: FileRepository,
        events: EventRepository, extractions: ExtractionRepository, exports: ExportRepository,
        records: IdempotencyRepository, storage: EvidenceFileStorage, exports_dir: Path,
        clock: Callable, api_prefix: str,
    ) -> None:
        self._db, self._items, self._files = db, items, files
        self._events, self._extractions, self._exports = events, extractions, exports
        self._records, self._clock, self._api_prefix = records, clock, api_prefix
        # The shared startup recovery in DeleteEvidenceService handles these same roots.
        self._evidence_stage = DeletionStaging(storage.base_dir, "evidence")
        self._export_stage = DeletionStaging(exports_dir, "exports")

    def delete(
        self, owner_id: str, item_id: str, expected_revision: int,
        current_key: str | None = None,
    ) -> DeleteItemData:
        with self._db.transaction() as conn:
            item = self._items.get(conn, item_id, owner_id)
            if item is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            if item["revision"] != expected_revision:
                raise errors.revision_conflict()
            for repository in (self._extractions, self._exports):
                active = repository.find_active(conn, item_id)
                if active is not None:
                    raise errors.job_in_progress(active["id"], "物品有进行中的提取或导出任务，请稍后删除物品")

            for evidence in self._files.list_by_item(conn, item_id):
                self._stage(self._evidence_stage, evidence["storage_key"])
            for job in self._exports.list_by_item(conn, item_id):
                for key in export_artifact_keys(self._export_stage.root, job["id"], job["artifact_path"]):
                    self._stage(self._export_stage, key)

            # Child-first order also remains correct if future migrations add foreign keys.
            self._extractions.delete_by_item(conn, item_id)
            self._exports.delete_by_item(conn, item_id)
            self._events.delete_by_item(conn, item_id)
            self._files.delete_by_item(conn, item_id)
            self._records.invalidate_item(
                conn, owner_id, item_id, f"{self._api_prefix}/items/{item_id}",
                current_key, to_rfc3339_z(self._clock()),
            )
            if self._items.delete(conn, item_id, owner_id, expected_revision) != 1:
                raise errors.revision_conflict()
            return DeleteItemData(deleted_item_id=item_id)

    def _stage(self, staging: DeletionStaging, key: str) -> None:
        if staging.stage(key):
            self._db.on_rollback(lambda: staging.restore(key))
            self._db.on_commit(lambda: staging.purge(key))
