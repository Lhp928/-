"""物品仓储。"""

from __future__ import annotations

import sqlite3
from typing import Any


class ItemRepository:
    def delete(self, conn: sqlite3.Connection, item_id: str, owner_id: str, expected_revision: int) -> int:
        return conn.execute(
            "DELETE FROM items WHERE id = ? AND owner_id = ? AND revision = ?",
            (item_id, owner_id, expected_revision),
        ).rowcount

    def insert(self, conn: sqlite3.Connection, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        conn.execute(
            f"INSERT INTO items ({columns}) VALUES ({placeholders})",
            list(values.values()),
        )

    def get(self, conn: sqlite3.Connection, item_id: str, owner_id: str) -> dict | None:
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND owner_id = ?",
            (item_id, owner_id),
        ).fetchone()
        return dict(row) if row is not None else None

    def exists(self, conn: sqlite3.Connection, item_id: str) -> bool:
        row = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
        return row is not None

    def list_by_owner(self, conn: sqlite3.Connection, owner_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM items WHERE owner_id = ? "
            "ORDER BY (purchase_date IS NULL), purchase_date DESC, created_at ASC, id ASC",
            (owner_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def count_for_owner(self, conn: sqlite3.Connection, owner_id: str) -> int:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM items WHERE owner_id = ?", (owner_id,)
        ).fetchone()
        return int(row["n"])

    def counts(self, conn: sqlite3.Connection, owner_id: str) -> tuple[int, int, int]:
        row = conn.execute(
            "SELECT COUNT(*) AS all_n, "
            "SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_n, "
            "SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_n "
            "FROM items WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()
        return int(row["all_n"]), int(row["pending_n"] or 0), int(row["confirmed_n"] or 0)

    def apply_update(
        self,
        conn: sqlite3.Connection,
        item_id: str,
        owner_id: str,
        expected_revision: int,
        values: dict[str, Any],
    ) -> int:
        assignments = ", ".join(f"{column} = ?" for column in values)
        params = list(values.values()) + [item_id, owner_id, expected_revision]
        cursor = conn.execute(
            f"UPDATE items SET {assignments} "
            "WHERE id = ? AND owner_id = ? AND revision = ?",
            params,
        )
        return cursor.rowcount

    def current_revision(
        self, conn: sqlite3.Connection, item_id: str, owner_id: str
    ) -> int | None:
        row = conn.execute(
            "SELECT revision FROM items WHERE id = ? AND owner_id = ?",
            (item_id, owner_id),
        ).fetchone()
        return int(row["revision"]) if row is not None else None
