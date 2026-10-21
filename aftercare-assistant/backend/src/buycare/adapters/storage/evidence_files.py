"""受控本地文件存储（实现 ``EvidenceFileStore`` 端口）。

安全约束：
- 任何由 ``storage_key`` 解析出的路径，``resolve`` 后必须位于 ``base_dir`` 之内，
  否则抛 ``ValueError``（防目录穿越）；
- ``store_original`` 只复制、不移动，且绝不覆盖已存在文件；
- ``storage_key`` 为相对路径字符串，如 ``"2026/10/<uuid>.png"``。
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 仅用于类型标注，运行时不引入 modules 依赖
    from ...modules.evidence.ports import EvidenceFileStore

# OCR 预处理副本的文件名后缀，始终与原件区分，避免覆盖原件。
_PROCESSING_SUFFIX = ".processing"


class LocalEvidenceFileStore:
    """基于本地目录的受控文件存储。"""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _resolve_within(self, storage_key: str) -> Path:
        """把相对 ``storage_key`` 解析为受控目录内的绝对路径。"""
        if not storage_key or not str(storage_key).strip():
            raise ValueError("storage_key 不能为空")
        key_path = Path(storage_key)
        if key_path.is_absolute() or key_path.drive:
            raise ValueError(f"storage_key 必须是相对路径: {storage_key!r}")

        base = self._base_dir.resolve()
        target = (base / key_path).resolve()
        # target 必须严格位于 base 之内（等于 base 也不允许）。
        if target == base or not target.is_relative_to(base):
            raise ValueError(f"storage_key 越界（目录穿越被拒绝）: {storage_key!r}")
        return target

    # --- EvidenceFileStore 端口实现 ---

    def store_original(self, source: Path, storage_key: str) -> None:
        """复制原件到受控目录；绝不移动、绝不覆盖已存在文件。"""
        target = self._resolve_within(storage_key)
        source = Path(source)
        if target.exists():
            raise FileExistsError(f"目标文件已存在，拒绝覆盖: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        # copyfile 复制内容；先做存在性检查以避免覆盖。
        shutil.copyfile(source, target)

    def resolve_read(self, storage_key: str) -> Path:
        """返回受控目录内可读取的路径；越界抛 ``ValueError``。"""
        return self._resolve_within(storage_key)

    def make_processing_copy(self, storage_key: str) -> Path:
        """复制一份供 OCR 预处理使用（不改动原件）。"""
        source = self._resolve_within(storage_key)
        if not source.is_file():
            raise FileNotFoundError(f"原始凭证不存在: {source}")
        target = source.with_name(f"{source.stem}{_PROCESSING_SUFFIX}{source.suffix}")
        shutil.copyfile(source, target)
        return target

    def exists(self, storage_key: str) -> bool:
        """判断受控目录内是否存在该键对应的文件；越界同样抛 ``ValueError``。"""
        return self._resolve_within(storage_key).is_file()


# 类型检查期断言实现满足端口（不影响运行时）。
if TYPE_CHECKING:
    def _assert_implements(store: "LocalEvidenceFileStore") -> "EvidenceFileStore":
        return store  # pragma: no cover