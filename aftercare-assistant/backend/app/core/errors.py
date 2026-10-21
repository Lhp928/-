"""统一错误模型与错误码。

契约要求：失败响应统一为 ``{"error": {code, message, fieldErrors, details}, "requestId": ...}``，
HTTP 状态码与 code 对应。本模块定义 ``ApiError`` 及工厂，供 API 层与业务层使用。
"""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """带 HTTP 状态码与契约错误码的领域异常。"""

    def __init__(
        self,
        *,
        code: str,
        http_status: int,
        message: str,
        field_errors: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message
        self.field_errors: dict[str, str] = dict(field_errors or {})
        self.details: dict[str, Any] = dict(details or {})


def bad_request(message: str = "请求格式错误", **kw: Any) -> ApiError:
    return ApiError(code="BAD_REQUEST", http_status=400, message=message, **kw)


def unauthenticated(message: str = "会话失效或未登录") -> ApiError:
    return ApiError(code="UNAUTHENTICATED", http_status=401, message=message)


def forbidden(message: str = "不允许执行此操作") -> ApiError:
    return ApiError(code="FORBIDDEN", http_status=403, message=message)


def not_found(message: str = "资源不存在") -> ApiError:
    return ApiError(code="NOT_FOUND", http_status=404, message=message)


def revision_conflict(message: str = "版本冲突，请重新读取详情") -> ApiError:
    return ApiError(code="REVISION_CONFLICT", http_status=409, message=message)


def idempotency_conflict(message: str = "同一幂等键已被不同请求占用") -> ApiError:
    return ApiError(code="IDEMPOTENCY_CONFLICT", http_status=409, message=message)


def request_in_progress(message: str = "相同幂等键的请求正在处理中") -> ApiError:
    return ApiError(code="REQUEST_IN_PROGRESS", http_status=409, message=message)


def resource_removed(message: str = "相关物品已删除，原请求不能重放") -> ApiError:
    return ApiError(code="RESOURCE_REMOVED", http_status=410, message=message)


def job_in_progress(job_id: str, message: str = "已有进行中的任务") -> ApiError:
    return ApiError(
        code="JOB_IN_PROGRESS",
        http_status=409,
        message=message,
        details={"jobId": job_id},
    )


def item_limit_reached(limit: int) -> ApiError:
    return ApiError(
        code="ITEM_LIMIT_REACHED",
        http_status=409,
        message=f"每个用户最多创建 {limit} 件物品",
        details={"limit": limit},
    )


def export_expired(message: str = "导出产物已过期，请重新申请") -> ApiError:
    return ApiError(code="EXPORT_EXPIRED", http_status=410, message=message)


def export_not_ready(message: str = "导出产物尚未就绪") -> ApiError:
    return ApiError(code="EXPORT_NOT_READY", http_status=409, message=message)


def file_too_large(message: str = "文件超过大小限制") -> ApiError:
    return ApiError(code="FILE_TOO_LARGE", http_status=413, message=message)


def unsupported_file_type(message: str = "不支持的文件类型") -> ApiError:
    return ApiError(code="UNSUPPORTED_FILE_TYPE", http_status=415, message=message)


def ai_unavailable(message: str = "AI 服务未配置或不可用") -> ApiError:
    return ApiError(code="AI_UNAVAILABLE", http_status=503, message=message)


def validation_error(
    message: str = "请修正表单错误", field_errors: dict[str, str] | None = None
) -> ApiError:
    return ApiError(
        code="VALIDATION_ERROR",
        http_status=422,
        message=message,
        field_errors=field_errors,
    )


def rate_limited(message: str = "请求过于频繁") -> ApiError:
    return ApiError(code="RATE_LIMITED", http_status=429, message=message)


def internal_error(message: str = "服务器内部错误") -> ApiError:
    return ApiError(code="INTERNAL_ERROR", http_status=500, message=message)
