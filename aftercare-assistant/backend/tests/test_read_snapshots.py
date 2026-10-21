"""多容器共用数据库时，详情和列表计数只能取同一快照。"""

from app.application.container import build_container
from tests.support import png_bytes


def test_detail_does_not_mix_old_revision_with_new_files(client, create_item, monkeypatch):
    item = create_item()
    first = client.app.state.container
    second = build_container(first.settings)
    original = first.items.get
    interleave = [True]

    def read_then_upload(conn, item_id, owner_id):
        row = original(conn, item_id, owner_id)
        if interleave:
            interleave.pop()
            second.upload_service.upload(owner_id, item_id, 1, "receipt", "new.png", png_bytes())
        return row

    monkeypatch.setattr(first.items, "get", read_then_upload)
    snapshot = first.item_service.get("user_a", item["id"])
    assert snapshot.revision == 1
    assert snapshot.files == []
    assert snapshot.events == []
    current = second.item_service.get("user_a", item["id"])
    assert current.revision == 2
    assert len(current.files) == len(current.events) == 1


def test_list_and_counts_are_from_same_snapshot(client, create_item, monkeypatch):
    create_item(name="first")
    first = client.app.state.container
    second = build_container(first.settings)
    original = first.items.list_by_owner
    interleave = [True]

    def read_then_create(conn, owner_id):
        rows = original(conn, owner_id)
        if interleave:
            interleave.pop()
            second.item_service.create(owner_id, {"name": "second"})
        return rows

    monkeypatch.setattr(first.items, "list_by_owner", read_then_create)
    items, counts = first.item_service.list("user_a")
    assert len(items) == counts.all == counts.pending == 1
    assert counts.confirmed == 0
    current, current_counts = second.item_service.list("user_a")
    assert len(current) == current_counts.all == 2
