"""P0 接口测试：健康检查、创建、列表、详情、修改、revision、幂等。"""

from __future__ import annotations

from datetime import timedelta

from tests.conftest import idem
from tests.session_support import TEST_SESSION_SECRET, signed_session



def test_health(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["data"] == {"status": "ok", "database": "ok"}
    assert body["requestId"]


def test_create_get_detail(client, create_item):
    item = create_item(name="阅读台灯", category="家居", priceInCents=32900)
    assert item["revision"] == 1
    assert item["status"] == "pending"
    assert item["source"] == "manual"
    assert item["icon"] == "package" and item["art"] == "generic"
    assert item["files"] == [] and item["events"] == []

    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail == item


def test_list_counts_and_ordering(client, create_item):
    create_item(name="A", purchaseDate="2026-01-01")
    create_item(name="B", purchaseDate="2026-05-01")
    create_item(name="C")

    body = client.get("/api/v1/items").json()["data"]
    names = [i["name"] for i in body["items"]]
    assert names[:2] == ["B", "A"]
    assert names[-1] == "C"
    assert body["counts"] == {"all": 3, "pending": 3, "confirmed": 0}


def test_patch_success_sets_pending_and_bumps_revision(client, create_item):
    item = create_item(merchant="旧商家")
    resp = client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "木白家居", "priceInCents": None}},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["revision"] == 2
    assert data["status"] == "pending"
    assert data["merchant"] == "木白家居"
    assert data["priceInCents"] is None
    assert [e["title"] for e in data["events"]] == ["修改档案"]


def test_patch_no_change_keeps_revision(client, create_item):
    item = create_item(merchant="木白家居")
    resp = client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "木白家居"}},
    )
    data = resp.json()["data"]
    assert data["revision"] == 1
    assert data["events"] == []


def test_patch_revision_conflict(client, create_item):
    item = create_item()
    client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "x"}},
    )
    resp = client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "y"}},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_price_rejects_non_integer(client):
    for bad in [True, "32900", 32900.0]:
        resp = client.post(
            "/api/v1/items", headers=idem(str(bad)), json={"name": "x", "priceInCents": bad}
        )
        assert resp.status_code == 422, bad


def test_purchase_date_must_be_real_and_past(client):
    from app.core.clock import shanghai_today

    future = (shanghai_today() + timedelta(days=2)).isoformat()
    assert (
        client.post(
            "/api/v1/items", headers=idem("future"), json={"name": "x", "purchaseDate": future}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/items", headers=idem("baddate"), json={"name": "x", "purchaseDate": "2026-13-01"}
        ).status_code
        == 422
    )


def test_create_idempotent_returns_same_item(client):
    key = idem("same")
    first = client.post("/api/v1/items", headers=key, json={"name": "阅读台灯"}).json()["data"]
    second = client.post("/api/v1/items", headers=key, json={"name": "阅读台灯"}).json()["data"]
    assert first["id"] == second["id"]
    assert client.get("/api/v1/items").json()["data"]["counts"]["all"] == 1


def test_idempotency_conflict_on_different_body(client):
    key = idem("conflict")
    client.post("/api/v1/items", headers=key, json={"name": "甲"})
    resp = client.post("/api/v1/items", headers=key, json={"name": "乙"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_item_limit_reached(client_factory):
    client = client_factory(max_items_per_user=2)
    for i in range(2):
        assert (
            client.post("/api/v1/items", headers=idem(f"n{i}"), json={"name": f"物品{i}"}).status_code
            == 201
        )
    resp = client.post("/api/v1/items", headers=idem("overflow"), json={"name": "超限"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ITEM_LIMIT_REACHED"


def test_unauthorized_without_session(client_factory):
    client = client_factory(dev_user_id=None)
    resp = client.get("/api/v1/items")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


def test_cross_user_resource_is_hidden(client_factory):
    client = client_factory(dev_user_id=None, session_secret=TEST_SESSION_SECRET)
    created = client.post(
        "/api/v1/items",
        headers=idem("owner"),
        cookies=signed_session("user_a"),
        json={"name": "甲的物品"},
    ).json()["data"]
    resp = client.get(
        f"/api/v1/items/{created['id']}", cookies=signed_session("user_b")
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_unknown_field_rejected(client):
    resp = client.post("/api/v1/items", headers=idem("unknown"), json={"name": "x", "foo": 1})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
