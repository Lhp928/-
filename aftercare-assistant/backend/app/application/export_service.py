"""证据 ZIP 导出用例：冻结 revision 快照 -> 生成 ZIP -> 下载。"""

from __future__ import annotations

import hashlib
import html
import io
import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from app.application.mappers import export_job_out
from app.core import errors
from app.core.clock import to_rfc3339_z, utc_now
from app.core.config import Settings
from app.integrations.storage import EvidenceFileStorage
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.export_repository import ExportRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.export import ExportJobOut

_EXT_BY_MIME = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
_EXPORT_FAILED_MESSAGE = "导出失败，请稍后重试"
_EVIDENCE_INTEGRITY_MESSAGE = "原始凭证缺失或完整性校验失败，请检查原件后重新导出"
_WORKER_RESTARTED_MESSAGE = "服务已重启，未完成任务已中断，请重新发起"


class EvidenceIntegrityError(Exception):
    """A snapshot's evidence is absent or no longer matches its recorded bytes."""


class ExportJobService:
    def __init__(
        self,
        db: Database,
        items: ItemRepository,
        files: FileRepository,
        events: EventRepository,
        exports: ExportRepository,
        storage: EvidenceFileStorage,
        exports_dir: Path,
        id_factory: Callable[[], str],
        clock: Callable[[], object],
        settings: Settings,
    ) -> None:
        self._db = db
        self._items = items
        self._files = files
        self._events = events
        self._exports = exports
        self._storage = storage
        self._exports_dir = Path(exports_dir)
        self._id = id_factory
        self._clock = clock
        self._settings = settings

    def create(self, owner_id: str, item_id: str, expected_revision: int, fmt: str) -> ExportJobOut:
        ts = to_rfc3339_z(self._clock())
        with self._db.transaction() as conn:
            item = self._items.get(conn, item_id, owner_id)
            if item is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            if item["revision"] != expected_revision:
                raise errors.revision_conflict()
            active = self._exports.find_active(conn, item_id)
            if active is not None:
                raise errors.job_in_progress(active["id"], "已有进行中的导出任务")

            files = self._files.list_by_item(conn, item_id)
            events = self._events.list_by_item(conn, item_id)
            snapshot = {
                "item": dict(item),
                "files": [dict(f) for f in files],
                "events": [dict(e) for e in events],
            }
            job_id = self._id()
            self._exports.insert(
                conn,
                {
                    "id": job_id,
                    "item_id": item_id,
                    "owner_id": owner_id,
                    "item_revision": item["revision"],
                    "status": "queued",
                    "snapshot": json.dumps(snapshot, ensure_ascii=False),
                    "artifact_path": None,
                    "error": None,
                    "created_at": ts,
                    "updated_at": ts,
                    "expires_at": None,
                },
            )
            return export_job_out(self._exports.get_any(conn, job_id))

    def get(self, owner_id: str, job_id: str) -> ExportJobOut:
        with self._db.read() as conn:
            row = self._exports.get(conn, job_id, owner_id)
            if row is None:
                raise errors.not_found("导出任务不存在或不属于当前用户")
            return export_job_out(row)

    def run(self, job_id: str) -> None:
        with self._db.transaction() as conn:
            if not self._exports.claim(conn, job_id, to_rfc3339_z(self._clock())):
                return
            job = self._exports.get_any(conn, job_id)

        artifact: Path | None = None
        try:
            snapshot = json.loads(job["snapshot"])
            payload = self._build_zip(snapshot)
            self._exports_dir.mkdir(parents=True, exist_ok=True)
            artifact = self._exports_dir / f"{job_id}.zip"
            artifact.write_bytes(payload)
            now = utc_now()
            expires = (now + timedelta(seconds=self._settings.export_ttl_seconds)).replace(
                microsecond=0
            )
            self._mark(
                job_id,
                {
                    "status": "succeeded",
                    "artifact_path": str(artifact),
                    "error": None,
                    "expires_at": expires.isoformat().replace("+00:00", "Z"),
                    "updated_at": to_rfc3339_z(self._clock()),
                },
            )
        except Exception as exc:  # noqa: BLE001
            if artifact is not None:
                try:
                    artifact.unlink(missing_ok=True)
                except OSError:
                    pass
            message = (
                _EVIDENCE_INTEGRITY_MESSAGE
                if isinstance(exc, EvidenceIntegrityError)
                else _EXPORT_FAILED_MESSAGE
            )
            self._mark(
                job_id,
                {
                    "status": "failed",
                    "artifact_path": None,
                    "expires_at": None,
                    "error": json.dumps(
                        {"code": "EXPORT_FAILED", "message": message},
                        ensure_ascii=False,
                    ),
                    "updated_at": to_rfc3339_z(self._clock()),
                },
            )

    def open_content(self, owner_id: str, job_id: str) -> tuple[bytes, str]:
        with self._db.read() as conn:
            job = self._exports.get(conn, job_id, owner_id)
            if job is None:
                raise errors.not_found("导出任务不存在或不属于当前用户")
            if job["status"] == "failed":
                code, message = _safe_download_failure(job.get("error"))
                raise errors.ApiError(code=code, http_status=409, message=message)
            if job["status"] != "succeeded":
                raise errors.export_not_ready()
            if self._is_expired(job.get("expires_at")):
                raise errors.export_expired()
            path = Path(job["artifact_path"])
            try:
                payload = path.read_bytes()
            except FileNotFoundError as exc:
                # Another same-process container may have deleted this snapshot.
                raise errors.export_not_ready() from exc
            filename = f"aftercare-{job['item_id']}-r{job['item_revision']}.zip"
            return payload, filename

    @staticmethod
    def _is_expired(expires_at: str | None) -> bool:
        if not expires_at:
            return False
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return utc_now() > dt

    def _mark(self, job_id: str, values: dict) -> None:
        with self._db.transaction() as conn:
            self._exports.update(conn, job_id, values)

    def _build_zip(self, snapshot: dict) -> bytes:
        item = snapshot["item"]
        files = snapshot["files"]
        events = snapshot["events"]

        buffer = io.BytesIO()
        manifest_files = []
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for f in files:
                ext = _EXT_BY_MIME.get(f["mime_type"], "bin")
                zip_path = f"evidence/{f['id']}.{ext}"
                try:
                    evidence = self._storage.read(f["storage_key"])
                except FileNotFoundError as exc:
                    raise EvidenceIntegrityError() from exc
                if (
                    len(evidence) != f["size_bytes"]
                    or hashlib.sha256(evidence).hexdigest() != f["sha256"]
                ):
                    raise EvidenceIntegrityError()
                archive.writestr(zip_path, evidence)
                manifest_files.append(
                    {
                        "fileId": f["id"],
                        "name": f["name"],
                        "sha256": f["sha256"],
                        "sizeBytes": f["size_bytes"],
                        "zipPath": zip_path,
                    }
                )
            manifest = {
                "itemId": item["id"],
                "revision": item["revision"],
                "files": manifest_files,
                "note": "" if files else "未附原始凭证",
            }
            archive.writestr(
                "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
            )
            archive.writestr("report.html", _render_report(item, events, bool(files)))
        return buffer.getvalue()


def _safe_download_failure(raw: str | None) -> tuple[str, str]:
    try:
        error = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        error = {}
    if not isinstance(error, dict):
        error = {}
    if error.get("code") == "WORKER_RESTARTED":
        return "WORKER_RESTARTED", _WORKER_RESTARTED_MESSAGE
    if error.get("code") == "EVIDENCE_REMOVED":
        return "EVIDENCE_REMOVED", "相关凭证已删除，请重新提取或导出"
    if (
        error.get("code") == "EXPORT_FAILED"
        and error.get("message") == _EVIDENCE_INTEGRITY_MESSAGE
    ):
        return "EXPORT_FAILED", _EVIDENCE_INTEGRITY_MESSAGE
    # Older persisted failures can contain raw paths or provider details. Only
    # established safe errors may be sent in the download response.
    return "EXPORT_FAILED", _EXPORT_FAILED_MESSAGE


def _render_report(item: dict, events: list[dict], has_files: bool) -> str:
    def e(value) -> str:
        return html.escape("" if value is None else str(value))

    rows = [
        ("名称", item["name"]),
        ("型号", item["model"]),
        ("分类", item["category"]),
        ("商家", item["merchant"]),
        ("金额(分)", item["price_in_cents"]),
        ("购买日期", item["purchase_date"]),
        ("商家承诺", item["quote"]),
        ("时长", item["duration"]),
        ("截止日期", item["deadline"]),
        ("状态", item["status"]),
        ("来源", item["source"]),
        ("版本", item["revision"]),
    ]
    fields_html = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in rows)
    timeline_html = "".join(
        f"<li><time>{e(ev['date'])}</time> {e(ev['title'])}<span>{e(ev['note'])}</span></li>"
        for ev in events
    )
    if not timeline_html:
        timeline_html = "<li>暂无事件</li>"
    attachment_note = "" if has_files else "<p>未附原始凭证</p>"
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        f"<title>{e(item['name'])} - 售后有据</title></head><body>"
        "<h1>售后有据 · 档案说明</h1>"
        f"<table>{fields_html}</table>"
        "<h2>事件时间线</h2>"
        f"<ul>{timeline_html}</ul>"
        f"{attachment_note}"
        "<p>本档案为用户录入与人工核对结果，不代表商家承诺、证据鉴真或法律结论。</p>"
        "</body></html>"
    )
