"""evidence 端口（契约 4.3）。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from .domain import Evidence


class ImageValidationError(Exception):
    """图片校验失败（非图片 / 伪装格式 / 超字节 / 超像素 / 解码失败）。"""


@runtime_checkable
class EvidenceRepository(Protocol):
    """凭证元数据持久化端口。"""

    def save(self, evidence: Evidence) -> None: ...

    def get(self, evidence_id: str) -> Evidence | None: ...

    def list_by_dossier(self, dossier_id: str) -> list[Evidence]: ...

    def find_by_hash(self, dossier_id: str, sha256: str) -> Evidence | None: ...


@runtime_checkable
class EvidenceFileStore(Protocol):
    """受控文件存储端口。"""

    def store_original(self, source: Path, storage_key: str) -> None:
        """复制原件（不移动、不覆盖已存在文件）。"""
        ...

    def resolve_read(self, storage_key: str) -> Path:
        """解析受控目录内可读路径；越界抛 ``ValueError``。"""
        ...

    def make_processing_copy(self, storage_key: str) -> Path:
        """生成供 OCR 使用的预处理副本（不改原件）。"""
        ...

    def exists(self, storage_key: str) -> bool: ...