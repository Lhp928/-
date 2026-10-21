"""人工核对接口（P1）：POST /items/{itemId}/confirm。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.deps import (
    get_container,
    get_current_user,
    hash_json_payload,
    require_idempotency_key,
)
from app.api.response import envelope
from app.api.contract import error_responses
from app.application.container import Container
from app.schemas.common import Envelope
from app.schemas.confirm import ConfirmRequest
from app.schemas.item import ItemOut

router = APIRouter(prefix="/items", tags=["P1 凭证与核对"])


@router.post("/{itemId}/confirm", response_model=Envelope[ItemOut], operation_id="confirmItem", responses=error_responses(409, 410))
def confirm_item(
    request: Request,
    itemId: str,
    payload: ConfirmRequest,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    fields = {
        "name": payload.fields.name,
        "model": payload.fields.model,
        "category": payload.fields.category.value,
        "merchant": payload.fields.merchant,
        "price_in_cents": payload.fields.price_in_cents,
        "purchase_date": (
            payload.fields.purchase_date.isoformat() if payload.fields.purchase_date else None
        ),
        "quote": payload.fields.quote,
        "duration": payload.fields.duration,
        "deadline": (
            payload.fields.deadline.isoformat() if payload.fields.deadline else None
        ),
    }
    request_hash = hash_json_payload(payload.model_dump(by_alias=True, mode="json"))

    def handler() -> tuple[int, dict]:
        item = container.confirm_service.confirm(
            user_id,
            itemId,
            payload.expected_revision,
            fields,
            payload.extraction_job_id,
            payload.used_suggestion_fields,
        )
        return 200, envelope(request, item).model_dump(by_alias=True)

    status, body = container.idempotency.run(
        user_id=user_id,
        method="POST",
        path=request.url.path,
        key=idem_key,
        request_hash=request_hash,
        handler=handler,
    )
    return JSONResponse(status_code=status, content=body)
