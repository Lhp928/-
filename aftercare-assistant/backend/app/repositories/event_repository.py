"""时间线事件仓储。"""

from __future__ import annotations

import sqlite3
from typing import Any


class EventRepository:
    def delete_by_item(self, conn: sqlite3.Connection, item_id: str) -> None:
        conn.execute("DELETE FROM timeline_events WHERE item_id = ?", (item_id,))

    def insert(self, conn: sqlite3.Connection, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        conn.execute(
            f"INSERT INTO timeline_events ({columns}) VALUES ({placeholders})",
            list(values.values()),
        )

    def list_by_item(self, conn: sqlite3.Connection, item_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM timeline_events WHERE item_id = ? ORDER BY created_at ASC, id ASC",
            (item_id,),
        ).fetchall()
        return [dict(row) for row in rows]
