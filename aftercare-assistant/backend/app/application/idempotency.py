"""幂等执行守卫（契约 2）。

同用户、同方法、同路径、同 key 的相同请求 24h 内返回原结果；不同请求返回
409 IDEMPOTENCY_CONFLICT；进行中的同 key 返回 409 REQUEST_IN_PROGRESS；
失败后允许同 key 重试。占位与写入原子化。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import uuid4

from app.core import errors
from app.core.clock import utc_now
from app.repositories.database import Database
from app.repositories.idempotency_repository import IdempotencyRepository

Handler = Callable[[], tuple[int, dict]]


class IdempotencyGuard:
    def __init__(
        self,
        db: Database,
        repo: IdempotencyRepository,
        ttl_seconds: int,
    ) -> None:
        self._db = db
        self._repo = repo
        self._ttl = ttl_seconds

    def run(
        self,
        *,
        user_id: str,
        method: str,
        path: str,
        key: str,
        request_hash: str,
        handler: Handler,
    ) -> tuple[int, dict]:
        try:
            attempt_token = self._reserve(user_id, method, path, key, request_hash)
        except _Replay as replay:
            return replay.status, replay.body
        try:
            # 用例内部事务复用此连接；业务与成功结果只能一起提交或一起回滚。
            with self._db.transaction():
                status, body = handler()
                self._store(user_id, method, path, key, status, body, attempt_token)
        except BaseException:
            self._release(user_id, method, path, key, attempt_token)
            raise
        return status, body

    def _reserve(self, user_id: str, method: str, path: str, key: str, request_hash: str) -> str:
        now = utc_now()
        # WAL 允许读到已提交的占位，而不等待另一线程/连接中的业务事务。
        with self._db.read_committed() as conn:
            existing = self._repo.get(conn, user_id, method, path, key)
        if (
            existing is not None
            and existing["state"] == "in_progress"
            and not self._is_expired(existing["created_at"], now)
        ):
            raise errors.request_in_progress()
        with self._db.transaction() as conn:
            existing = self._repo.get(conn, user_id, method, path, key)
            if existing is None:
                return self._insert(conn, user_id, method, path, key, request_hash, now)
            if existing["state"] == "invalidated":
                if existing["request_hash"] != request_hash:
                    raise errors.idempotency_conflict()
                raise errors.resource_removed()
            if existing["state"] == "succeeded":
                if existing["request_hash"] != request_hash:
                    raise errors.idempotency_conflict()
                raise _Replay(
                    existing["response_status"], json.loads(existing["response_body"])
                )
            if self._is_expired(existing["created_at"], now):
                if existing["attempt_token"] is None:
                    raise errors.request_in_progress("旧版本请求的提交状态未明，请先核对已有资料再处理")
                self._repo.delete(conn, user_id, method, path, key)
                return self._insert(conn, user_id, method, path, key, request_hash, now)
            raise errors.request_in_progress()

    def _insert(self, conn, user_id, method, path, key, request_hash, now) -> str:
        timestamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        attempt_token = uuid4().hex
        try:
            self._repo.insert(
                conn,
                {
                    "user_id": user_id,
                    "method": method,
                    "path": path,
                    "key": key,
                    "request_hash": request_hash,
                    "state": "in_progress",
                    "response_status": None,
                    "response_body": None,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                    "attempt_token": attempt_token,
                },
            )
        except sqlite3.IntegrityError as exc:
            raise errors.request_in_progress() from exc
        return attempt_token

    def _store(self, user_id: str, method: str, path: str, key: str, status: int, body: dict, attempt_token: str) -> None:
        with self._db.transaction() as conn:
            stored = self._repo.mark_succeeded(
                conn,
                user_id,
                method,
                path,
                key,
                status,
                json.dumps(body, ensure_ascii=False),
                utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                attempt_token,
            )
            if not stored:
                raise errors.request_in_progress("当前请求已失去幂等占位，请重试核对结果")

    def _release(self, user_id: str, method: str, path: str, key: str, attempt_token: str) -> None:
        with self._db.transaction() as conn:
            self._repo.release_attempt(conn, user_id, method, path, key, attempt_token)

    def _is_expired(self, created_at: str, now: datetime) -> bool:
        created = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return now - created > timedelta(seconds=self._ttl)


class _Replay(Exception):
    def __init__(self, status: int, body: dict) -> None:
        super().__init__("replay")
        self.status = status
        self.body = body


def current_idempotency_result(exc: Exception) -> tuple[int, dict] | None:
    if isinstance(exc, _Replay):
        return exc.status, exc.body
    return None


ReplayResult = _Replay
