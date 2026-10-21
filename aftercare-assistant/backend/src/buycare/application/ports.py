"""application 层自有的 JSON 存储端口（Protocol）。

背景：契约 4.7 要求两个用例依赖注入的 ``json_store`` 做草稿/结果落盘，但依赖方向
规定 application 不得 import adapters。因此在此声明 application 需要的**最小** JSON
读写协议；``adapters.storage.json_store.AtomicJsonStore`` 在结构上天然满足该协议，
由 bootstrap 注入，二者无需互相 import。
"""

from __future__ import annotations

from pathlib import Path
from typing import ContextManager, Protocol, runtime_checkable

from ..modules.deadlines.domain import DeadlineResult


@runtime_checkable
class JsonStorePort(Protocol):
    """application 需要的原子 JSON 读写能力。"""

    def read(self, path: Path) -> dict:
        """读取 JSON 对象；文件不存在抛 ``FileNotFoundError``。"""
        ...

    def write(self, path: Path, obj: dict) -> None:
        """原子写入 JSON 对象。"""
        ...

    def locked(self, path: Path) -> ContextManager[None]:
        """Serialize a recoverable multi-file operation at the given lock key."""
        ...


@runtime_checkable
class DeadlineResultStorePort(Protocol):
    """application 需要的期限结果保存能力。"""

    def save(self, result: DeadlineResult) -> str:
        """同档案/确认版本的相同结果复用引用；不同结果须拒绝覆盖。"""
        ...
