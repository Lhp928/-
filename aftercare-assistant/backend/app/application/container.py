"""应用容器：唯一组装点（配置 -> 数据库 -> 仓储 -> 用例）。"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from app.application.confirm_service import ConfirmService
from app.application.credential_service import CredentialService
from app.application.delete_evidence_service import DeleteEvidenceService
from app.application.delete_item_service import DeleteItemService
from app.application.export_service import ExportJobService
from app.application.extraction_service import ExtractionJobService
from app.application.idempotency import IdempotencyGuard
from app.application.items_service import ItemService
from app.application.upload_service import UploadService
from app.application.evidence_service import EvidenceReadService
from app.application.health_service import HealthService
from app.core.clock import to_rfc3339_z, utc_now
from app.core.config import Settings
from app.integrations.providers import build_extraction_provider, build_ocr_provider
from app.integrations.storage import EvidenceFileStorage
from app.jobs.runtime import JobRuntime, acquire_job_runtime
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.export_repository import ExportRepository
from app.repositories.extraction_repository import ExtractionRepository
from app.repositories.file_repository import FileRepository
from app.repositories.idempotency_repository import IdempotencyRepository
from app.repositories.item_repository import ItemRepository


@dataclass
class Container:
    settings: Settings
    db: Database
    items: ItemRepository
    files: FileRepository
    events: EventRepository
    extractions: ExtractionRepository
    exports: ExportRepository
    idempotency_records: IdempotencyRepository
    storage: EvidenceFileStorage
    idempotency: IdempotencyGuard
    item_service: ItemService
    upload_service: UploadService
    delete_evidence_service: DeleteEvidenceService
    delete_item_service: DeleteItemService
    evidence_service: EvidenceReadService
    health_service: HealthService
    extraction_service: ExtractionJobService
    confirm_service: ConfirmService
    export_service: ExportJobService
    job_runtime: JobRuntime
    credential_service: CredentialService


def build_container(settings: Settings) -> Container:
    ai_settings = settings
    # Keep secrets only in the current AI runtime, not in HTTP middleware,
    # export services, or the container's public immutable configuration.
    settings = replace(settings, deepseek_api_key=None)
    job_runtime = acquire_job_runtime(settings.db_path)
    db = Database(settings.db_path)
    db.initialize()

    items = ItemRepository()
    files = FileRepository()
    events = EventRepository()
    extractions = ExtractionRepository()
    exports = ExportRepository()
    idempotency_records = IdempotencyRepository()

    storage = EvidenceFileStorage(settings.evidence_dir)
    id_factory: Callable[[], str] = lambda: uuid.uuid4().hex
    clock: Callable[[], datetime] = utc_now
    delete_evidence_service = DeleteEvidenceService(
        db, items, files, events, extractions, exports, storage,
        Path(settings.exports_dir), id_factory, clock,
    )

    def recover_interrupted_jobs() -> None:
        delete_evidence_service.recover()
        error = json.dumps(
            {"code": "WORKER_RESTARTED", "message": "服务已重启，未完成任务已中断，请重新发起"},
            ensure_ascii=False,
        )
        with db.transaction() as conn:
            ts = to_rfc3339_z(utc_now())
            extractions.fail_interrupted(conn, error, ts)
            exports.fail_interrupted(conn, error, ts)

    job_runtime.recover_once(recover_interrupted_jobs)

    ocr = _try_build(lambda: build_ocr_provider(ai_settings))
    extractor = _try_build(lambda: build_extraction_provider(ai_settings))

    item_service = ItemService(
        db, items, files, events, id_factory, clock, settings.max_items_per_user
    )
    upload_service = UploadService(
        db,
        items,
        files,
        events,
        storage,
        id_factory,
        clock,
        settings.max_image_bytes,
        settings.max_image_pixels,
    )
    extraction_service = ExtractionJobService(
        db, items, files, extractions, storage, id_factory, clock, ai_settings, ocr, extractor
    )
    confirm_service = ConfirmService(
        db, items, files, events, extractions, id_factory, clock
    )
    export_service = ExportJobService(
        db,
        items,
        files,
        events,
        exports,
        storage,
        Path(settings.exports_dir),
        id_factory,
        clock,
        settings,
    )
    idempotency = IdempotencyGuard(db, idempotency_records, settings.idempotency_ttl_seconds)

    return Container(
        settings=settings,
        db=db,
        items=items,
        files=files,
        events=events,
        extractions=extractions,
        exports=exports,
        idempotency_records=idempotency_records,
        storage=storage,
        idempotency=idempotency,
        item_service=item_service,
        upload_service=upload_service,
        delete_evidence_service=delete_evidence_service,
        delete_item_service=DeleteItemService(
            db, items, files, events, extractions, exports, idempotency_records,
            storage, Path(settings.exports_dir), clock, settings.api_prefix,
        ),
        evidence_service=EvidenceReadService(db, items, files, storage),
        health_service=HealthService(db),
        extraction_service=extraction_service,
        confirm_service=confirm_service,
        export_service=export_service,
        job_runtime=job_runtime,
        credential_service=CredentialService(settings, extraction_service),
    )


def _try_build(factory: Callable[[], object]) -> object | None:
    try:
        return factory()
    except Exception:  # noqa: BLE001 - 未配置/缺依赖时延迟到请求期返回 503
        return None
