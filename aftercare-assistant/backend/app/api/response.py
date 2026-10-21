"""响应封装：统一 ``{data, requestId}``。"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from app.schemas.common import Envelope
from app.core.request_context import safe_request_id


def request_id(request: Request) -> str:
    value = getattr(request.state, "request_id", None)
    safe = safe_request_id(value)
    request.state.request_id = safe
    return safe


def envelope(request: Request, data) -> Envelope:
    return Envelope(data=data, request_id=request_id(request))


def json_envelope(request: Request, status_code: int, data) -> JSONResponse:
    body = envelope(request, data).model_dump(by_alias=True)
    return JSONResponse(status_code=status_code, content=body)
