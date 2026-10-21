"""SQLite 连接与结构初始化。

- 单文件数据库，WAL 模式；
- 写事务使用 ``BEGIN IMMEDIATE`` 串行化，保证 revision 比较与幂等占位原子；
- 通过进程内锁 + ``check_same_thread=False`` 兼容 FastAPI 线程池。
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

_MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
_INIT_SQL = _MIGRATIONS_DIR / "0001_init.sql"
_IDEMPOTENCY_ATTEMPT_SQL = _MIGRATIONS_DIR / "0002_idempotency_attempt.sql"
_logger = logging.getLogger("aftercare")


class Database:
    """SQLite 访问封装。"""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._initialized = False

    @property
    def path(self) -> Path:
        return self._path

    def initialize(self) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            conn = self._connect()
            try:
                conn.executescript(_INIT_SQL.read_text(encoding="utf-8"))
                # 同进程多个容器可同时启动；列检查与迁移也需同一写事务。
                conn.execute("BEGIN IMMEDIATE")
                try:
                    columns = {row["name"] for row in conn.execute("PRAGMA table_info(idempotency_records)")}
                    if "attempt_token" not in columns:
                        conn.execute(_IDEMPOTENCY_ATTEMPT_SQL.read_text(encoding="utf-8"))
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()
            self._initialized = True

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self._path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """嵌套用例共享连接；只有最外层提交，内层失败回滚到保存点。"""
        with self._lock:
            active = getattr(self._local, "connection", None)
            if active is not None:
                self._local.sequence += 1
                savepoint = f"nested_{self._local.sequence}"
                callbacks: list[Callable[[], None]] = []
                committed: list[Callable[[], None]] = []
                active.execute(f"SAVEPOINT {savepoint}")
                self._local.rollback_frames.append(callbacks)
                self._local.commit_frames.append(committed)
                try:
                    yield active
                    active.execute(f"RELEASE SAVEPOINT {savepoint}")
                except BaseException:
                    try:
                        active.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                        active.execute(f"RELEASE SAVEPOINT {savepoint}")
                    finally:
                        self._run_rollback_callbacks(callbacks)
                    raise
                else:
                    self._local.rollback_frames[-2].extend(callbacks)
                    self._local.commit_frames[-2].extend(committed)
                finally:
                    self._local.rollback_frames.pop()
                    self._local.commit_frames.pop()
                return

            conn = self._connect()
            callbacks = []
            committed = []
            self._local.connection = conn
            self._local.sequence = 0
            self._local.rollback_frames = [callbacks]
            self._local.commit_frames = [committed]
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                self._run_rollback_callbacks(callbacks)
                raise
            else:
                # Only the durable outer COMMIT permits irreversible resource cleanup.
                # Cleanup failures leave recoverable private staging, not a failed API write.
                for callback in committed:
                    try:
                        callback()
                    except Exception as exc:
                        _logger.error("已提交事务资源清理待恢复 type=%s", type(exc).__name__)
            finally:
                del self._local.connection
                del self._local.rollback_frames
                del self._local.commit_frames
                del self._local.sequence
                conn.close()

    def on_rollback(self, callback: Callable[[], None]) -> None:
        """登记本事务外部资源补偿；内层成功后继续受最外层提交约束。"""
        frames = getattr(self._local, "rollback_frames", None)
        if not frames:
            raise RuntimeError("回滚补偿必须在写事务中登记")
        frames[-1].append(callback)

    def on_commit(self, callback: Callable[[], None]) -> None:
        """仅在最外层真正提交后执行；嵌套回滚时丢弃该层清理。"""
        frames = getattr(self._local, "commit_frames", None)
        if not frames:
            raise RuntimeError("提交清理必须在写事务中登记")
        frames[-1].append(callback)

    @staticmethod
    def _run_rollback_callbacks(callbacks: list[Callable[[], None]]) -> None:
        for callback in reversed(callbacks):
            try:
                callback()
            except Exception as exc:
                _logger.error("事务资源清理失败 type=%s", type(exc).__name__)

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            active = getattr(self._local, "connection", None)
            if active is not None:
                yield active
                return
            conn = self._connect()
            try:
                # 多条 SELECT 必须使用同一 WAL 快照，避免拼接不同 revision。
                conn.execute("BEGIN")
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    @contextmanager
    def read_committed(self) -> Iterator[sqlite3.Connection]:
        """独立读取已提交占位，避免等待正在执行的幂等写事务。"""
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def ping(self) -> bool:
        try:
            with self.read() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False
