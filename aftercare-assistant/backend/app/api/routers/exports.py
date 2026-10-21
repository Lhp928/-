"""导出任务接口（P2）。"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse, Response

from app.api.deps import (
    get_container,
    get_current_user,
    hash_json_payload,
    require_idempotency_key,
)
from app.api.response import envelope
from app.api.contract import error_responses
from app.application.container import Container
from app.jobs import run_export_job
from app.schemas.common import Envelope
from app.schemas.export import ExportJobOut, ExportRequest

router = APIRouter(tags=["P2 导出"])


@router.post(
    "/items/{itemId}/exports",
    status_code=202,
    response_model=Envelope[ExportJobOut],
    operation_id="createExport",
    responses=error_responses(409, 410),
)
def create_export(
    request: Request,
    itemId: str,
    payload: ExportRequest,
    background: BackgroundTasks,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    request_hash = hash_json_payload(payload.model_dump(by_alias=True, mode="json"))

    def handler() -> tuple[int, dict]:
        job = container.export_service.create(
            user_id, itemId, payload.expected_revision, payload.format
        )
        background.add_task(run_export_job, container, job.id)
        return 202, envelope(request, job).model_dump(by_alias=True)

    status, body = container.idempotency.run(
        user_id=user_id,
        method="POST",
        path=request.url.path,
        key=idem_key,
        request_hash=request_hash,
        handler=handler,
    )
    return JSONResponse(status_code=status, content=body)


@router.get("/exports/{jobId}", response_model=Envelope[ExportJobOut], operation_id="getExport")
def get_export(
    request: Request,
    jobId: str,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Envelope:
    return envelope(request, container.export_service.get(user_id, jobId))


@router.get("/exports/{jobId}/content", operation_id="downloadExport", response_class=Response,
            responses={**error_responses(409, 410), 200: {"description": "ZIP 证据包", "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}})
def download_export(
    request: Request,
    jobId: str,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Response:
    data, filename = container.export_service.open_content(user_id, jobId)
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return Response(content=data, media_type="application/zip", headers=headers)
