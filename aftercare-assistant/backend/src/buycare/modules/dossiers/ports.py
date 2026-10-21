"""dossiers 端口（契约 4.2）。"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .domain import Dossier


class DossierNotFound(Exception):
    """档案不存在时抛出。"""


@runtime_checkable
class DossierRepository(Protocol):
    """档案持久化端口。"""

    def save(self, dossier: Dossier) -> None: ...

    def get(self, dossier_id: str) -> Dossier | None: ...

    def list(self) -> list[Dossier]: ...

    def exists(self, dossier_id: str) -> bool: ...