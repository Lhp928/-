"""凭证文件仓储。"""

from __future__ import annotations

import sqlite3
from typing import Any


class FileRepository:
    def delete_by_item(self, conn: sqlite3.Connection, item_id: str) -> None:
        conn.execute("DELETE FROM evidence_files WHERE item_id = ?", (item_id,))

    def delete(self, conn: sqlite3.Connection, file_id: str, owner_id: str) -> None:
        conn.execute("DELETE FROM evidence_files WHERE id = ? AND owner_id = ?", (file_id, owner_id))

    def references_storage(self, conn: sqlite3.Connection, storage_key: str) -> bool:
        return conn.execute("SELECT 1 FROM evidence_files WHERE storage_key = ?", (storage_key,)).fetchone() is not None

    def insert(self, conn: sqlite3.Connection, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        conn.execute(
            f"INSERT INTO evidence_files ({columns}) VALUES ({placeholders})",
            list(values.values()),
        )

    def get(self, conn: sqlite3.Connection, file_id: str, owner_id: str) -> dict | None:
        row = conn.execute(
            "SELECT * FROM evidence_files WHERE id = ? AND owner_id = ?",
            (file_id, owner_id),
        ).fetchone()
        return dict(row) if row is not None else None

    def exists(self, conn: sqlite3.Connection, file_id: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM evidence_files WHERE id = ?", (file_id,)
        ).fetchone()
        return row is not None

    def list_by_item(self, conn: sqlite3.Connection, item_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM evidence_files WHERE item_id = ? ORDER BY uploaded_at ASC, id ASC",
            (item_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_by_item_and_ids(
        self, conn: sqlite3.Connection, item_id: str, file_ids: list[str]
    ) -> list[dict]:
        result: list[dict] = []
        for file_id in file_ids:
            row = conn.execute(
                "SELECT * FROM evidence_files WHERE id = ? AND item_id = ?",
                (file_id, item_id),
            ).fetchone()
            if row is not None:
                result.append(dict(row))
        return result
