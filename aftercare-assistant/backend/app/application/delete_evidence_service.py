"""删除单张凭证，保护档案字段并使旧候选/包含原件的导出失效。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from app.application.mappers import item_out
from app.core import errors
from app.core.clock import shanghai_today, to_rfc3339_z
from app.integrations.deletion_staging import DeletionStaging, export_artifact_keys
from app.integrations.storage import EvidenceFileStorage
from app.modules.items import domain
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.export_repository import ExportRepository
from app.repositories.extraction_repository import ExtractionRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.file import DeleteEvidenceData

EVIDENCE_REMOVED_MESSAGE = "相关凭证已删除，请重新提取或导出"


class DeleteEvidenceService:
    def __init__(
        self, db: Database, items: ItemRepository, files: FileRepository,
        events: EventRepository, extractions: ExtractionRepository,
        exports: ExportRepository, storage: EvidenceFileStorage, exports_dir: Path,
        id_factory: Callable[[], str], clock: Callable,
    ) -> None:
        self._db, self._items, self._files = db, items, files
        self._events, self._extractions, self._exports = events, extractions, exports
        self._evidence_stage = DeletionStaging(storage.base_dir, "evidence")
        self._export_stage = DeletionStaging(exports_dir, "exports")
        self._id, self._clock = id_factory, clock

    def recover(self) -> None:
        """首进程启动持数据库写锁，恢复中断的文件移动，不创建业务数据。"""
        with self._db.transaction() as conn:
            self._evidence_stage.recover(lambda key: self._files.references_storage(conn, key))
            self._export_stage.recover(
                lambda key: self._exports.references_artifact(conn, str(self._export_stage.root / key))
            )

    def delete(self, owner_id: str, item_id: str, file_id: str, expected_revision: int) -> DeleteEvidenceData:
        ts = to_rfc3339_z(self._clock())
        error = json.dumps({"code": "EVIDENCE_REMOVED", "message": EVIDENCE_REMOVED_MESSAGE}, ensure_ascii=False)
        with self._db.transaction() as conn:
            item = self._items.get(conn, item_id, owner_id)
            file = self._files.get(conn, file_id, owner_id)
            if item is None or file is None or file["item_id"] != item_id:
                raise errors.not_found("凭证不存在或不属于当前物品")
            if item["revision"] != expected_revision:
                raise errors.revision_conflict()
            for repository in (self._extractions, self._exports):
                active = repository.find_active(conn, item_id)
                if active is not None:
                    raise errors.job_in_progress(active["id"], "物品有进行中的提取或导出任务，请稍后删除凭证")

            self._stage(self._evidence_stage, file["storage_key"])
            for job in self._extractions.list_by_item(conn, item_id):
                ids = _json_list(job["file_ids"])
                # Malformed historical references must not keep an unverifiable result usable.
                if ids is None or file_id in ids:
                    self._extractions.update(conn, job["id"], {
                        "status": "failed", "result": None, "error": error, "updated_at": ts,
                        "file_ids": json.dumps([value for value in (ids or []) if value != file_id]),
                    })
            for job in self._exports.list_by_item(conn, item_id):
                try:
                    snapshot = json.loads(job["snapshot"])
                    affected = any(row["id"] == file_id for row in snapshot["files"])
                except (TypeError, ValueError, KeyError):
                    affected = True
                if not affected:
                    continue
                for key in export_artifact_keys(self._export_stage.root, job["id"], job["artifact_path"]):
                    self._stage(self._export_stage, key)
                self._exports.update(conn, job["id"], {
                    "status": "failed", "snapshot": "{}", "artifact_path": None,
                    "expires_at": None, "error": error, "updated_at": ts,
                })

            self._files.delete(conn, file_id, owner_id)
            if not self._items.apply_update(conn, item_id, owner_id, expected_revision, {
                "revision": expected_revision + 1, "updated_at": ts,
            }):
                raise errors.revision_conflict()
            self._events.insert(conn, {
                "id": self._id(), "item_id": item_id, "owner_id": owner_id,
                "date": shanghai_today().isoformat(), "title": domain.EVENT_DELETE,
                "note": file["name"], "created_at": ts,
            })
            return DeleteEvidenceData(deleted_file_id=file_id, item=item_out(
                self._items.get(conn, item_id, owner_id), self._files.list_by_item(conn, item_id),
                self._events.list_by_item(conn, item_id),
            ))

    def _stage(self, staging: DeletionStaging, key: str) -> None:
        if staging.stage(key):
            self._db.on_rollback(lambda: staging.restore(key))
            self._db.on_commit(lambda: staging.purge(key))


def _json_list(raw: str) -> list[str] | None:
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return values if isinstance(values, list) and all(isinstance(value, str) for value in values) else None
