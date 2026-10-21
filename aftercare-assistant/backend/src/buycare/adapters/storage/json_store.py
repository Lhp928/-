"""通用原子 JSON 读写（契约 4.8）。

- 写入：临时文件 + ``os.replace`` 原子替换，父目录自动创建；
- 读取：损坏 / 空 / 非对象 JSON 抛出 ``JsonStoreError``；文件不存在抛 ``FileNotFoundError``。
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import ContextManager, Iterator, Protocol, runtime_checkable

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class JsonStoreError(Exception):
    """JSON 内容损坏、为空或结构非法时抛出。"""


@runtime_checkable
class JsonStore(Protocol):
    """通用原子读写协议。"""

    def read(self, path: Path) -> dict:
        """读取 JSON 对象；不存在抛 ``FileNotFoundError``，损坏抛 ``JsonStoreError``。"""
        ...

    def write(self, path: Path, obj: dict) -> None:
        """以“临时文件 + os.replace”方式原子写入 ``obj``。"""
        ...

    def locked(self, path: Path) -> ContextManager[None]:
        ...


class AtomicJsonStore:
    """``JsonStore`` 的本地文件实现。"""

    @contextmanager
    def locked(self, path: Path) -> Iterator[None]:
        """Hold a thread/process lock; process exit automatically releases it."""
        path = Path(path).resolve()
        key = os.path.normcase(str(path))
        with _LOCKS_GUARD:
            lock = _LOCKS.setdefault(key, threading.Lock())
        with lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a+b") as handle:
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                deadline = time.monotonic() + 30
                while True:
                    try:
                        handle.seek(0)
                        if os.name == "nt":
                            import msvcrt

                            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("确认提交正在进行，请稍后重试") from None
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    if os.name == "nt":
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def read(self, path: Path) -> dict:
        # 不 catch FileNotFoundError：由调用方（仓库）决定“不存在”的语义。
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError as exc:  # 权限 / IO 错误
            raise JsonStoreError(f"读取 JSON 文件失败: {path}") from exc

        if not raw.strip():
            raise JsonStoreError(f"JSON 文件为空: {path}")

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise JsonStoreError(f"JSON 文件损坏: {path}") from exc

        if not isinstance(data, dict):
            raise JsonStoreError(f"JSON 顶层必须是对象(dict): {path}")
        return data

    def write(self, path: Path, obj: dict) -> None:
        if not isinstance(obj, dict):
            raise JsonStoreError("待写入内容必须是对象(dict)")

        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)

        # 同一目录内建临时文件，保证 os.replace 是同一文件系统上的原子重命名。
        fd, tmp_name = tempfile.mkstemp(
            dir=str(parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(obj, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, path)
        except Exception:
            # 写入 / 替换失败时清理临时文件，避免残留。
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise
