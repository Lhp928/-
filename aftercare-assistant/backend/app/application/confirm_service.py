"""人工核对用例：AI 候选 -> 用户确认 -> 更新 Item。"""

from __future__ import annotations

import json
from typing import Callable

from app.application.mappers import item_out
from app.application.validation import ensure_not_future_purchase
from app.core import errors
from app.core.clock import shanghai_today, to_rfc3339_z
from app.modules.items import domain
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.extraction_repository import ExtractionRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.item import ItemOut

_CAMEL_TO_COLUMN = {
    "name": "name",
    "model": "model",
    "category": "category",
    "merchant": "merchant",
    "priceInCents": "price_in_cents",
    "purchaseDate": "purchase_date",
    "quote": "quote",
    "duration": "duration",
    "deadline": "deadline",
}


class ConfirmService:
    def __init__(
        self,
        db: Database,
        items: ItemRepository,
        files: FileRepository,
        events: EventRepository,
        extractions: ExtractionRepository,
        id_factory: Callable[[], str],
        clock: Callable[[], object],
    ) -> None:
        self._db = db
        self._items = items
        self._files = files
        self._events = events
        self._jobs = extractions
        self._id = id_factory
        self._clock = clock

    def confirm(
        self,
        owner_id: str,
        item_id: str,
        expected_revision: int,
        fields: dict,
        extraction_job_id: str | None,
        used_fields: list[str],
    ) -> ItemOut:
        ensure_not_future_purchase(fields.get("purchase_date"))
        ts = to_rfc3339_z(self._clock())
        with self._db.transaction() as conn:
            item = self._items.get(conn, item_id, owner_id)
            if item is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            if item["revision"] != expected_revision:
                raise errors.revision_conflict()

            if used_fields and extraction_job_id is None:
                raise errors.validation_error(
                    "采用 AI 字段时必须提供 extractionJobId",
                    {"usedSuggestionFields": "使用建议字段需要提供 extractionJobId"},
                )

            if extraction_job_id is not None:
                self._validate_job(
                    conn, owner_id, item_id, expected_revision, extraction_job_id,
                    fields, used_fields,
                )

            values = self._build_values(fields)
            values["status"] = domain.STATUS_CONFIRMED
            values["revision"] = item["revision"] + 1
            values["updated_at"] = ts
            if self._items.apply_update(conn, item_id, owner_id, expected_revision, values) == 0:
                raise errors.revision_conflict()

            self._events.insert(
                conn,
                {
                    "id": self._id(),
                    "item_id": item_id,
                    "owner_id": owner_id,
                    "date": shanghai_today().isoformat(),
                    "title": domain.EVENT_CONFIRM,
                    "note": "",
                    "created_at": ts,
                },
            )
            updated = self._items.get(conn, item_id, owner_id)
            return item_out(
                updated,
                self._files.list_by_item(conn, item_id),
                self._events.list_by_item(conn, item_id),
            )

    def _validate_job(
        self,
        conn,
        owner_id: str,
        item_id: str,
        expected_revision: int,
        job_id: str,
        fields: dict,
        used_fields: list[str],
    ) -> None:
        job = self._jobs.get(conn, job_id, owner_id)
        if job is None or job["item_id"] != item_id:
            raise errors.not_found("提取任务不存在或不属于该物品")
        if job["item_revision"] != expected_revision:
            raise errors.revision_conflict("提取任务基于的版本已过期，请重新识别")
        if job["status"] != "succeeded":
            raise errors.validation_error(
                "提取任务尚未成功", {"extractionJobId": "任务未处于 succeeded 状态"}
            )
        if not used_fields:
            return

        result = json.loads(job["result"]) if job["result"] else {"fields": {}}
        candidates = result.get("fields", {})
        field_errors: dict[str, str] = {}
        for camel in used_fields:
            column = _CAMEL_TO_COLUMN[camel]
            candidate = candidates.get(camel) or {}
            value = candidate.get("value")
            evidence = candidate.get("evidence") or []
            if value is None or not evidence:
                field_errors[camel] = "该字段没有可采用的原文候选"
                continue
            if fields.get(column) != value:
                field_errors[camel] = "确认值与 AI 候选不一致，请作为人工录入提交"
        if field_errors:
            raise errors.validation_error("采用 AI 字段校验失败", field_errors)

    @staticmethod
    def _build_values(fields: dict) -> dict:
        return {
            "name": fields["name"],
            "model": fields["model"],
            "category": fields["category"],
            "merchant": fields["merchant"],
            "price_in_cents": fields["price_in_cents"],
            "purchase_date": fields["purchase_date"],
            "quote": fields["quote"],
            "duration": fields["duration"],
            "deadline": fields["deadline"],
        }
