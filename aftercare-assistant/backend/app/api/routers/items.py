"""物品接口（P0）：列表、创建、详情、修改。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.deps import (
    encode_scalar,
    get_container,
    get_current_user,
    hash_json_payload,
    require_idempotency_key,
)
from app.api.response import envelope
from app.api.contract import error_responses
from app.application.container import Container
from app.schemas.common import Envelope
from app.schemas.item import (
    CreateItemRequest,
    DeleteItemData,
    DeleteItemRequest,
    ItemListData,
    ItemOut,
    PatchItemRequest,
)

router = APIRouter(prefix="/items", tags=["P0 物品"])


@router.get("", response_model=Envelope[ItemListData], operation_id="listItems")
def list_items(
    request: Request,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Envelope:
    items, counts = container.item_service.list(user_id)
    return envelope(request, ItemListData(items=items, counts=counts))


@router.post("", status_code=201, response_model=Envelope[ItemOut], operation_id="createItem", responses=error_responses(409, 410))
def create_item(
    request: Request,
    payload: CreateItemRequest,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    data = {
        "name": payload.name,
        "model": payload.model,
        "category": payload.category.value,
        "merchant": payload.merchant,
        "price_in_cents": payload.price_in_cents,
        "purchase_date": payload.purchase_date.isoformat() if payload.purchase_date else None,
        "quote": payload.quote,
    }
    request_hash = hash_json_payload(payload.model_dump(by_alias=True, mode="json"))

    def handler() -> tuple[int, dict]:
        item = container.item_service.create(user_id, data)
        return 201, envelope(request, item).model_dump(by_alias=True)

    status, body = container.idempotency.run(
        user_id=user_id,
        method="POST",
        path=request.url.path,
        key=idem_key,
        request_hash=request_hash,
        handler=handler,
    )
    return JSONResponse(status_code=status, content=body)


@router.delete("/{itemId}", response_model=Envelope[DeleteItemData],
               operation_id="deleteItem", responses=error_responses(409, 410))
def delete_item(
    request: Request, itemId: str, payload: DeleteItemRequest,
    container: Container = Depends(get_container), user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    def handler() -> tuple[int, dict]:
        data = container.delete_item_service.delete(user_id, itemId, payload.expected_revision, idem_key)
        return 200, envelope(request, data).model_dump(by_alias=True)

    status, body = container.idempotency.run(
        user_id=user_id, method="DELETE", path=request.url.path, key=idem_key,
        request_hash=hash_json_payload(payload.model_dump(by_alias=True, mode="json")), handler=handler,
    )
    return JSONResponse(status_code=status, content=body)


@router.get("/{itemId}", response_model=Envelope[ItemOut], operation_id="getItem")
def get_item(
    request: Request,
    itemId: str,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Envelope:
    return envelope(request, container.item_service.get(user_id, itemId))


@router.patch("/{itemId}", response_model=Envelope[ItemOut], operation_id="patchItem", responses=error_responses(409))
def patch_item(
    request: Request,
    itemId: str,
    payload: PatchItemRequest,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Envelope:
    changes = payload.changes.model_dump(exclude_unset=True)
    normalized = {key: encode_scalar(value) for key, value in changes.items()}
    item = container.item_service.patch(user_id, itemId, payload.expected_revision, normalized)
    return envelope(request, item)
