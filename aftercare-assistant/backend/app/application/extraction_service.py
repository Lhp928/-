"""AI 提取任务用例：创建任务（queued）与后台执行。

AI 结果只保存候选，绝不写入 Item。
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

from app.application.mappers import extraction_job_out
from app.core import errors
from app.core.clock import to_rfc3339_z
from app.core.config import Settings
from app.integrations.extraction_pipeline import run_extraction
from app.integrations.providers import providers_configured
from app.repositories.database import Database
from app.repositories.extraction_repository import ExtractionRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.integrations.storage import EvidenceFileStorage
from app.schemas.extraction import ExtractionJobOut


class ExtractionJobService:
    def __init__(
        self,
        db: Database,
        items: ItemRepository,
        files: FileRepository,
        extractions: ExtractionRepository,
        storage: EvidenceFileStorage,
        id_factory: Callable[[], str],
        clock: Callable[[], object],
        settings: Settings,
        ocr_provider: Any,
        extraction_provider: Any,
    ) -> None:
        self._db = db
        self._items = items
        self._files = files
        self._jobs = extractions
        self._storage = storage
        self._id = id_factory
        self._clock = clock
        self._settings = settings
        self._ocr = ocr_provider
        self._extractor = extraction_provider
        self._ai_lock = threading.RLock()

    def credential_configured(self) -> bool:
        with self._ai_lock:
            return bool(self._settings.deepseek_api_key)

    def update_credentials(self, settings: Settings, ocr, extractor) -> None:
        with self._ai_lock:
            self._settings, self._ocr, self._extractor = settings, ocr, extractor

    def create(
        self, owner_id: str, item_id: str, expected_revision: int, file_ids: list[str]
    ) -> ExtractionJobOut:
        with self._ai_lock:
            if (self._ocr is None or self._extractor is None
                    or not providers_configured(self._settings)):
                raise errors.ai_unavailable()
        ts = to_rfc3339_z(self._clock())
        with self._db.transaction() as conn:
            item = self._items.get(conn, item_id, owner_id)
            if item is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            if item["revision"] != expected_revision:
                raise errors.revision_conflict()

            active = self._jobs.find_active(conn, item_id)
            if active is not None:
                raise errors.job_in_progress(active["id"], "已有进行中的提取任务")

            rows = self._files.list_by_item_and_ids(conn, item_id, file_ids)
            if len(rows) != len(file_ids):
                raise errors.not_found("部分凭证不存在或不属于该物品")

            job_id = self._id()
            self._jobs.insert(
                conn,
                {
                    "id": job_id,
                    "item_id": item_id,
                    "owner_id": owner_id,
                    "item_revision": item["revision"],
                    "status": "queued",
                    "file_ids": json.dumps(file_ids),
                    "result": None,
                    "error": None,
                    "created_at": ts,
                    "updated_at": ts,
                },
            )
            return extraction_job_out(self._jobs.get_any(conn, job_id))

    def get(self, owner_id: str, job_id: str) -> ExtractionJobOut:
        with self._db.read() as conn:
            row = self._jobs.get(conn, job_id, owner_id)
            if row is None:
                raise errors.not_found("提取任务不存在或不属于当前用户")
            return extraction_job_out(row)

    def run(self, job_id: str) -> None:
        with self._db.transaction() as conn:
            if not self._jobs.claim(conn, job_id, to_rfc3339_z(self._clock())):
                return
            job = self._jobs.get_any(conn, job_id)

        try:
            item_id = job["item_id"]
            file_ids = json.loads(job["file_ids"])
            with self._db.read() as conn:
                file_rows = self._files.list_by_item_and_ids(conn, item_id, file_ids)
            inputs = [
                (row["id"], self._storage.path(row["storage_key"])) for row in file_rows
            ]
            # A running task owns its provider snapshot. A deleted credential is
            # never acquired by a later task; requests already sent cannot be recalled.
            with self._ai_lock:
                ocr, extractor = self._ocr, self._extractor
            if ocr is None or extractor is None:
                raise errors.ai_unavailable()
            raw = run_extraction(item_id, inputs, ocr, extractor)
            self._mark(
                job_id,
                {
                    "status": "succeeded",
                    "result": json.dumps(raw, ensure_ascii=False),
                    "error": None,
                    "updated_at": to_rfc3339_z(self._clock()),
                },
            )
        except Exception as exc:  # noqa: BLE001 - 任务失败需记录，不污染 Item
            self._mark(
                job_id,
                {
                    "status": "failed",
                    "result": None,
                    "error": json.dumps(
                        {"code": "EXTRACTION_FAILED", "message": _safe_message(exc)},
                        ensure_ascii=False,
                    ),
                    "updated_at": to_rfc3339_z(self._clock()),
                },
            )

    def _mark(self, job_id: str, values: dict) -> None:
        with self._db.transaction() as conn:
            self._jobs.update(conn, job_id, values)


def _safe_message(exc: Exception) -> str:
    # Provider and filesystem errors can contain credentials, OCR text or paths.
    return "提取失败，请稍后重试"
