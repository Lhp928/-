"""Bound request context and upload ingress before multipart parsing."""

from __future__ import annotations

import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.formparsers import MultiPartException
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.exception_handlers import build_error_response, log_internal_error
from app.core.config import Settings
from app.core.request_context import safe_request_id


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        state = scope.setdefault("state", {})
        state["request_id"] = safe_request_id(headers.get("X-Request-Id"))
        state["diagnostic_id"] = f"diag_{uuid.uuid4().hex}"
        request = Request(scope)
        response_started = False

        async def identified_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                MutableHeaders(scope=message)["X-Request-Id"] = state["request_id"]
            await send(message)

        if self.settings.enforce_origin and self.settings.frontend_origin and scope["method"] in {"POST", "PATCH", "PUT", "DELETE"}:
            origin = headers.get("Origin")
            if origin and origin != self.settings.frontend_origin:
                response = build_error_response(request, 403, "FORBIDDEN", "来源不被允许")
                await response(scope, receive, identified_send)
                return

        if (scope["method"] in {"PUT", "DELETE"}
                and scope["path"].rstrip("/") == self.settings.api_prefix + "/settings/ocr-key"):
            limit = 2048
            declared = headers.get("Content-Length")
            if declared is not None and (not declared.isascii() or not declared.isdecimal() or len(declared) > 20):
                await build_error_response(request, 400, "BAD_REQUEST", "请求长度不合法")(scope, receive, identified_send)
                return
            body = bytearray()
            too_large = declared is not None and int(declared) > limit
            while not too_large:
                message = await receive()
                if message["type"] != "http.request":
                    await build_error_response(request, 400, "BAD_REQUEST", "请求体未完整接收")(scope, receive, identified_send)
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > limit:
                    too_large = True
                    break
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            if too_large:
                await build_error_response(request, 413, "REQUEST_TOO_LARGE", "密钥设置请求超过大小限制")(scope, receive, identified_send)
                return
            delivered = False

            async def credential_receive():
                nonlocal delivered
                if delivered:
                    return {"type": "http.disconnect"}
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            receive = credential_receive

        upload_prefix = self.settings.api_prefix + "/items/"
        is_upload = scope["method"] == "POST" and scope["path"].startswith(upload_prefix) and scope["path"].rstrip("/").endswith("/files")
        limit = self.settings.max_image_bytes + 64 * 1024
        if is_upload:
            content_length = headers.get("Content-Length")
            if content_length is not None:
                if not content_length.isascii() or not content_length.isdecimal() or len(content_length) > 20:
                    response = build_error_response(request, 400, "BAD_REQUEST", "请求长度不合法")
                    await response(scope, receive, identified_send)
                    return
                if int(content_length) > limit:
                    response = build_error_response(request, 413, "FILE_TOO_LARGE", "上传请求超过大小限制")
                    await response(scope, receive, identified_send)
                    return
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if is_upload and message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    state["upload_limit_exceeded"] = True
                    # This exception makes the parser close every partial temp file.
                    # Request.form maps it to 400; our handler restores the ingress 413.
                    raise MultiPartException("上传请求超过大小限制")
            return message

        try:
            await self.app(scope, bounded_receive, identified_send)
        except Exception as exc:
            # Consume unexpected failures here: re-raising after a safe 500 would
            # make the ASGI server log a traceback with paths and exception text.
            log_internal_error(request, exc)
            if not response_started:
                response = build_error_response(request, 500, "INTERNAL_ERROR", "服务器内部错误，请稍后重试")
                await response(scope, receive, identified_send)
