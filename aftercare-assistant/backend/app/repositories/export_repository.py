"""导出任务仓储。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

_ACTIVE_STATUSES = ("queued", "processing")


class ExportRepository:
    def delete_by_item(self, conn: sqlite3.Connection, item_id: str) -> None:
        conn.execute("DELETE FROM export_jobs WHERE item_id = ?", (item_id,))

    def list_by_item(self, conn: sqlite3.Connection, item_id: str) -> list[dict]:
        return [dict(row) for row in conn.execute("SELECT * FROM export_jobs WHERE item_id = ?", (item_id,))]

    def references_artifact(self, conn: sqlite3.Connection, artifact_path: str) -> bool:
        # Existing installations may have stored a relative path under ./var.
        target = Path(artifact_path).resolve()
        return any(
            Path(row["artifact_path"]).resolve() == target
            for row in conn.execute("SELECT artifact_path FROM export_jobs WHERE status = 'succeeded' AND artifact_path IS NOT NULL")
        )

    def insert(self, conn: sqlite3.Connection, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        conn.execute(
            f"INSERT INTO export_jobs ({columns}) VALUES ({placeholders})",
            list(values.values()),
        )

    def get(self, conn: sqlite3.Connection, job_id: str, owner_id: str) -> dict | None:
        row = conn.execute(
            "SELECT * FROM export_jobs WHERE id = ? AND owner_id = ?",
            (job_id, owner_id),
        ).fetchone()
        return dict(row) if row is not None else None

    def get_any(self, conn: sqlite3.Connection, job_id: str) -> dict | None:
        row = conn.execute("SELECT * FROM export_jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row is not None else None

    def exists(self, conn: sqlite3.Connection, job_id: str) -> bool:
        row = conn.execute("SELECT 1 FROM export_jobs WHERE id = ?", (job_id,)).fetchone()
        return row is not None

    def find_active(self, conn: sqlite3.Connection, item_id: str) -> dict | None:
        row = conn.execute(
            "SELECT * FROM export_jobs WHERE item_id = ? AND status IN (?, ?) "
            "ORDER BY created_at DESC LIMIT 1",
            (item_id, *_ACTIVE_STATUSES),
        ).fetchone()
        return dict(row) if row is not None else None

    def claim(self, conn: sqlite3.Connection, job_id: str, updated_at: str) -> bool:
        cursor = conn.execute(
            "UPDATE export_jobs SET status = 'processing', updated_at = ? "
            "WHERE id = ? AND status = 'queued'",
            (updated_at, job_id),
        )
        return cursor.rowcount == 1

    def fail_interrupted(self, conn: sqlite3.Connection, error: str, updated_at: str) -> None:
        conn.execute(
            "UPDATE export_jobs SET status = 'failed', artifact_path = NULL, "
            "expires_at = NULL, error = ?, updated_at = ? WHERE status IN (?, ?)",
            (error, updated_at, *_ACTIVE_STATUSES),
        )

    def update(self, conn: sqlite3.Connection, job_id: str, values: dict[str, Any]) -> None:
        assignments = ", ".join(f"{column} = ?" for column in values)
        conn.execute(
            f"UPDATE export_jobs SET {assignments} WHERE id = ?",
            list(values.values()) + [job_id],
        )
