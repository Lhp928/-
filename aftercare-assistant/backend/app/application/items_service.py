"""物品用例：创建 / 列表 / 详情 / 修改（revision 乐观锁）。"""

from __future__ import annotations

from typing import Callable

from app.core import errors
from app.core.clock import to_rfc3339_z
from app.modules.items import domain
from app.repositories.database import Database
from app.repositories.event_repository import EventRepository
from app.repositories.file_repository import FileRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.item import Counts, ItemOut
from app.application.mappers import counts_out, item_out
from app.application.validation import ensure_not_future_purchase


class ItemService:
    def __init__(
        self,
        db: Database,
        items: ItemRepository,
        files: FileRepository,
        events: EventRepository,
        id_factory: Callable[[], str],
        clock: Callable[[], object],
        max_items: int,
    ) -> None:
        self._db = db
        self._items = items
        self._files = files
        self._events = events
        self._id = id_factory
        self._clock = clock
        self._max_items = max_items

    def _present(self, conn, row: dict) -> ItemOut:
        file_rows = self._files.list_by_item(conn, row["id"])
        event_rows = self._events.list_by_item(conn, row["id"])
        return item_out(row, file_rows, event_rows)

    def create(self, owner_id: str, data: dict) -> ItemOut:
        ensure_not_future_purchase(data.get("purchase_date"))
        now = self._clock()
        ts = to_rfc3339_z(now)
        with self._db.transaction() as conn:
            if self._items.count_for_owner(conn, owner_id) >= self._max_items:
                raise errors.item_limit_reached(self._max_items)
            row = {
                "id": self._id(),
                "owner_id": owner_id,
                "name": data["name"],
                "model": data.get("model", ""),
                "category": data.get("category", domain.DEFAULT_CATEGORY),
                "merchant": data.get("merchant", ""),
                "price_in_cents": data.get("price_in_cents"),
                "purchase_date": data.get("purchase_date"),
                "status": domain.STATUS_PENDING,
                "source": domain.SOURCE_MANUAL,
                "missing": domain.DEFAULT_MISSING,
                "quote": data.get("quote", ""),
                "duration": "",
                "deadline": None,
                "icon": domain.DEFAULT_ICON,
                "art": domain.DEFAULT_ART,
                "revision": 1,
                "created_at": ts,
                "updated_at": ts,
            }
            self._items.insert(conn, row)
            return item_out(row, [], [])

    def list(self, owner_id: str) -> tuple[list[ItemOut], Counts]:
        with self._db.read() as conn:
            rows = self._items.list_by_owner(conn, owner_id)
            result = [self._present(conn, row) for row in rows]
            counts = counts_out(self._items.counts(conn, owner_id))
            return result, counts

    def get(self, owner_id: str, item_id: str) -> ItemOut:
        with self._db.read() as conn:
            row = self._items.get(conn, item_id, owner_id)
            if row is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            return self._present(conn, row)

    def patch(
        self, owner_id: str, item_id: str, expected_revision: int, changes: dict
    ) -> ItemOut:
        ensure_not_future_purchase(changes.get("purchase_date"))
        now = self._clock()
        ts = to_rfc3339_z(now)
        with self._db.transaction() as conn:
            current = self._items.get(conn, item_id, owner_id)
            if current is None:
                raise errors.not_found("物品不存在或不属于当前用户")
            if current["revision"] != expected_revision:
                raise errors.revision_conflict()

            normalized = domain.normalize_changes(changes)
            if not normalized or not domain.has_change(current, normalized):
                return self._present(conn, current)

            values = dict(normalized)
            values["status"] = domain.STATUS_PENDING
            values["revision"] = current["revision"] + 1
            values["updated_at"] = ts
            if self._items.apply_update(conn, item_id, owner_id, expected_revision, values) == 0:
                raise errors.revision_conflict()

            self._events.insert(
                conn,
                {
                    "id": self._id(),
                    "item_id": item_id,
                    "owner_id": owner_id,
                    "date": _shanghai_date(),
                    "title": domain.EVENT_EDIT,
                    "note": "",
                    "created_at": ts,
                },
            )
            updated = self._items.get(conn, item_id, owner_id)
            return self._present(conn, updated)


def _shanghai_date() -> str:
    from app.core.clock import shanghai_today

    return shanghai_today().isoformat()
