"""AI 提取任务接口（P1）。"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request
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
from app.jobs import run_extraction_job
from app.schemas.common import Envelope
from app.schemas.extraction import ExtractionJobOut, ExtractionRequest

router = APIRouter(tags=["P1 凭证与核对"])


@router.post(
    "/items/{itemId}/extractions",
    status_code=202,
    response_model=Envelope[ExtractionJobOut],
    operation_id="createExtraction",
    responses=error_responses(409, 410, 503),
)
def create_extraction(
    request: Request,
    itemId: str,
    payload: ExtractionRequest,
    background: BackgroundTasks,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
    idem_key: str = Depends(require_idempotency_key),
) -> JSONResponse:
    request_hash = hash_json_payload(payload.model_dump(by_alias=True, mode="json"))

    def handler() -> tuple[int, dict]:
        job = container.extraction_service.create(
            user_id, itemId, payload.expected_revision, payload.file_ids
        )
        background.add_task(run_extraction_job, container, job.id)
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


@router.get("/extractions/{jobId}", response_model=Envelope[ExtractionJobOut], operation_id="getExtraction")
def get_extraction(
    request: Request,
    jobId: str,
    container: Container = Depends(get_container),
    user_id: str = Depends(get_current_user),
) -> Envelope:
    return envelope(request, container.extraction_service.get(user_id, jobId))
