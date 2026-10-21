"""请求依赖：容器、当前用户、幂等键、输入归一化。"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from enum import Enum
from typing import Any
from uuid import UUID

from fastapi import Header, Request, Security
from fastapi.security import APIKeyCookie

from app.application.container import Container
from app.core import errors
from app.core.sessions import verify_session_cookie

session_cookie = APIKeyCookie(name="aftercare_session", scheme_name="sessionCookie", auto_error=False)


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_current_user(request: Request, cookie: str | None = Security(session_cookie)) -> str:
    """解析当前会话用户。

    开发模式注入固定测试用户；生产模式验证服务端签名与会话到期时间。
    """
    container = get_container(request)
    settings = container.settings
    if settings.dev_user_id is not None:
        return settings.dev_user_id
    user_id = verify_session_cookie(
        cookie if settings.session_cookie_name == "aftercare_session" else request.cookies.get(settings.session_cookie_name),
        settings.session_secret,
    )
    if user_id is None:
        raise errors.unauthenticated()
    return user_id


def require_idempotency_key(
    idempotency_key: UUID = Header(..., alias="Idempotency-Key"),
) -> str:
    return str(idempotency_key)


def hash_json_payload(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def hash_upload(data: bytes, filename: str, kind: str, expected_revision: str) -> str:
    digest = hashlib.sha256()
    digest.update(data)
    digest.update(b"|")
    digest.update((filename or "").encode("utf-8"))
    digest.update(b"|")
    digest.update((kind or "").encode("utf-8"))
    digest.update(b"|")
    digest.update((expected_revision or "").encode("utf-8"))
    return digest.hexdigest()


def encode_scalar(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


