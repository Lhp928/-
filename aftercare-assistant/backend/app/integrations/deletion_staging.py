"""同盘可恢复删除：事务提交前只移动，提交后才清除字节。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable
from uuid import UUID


def export_artifact_keys(root: Path, job_id: str, artifact_path: str | None) -> list[str]:
    """服务器 UUID 任务的固定 ZIP 也可能在硬中断后未登记 artifact_path。"""
    keys: set[str] = set()
    try:
        UUID(job_id)
    except (ValueError, TypeError, AttributeError):
        pass  # Legacy opaque IDs are handled only through their recorded path.
    else:
        # Validate the original spelling as well; UUID() accepts brace/URN forms.
        if all(character in "0123456789abcdefABCDEF-" for character in job_id):
            keys.add(f"{job_id}.zip")
    if artifact_path:
        artifact = Path(artifact_path).resolve()
        base = Path(root).resolve()
        if artifact == base or not artifact.is_relative_to(base):
            raise RuntimeError("导出资源路径越界")
        keys.add(artifact.relative_to(base).as_posix())
    return sorted(keys)


class DeletionStaging:
    def __init__(self, root: Path, resource: str) -> None:
        if resource not in {"evidence", "exports"}:
            raise ValueError("非法删除资源类型")
        self.root = Path(root).resolve()
        # A valid installation may store images and ZIPs under the same root.
        # Their recovery predicates must never inspect each other's staging files.
        self.directory = self.root / ".deleting" / resource

    def _paths(self, relative: str) -> tuple[Path, Path]:
        key = Path(relative)
        if not relative or key.is_absolute() or key.drive or ".deleting" in key.parts:
            raise ValueError("非法删除资源路径")
        original = (self.root / key).resolve()
        staged = (self.directory / key).resolve()
        if (
            original == self.root or not original.is_relative_to(self.root)
            or staged == self.directory or not staged.is_relative_to(self.directory)
        ):
            raise ValueError("删除资源路径越界")
        return original, staged

    def stage(self, relative: str) -> bool:
        original, staged = self._paths(relative)
        if staged.exists():
            raise RuntimeError("存在待恢复的删除资源")
        if not original.exists():
            return False
        staged.parent.mkdir(parents=True, exist_ok=True)
        os.replace(original, staged)
        return True

    def restore(self, relative: str) -> None:
        original, staged = self._paths(relative)
        if not staged.exists():
            return
        if original.exists():
            raise RuntimeError("恢复目标已存在")
        original.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged, original)

    def purge(self, relative: str) -> None:
        _, staged = self._paths(relative)
        staged.unlink(missing_ok=True)

    def recover(self, still_referenced: Callable[[str], bool]) -> None:
        """只在数据库首进程持锁启动时调用；不触及进行中的删除。"""
        if not self.directory.exists():
            return
        for staged in self.directory.rglob("*"):
            if not staged.is_file():
                continue
            relative = staged.relative_to(self.directory).as_posix()
            if still_referenced(relative):
                self.restore(relative)
            else:
                self.purge(relative)
