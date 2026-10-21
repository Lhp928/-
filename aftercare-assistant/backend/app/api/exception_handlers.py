"""全局异常处理器：统一错误结构，覆盖 400/401/404/409/413/415/422/429/500/503。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.response import request_id
from app.core.errors import ApiError
from app.schemas.common import ErrorDetail, ErrorEnvelope

_logger = logging.getLogger("aftercare")

_STATUS_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "BAD_REQUEST",
    409: "CONFLICT",
    410: "EXPORT_EXPIRED",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_FILE_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    503: "AI_UNAVAILABLE",
}


def log_internal_error(request: Request, exc: Exception) -> None:
    _logger.error("未处理异常 diagnosticId=%s type=%s", getattr(request.state, "diagnostic_id", "unknown"), type(exc).__name__)


def build_error_response(request: Request, status: int, code: str, message: str, field_errors=None, details=None) -> JSONResponse:
    payload = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            field_errors=field_errors or {},
            details=details or {},
        ),
        request_id=request_id(request),
    ).model_dump(by_alias=True)
    headers = {"X-Request-Id": payload["requestId"]}
    if status == 413:
        headers["Connection"] = "close"
    return JSONResponse(status_code=status, content=payload, headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return build_error_response(
            request, exc.http_status, exc.code, exc.message, exc.field_errors, exc.details
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        if any(err.get("type") == "json_invalid" for err in errors):
            return build_error_response(request, 400, "BAD_REQUEST", "请求体不是合法 JSON")
        field_errors: dict[str, str] = {}
        for err in errors:
            loc = [part for part in err.get("loc", ()) if not isinstance(part, int)]
            if loc and loc[0] in ("body", "query", "path", "header", "cookie"):
                loc = loc[1:]
            field = ".".join(str(part) for part in loc) or "request"
            field_errors.setdefault(field, err.get("msg", "字段不合法"))
        return build_error_response(request, 422, "VALIDATION_ERROR", "请修正表单错误", field_errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code == 400 and getattr(request.state, "upload_limit_exceeded", False):
            return build_error_response(request, 413, "FILE_TOO_LARGE", "上传请求超过大小限制")
        code = _STATUS_CODES.get(exc.status_code, "INTERNAL_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        if exc.status_code >= 500:
            message = "服务器内部错误，请稍后重试"
        response = build_error_response(request, exc.status_code, code, message)
        for name, value in (exc.headers or {}).items():
            if name.lower() in {"retry-after", "www-authenticate"}:
                response.headers[name] = value
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log_internal_error(request, exc)
        return build_error_response(request, 500, "INTERNAL_ERROR", "服务器内部错误，请稍后重试")
