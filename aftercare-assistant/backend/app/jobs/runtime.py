"""Single-process ownership of a database's in-process background jobs.

The OS releases the lock when its process exits, including abnormal exits. A new
owner can therefore recover interrupted jobs without failing a live worker's jobs.
Containers in the same process share ownership and recover only once.
"""

from __future__ import annotations

import os
import threading
import weakref
from pathlib import Path
from typing import Callable

_OWNERS: weakref.WeakValueDictionary[tuple[int, str], JobRuntime] = weakref.WeakValueDictionary()
_OWNERS_LOCK = threading.Lock()


class JobRuntime:
    def __init__(self, database_path: Path) -> None:
        lock_path = database_path.with_name(f"{database_path.name}.worker.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = lock_path.open("a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise RuntimeError(
                "同一数据库只支持一个后端进程；已有实例运行，请勿使用多个 worker"
            ) from exc
        self._handle = handle
        self._recovered = False
        self._recovery_lock = threading.Lock()

    def recover_once(self, recover: Callable[[], None]) -> None:
        with self._recovery_lock:
            if not self._recovered:
                recover()
                self._recovered = True

    def __del__(self) -> None:
        # Closing the descriptor releases the OS lock; do not delete the lock
        # file, as replacing it could allow two processes to own different files.
        handle = getattr(self, "_handle", None)
        if handle is not None:
            handle.close()


def acquire_job_runtime(database_path: Path) -> JobRuntime:
    path = Path(database_path).resolve()
    key = (os.getpid(), os.path.normcase(str(path)))
    with _OWNERS_LOCK:
        owner = _OWNERS.get(key)
        if owner is None:
            owner = JobRuntime(path)
            _OWNERS[key] = owner
        return owner
