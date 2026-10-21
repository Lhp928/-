"""行 -> 响应模型映射。"""

from __future__ import annotations

import json

from app.schemas.extraction import (
    EvidenceReference,
    ExtractionJobOut,
    ExtractionResultOut,
    FieldCandidate,
    JobErrorOut,
)
from app.schemas.export import ExportJobOut
from app.schemas.item import Counts, EvidenceFileOut, ItemOut, TimelineEventOut


def file_out(row: dict) -> EvidenceFileOut:
    return EvidenceFileOut(
        id=row["id"],
        name=row["name"],
        kind=row["kind"],
        mime_type=row["mime_type"],
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        uploaded_at=row["uploaded_at"],
    )


def event_out(row: dict) -> TimelineEventOut:
    return TimelineEventOut(
        id=row["id"],
        date=row["date"],
        title=row["title"],
        note=row["note"],
    )


def item_out(item_row: dict, file_rows: list[dict], event_rows: list[dict]) -> ItemOut:
    return ItemOut(
        name=item_row["name"],
        model=item_row["model"],
        category=item_row["category"],
        merchant=item_row["merchant"],
        price_in_cents=item_row["price_in_cents"],
        purchase_date=item_row["purchase_date"],
        quote=item_row["quote"],
        duration=item_row["duration"],
        deadline=item_row["deadline"],
        id=item_row["id"],
        status=item_row["status"],
        source=item_row["source"],
        missing=item_row["missing"],
        icon=item_row["icon"],
        art=item_row["art"],
        files=[file_out(r) for r in file_rows],
        events=[event_out(r) for r in event_rows],
        revision=item_row["revision"],
        created_at=item_row["created_at"],
        updated_at=item_row["updated_at"],
    )


def counts_out(values: tuple[int, int, int]) -> Counts:
    all_n, pending_n, confirmed_n = values
    return Counts(all=all_n, pending=pending_n, confirmed=confirmed_n)


def _candidate(raw: dict) -> FieldCandidate:
    return FieldCandidate(
        value=raw.get("value"),
        evidence=[
            EvidenceReference(file_id=e["fileId"], quote=e["quote"])
            for e in raw.get("evidence", [])
        ],
    )


def extraction_result_out(raw: dict) -> ExtractionResultOut:
    fields = raw.get("fields", {})
    return ExtractionResultOut(
        fields={
            "name": _candidate(fields.get("name", {})),
            "model": _candidate(fields.get("model", {})),
            "category": _candidate(fields.get("category", {})),
            "merchant": _candidate(fields.get("merchant", {})),
            "price_in_cents": _candidate(fields.get("priceInCents", {})),
            "purchase_date": _candidate(fields.get("purchaseDate", {})),
            "quote": _candidate(fields.get("quote", {})),
            "duration": _candidate(fields.get("duration", {})),
            "deadline": _candidate(fields.get("deadline", {})),
        },
        warnings=list(raw.get("warnings", [])),
    )


def _decode(raw):
    if isinstance(raw, str):
        return json.loads(raw) if raw else None
    return raw


def extraction_job_out(row: dict) -> ExtractionJobOut:
    result_raw = _decode(row.get("result"))
    error_raw = _decode(row.get("error"))
    return ExtractionJobOut(
        id=row["id"],
        item_id=row["item_id"],
        item_revision=row["item_revision"],
        status=row["status"],
        result=extraction_result_out(result_raw) if result_raw else None,
        error=JobErrorOut(**error_raw) if error_raw else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def export_job_out(row: dict) -> ExportJobOut:
    error_raw = _decode(row.get("error"))
    return ExportJobOut(
        id=row["id"],
        item_id=row["item_id"],
        item_revision=row["item_revision"],
        status=row["status"],
        error=JobErrorOut(**error_raw) if error_raw else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        expires_at=row.get("expires_at"),
    )