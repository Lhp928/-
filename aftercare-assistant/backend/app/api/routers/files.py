"""凭证上传与原文件读取（P1）。"""

from __future__ import annotations

from urllib.parse import quote
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    get_container,
    get_current_user,
    hash_json_payload,
    hash_upload,
    require_idempotency_key,
)
from app.api.response import envelope
from app.api.contract import error_responses
from app.api.uploads import read_bounded_upload
from app.application.container import Container
from app.core import errors
from app.schemas.common import Envelope
from app.schemas.file import DeleteEvidenceData, DeleteEvidenceRequest, UploadData


router = APIRouter(prefix="/items", tags=["P1 凭证与核对"])

_ASCII_FALLBACK = {"image/jpeg": "evidence.jpg", "image/png": "evidence.png", "image/webp": "evidence.webp"}


@router.post("/{itemId}/files", status_code=201, response_model=Envelope[UploadData], operation_id="uploadEvidence", responses=error_responses(409, 410, 413, 415))
async def upload_file(
    request: Request,
    itemId: str,
    file: UploadFile = File(...),
    kind: Literal["receipt", "warranty", "chat", "screenshot"] = Form(...),
    expected_revision: str = Form(..., alias="expectedRevision", min_length=1, max_length=19, pattern=r"^[0-9]+$"),
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    if int(expected_revision) < 1:
        raise errors.validation_error(
            "请修正表单错误", {"expectedRevision": "必须是十进制正整数字符串"}
        )
    revision = int(expected_revision)
    data = await read_bounded_upload(file, container.settings.max_image_bytes)
    filename = file.filename or ""

    def handler() -> tuple[int, dict]:
        file_out, item = container.upload_service.upload(
            user_id, itemId, revision, kind, filename, data
        )
        return 201, envelope(request, UploadData(file=file_out, item=item)).model_dump(
            by_alias=True
        )

    def execute_upload():
        return container.idempotency.run(
            user_id=user_id,
            method="POST",
            path=request.url.path,
            key=idem_key,
            request_hash=hash_upload(data, filename, kind, expected_revision),
            handler=handler,
        )

    status, body = await run_in_threadpool(execute_upload)
    return JSONResponse(status_code=status, content=body)


@router.delete("/{itemId}/files/{fileId}", response_model=Envelope[DeleteEvidenceData],
               operation_id="deleteEvidence", responses=error_responses(409, 410))
def delete_file(
    request: Request, itemId: str, fileId: str, payload: DeleteEvidenceRequest,
    container: Container = Depends(get_container), user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    def handler() -> tuple[int, dict]:
        data = container.delete_evidence_service.delete(user_id, itemId, fileId, payload.expected_revision)
        return 200, envelope(request, data).model_dump(by_alias=True)

    status, body = container.idempotency.run(
        user_id=user_id, method="DELETE", path=request.url.path, key=idem_key,
        request_hash=hash_json_payload(payload.model_dump(by_alias=True, mode="json")), handler=handler,
    )
    return JSONResponse(status_code=status, content=body)


@router.get("/{itemId}/files/{fileId}/content", operation_id="getEvidenceContent", response_class=Response,
            responses={200: {"description": "凭证原文件", "content": {mime: {"schema": {"type": "string", "format": "binary"}} for mime in _ASCII_FALLBACK}}})
def get_file_content(
    request: Request,
    itemId: str,
    fileId: str,
    download: bool = False,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Response:
    content = container.evidence_service.read(user_id, itemId, fileId)

    disposition = "attachment" if download else "inline"
    fallback = _ASCII_FALLBACK.get(content.mime_type, "evidence")
    encoded = quote(content.name, safe="")
    headers = {
        "Content-Disposition": (
            f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"
        ),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return Response(content=content.data, media_type=content.mime_type, headers=headers)
