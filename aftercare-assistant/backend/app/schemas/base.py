"""Pydantic 基类：请求模型严格 camelCase 输入，响应模型按 camelCase 输出。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class RequestModel(BaseModel):
    """请求体基类：仅接受 camelCase 字段，拒绝未知字段。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=False,
        extra="forbid",
        str_strip_whitespace=False,
    )


class ResponseModel(BaseModel):
    """响应体基类：序列化输出 camelCase。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )