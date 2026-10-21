"""幂等记录仓储。"""

from __future__ import annotations

import sqlite3
import json
from typing import Any


class IdempotencyRepository:
    def invalidate_item(
        self, conn: sqlite3.Connection, user_id: str, item_id: str,
        item_path: str, current_key: str | None, updated_at: str,
    ) -> None:
        """移除旧业务正文，保留 key/hash 防止旧创建请求重建已删除物品。"""
        records = conn.execute("SELECT * FROM idempotency_records WHERE user_id = ?", (user_id,)).fetchall()
        for row in records:
            if row["method"] == "DELETE" and row["path"] == item_path and row["key"] == current_key:
                continue
            affected = row["path"] == item_path or row["path"].startswith(item_path + "/")
            if not affected and row["response_body"]:
                try:
                    data = json.loads(row["response_body"]).get("data")
                    affected = isinstance(data, dict) and (
                        data.get("id") == item_id or data.get("itemId") == item_id
                        or (isinstance(data.get("item"), dict) and data["item"].get("id") == item_id)
                    )
                except (TypeError, ValueError, AttributeError):
                    affected = False
            if affected:
                conn.execute(
                    "UPDATE idempotency_records SET state = 'invalidated', response_status = NULL, "
                    "response_body = NULL, attempt_token = NULL, updated_at = ? "
                    "WHERE user_id = ? AND method = ? AND path = ? AND key = ?",
                    (updated_at, user_id, row["method"], row["path"], row["key"]),
                )

    def get(
        self, conn: sqlite3.Connection, user_id: str, method: str, path: str, key: str
    ) -> dict | None:
        row = conn.execute(
            "SELECT * FROM idempotency_records "
            "WHERE user_id = ? AND method = ? AND path = ? AND key = ?",
            (user_id, method, path, key),
        ).fetchone()
        return dict(row) if row is not None else None

    def insert(self, conn: sqlite3.Connection, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        conn.execute(
            f"INSERT INTO idempotency_records ({columns}) VALUES ({placeholders})",
            list(values.values()),
        )

    def mark_succeeded(
        self,
        conn: sqlite3.Connection,
        user_id: str,
        method: str,
        path: str,
        key: str,
        response_status: int,
        response_body: str,
        updated_at: str,
        attempt_token: str,
    ) -> bool:
        cursor = conn.execute(
            "UPDATE idempotency_records SET state = 'succeeded', response_status = ?, "
            "response_body = ?, updated_at = ? "
            "WHERE user_id = ? AND method = ? AND path = ? AND key = ? "
            "AND state = 'in_progress' AND attempt_token = ?",
            (response_status, response_body, updated_at, user_id, method, path, key, attempt_token),
        )
        return cursor.rowcount == 1

    def release_attempt(
        self, conn: sqlite3.Connection, user_id: str, method: str, path: str,
        key: str, attempt_token: str,
    ) -> None:
        conn.execute(
            "DELETE FROM idempotency_records "
            "WHERE user_id = ? AND method = ? AND path = ? AND key = ? "
            "AND state = 'in_progress' AND attempt_token = ?",
            (user_id, method, path, key, attempt_token),
        )

    def delete(
        self, conn: sqlite3.Connection, user_id: str, method: str, path: str, key: str
    ) -> None:
        conn.execute(
            "DELETE FROM idempotency_records "
            "WHERE user_id = ? AND method = ? AND path = ? AND key = ?",
            (user_id, method, path, key),
        )
