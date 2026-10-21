"""错误格式、幂等重试、资源归属与 AI 异常隔离测试。"""

from __future__ import annotations

import json

from tests.conftest import idem
from tests.support import png_bytes
from tests.session_support import TEST_SESSION_SECRET, signed_session


def _upload(client, item_id, revision, *, key=None):
    return client.post(
        f"/api/v1/items/{item_id}/files",
        headers=key or idem(),
        files={"file": ("receipt.png", png_bytes(), "image/png")},
        data={"kind": "receipt", "expectedRevision": str(revision)},
    )


def _create(client, name="智能手表X1"):
    return client.post("/api/v1/items", headers=idem(), json={"name": name}).json()["data"]


class _BoomExtractor:
    def extract(self, *args, **kwargs):
        raise RuntimeError("模型不可用")


def test_validation_error_envelope_shape(client):
    resp = client.post("/api/v1/items", headers=idem(), json={"priceInCents": 100})
    assert resp.status_code == 422
    body = resp.json()
    assert set(body.keys()) == {"error", "requestId"}
    err = body["error"]
    assert set(err.keys()) == {"code", "message", "fieldErrors", "details"}
    assert err["code"] == "VALIDATION_ERROR"
    assert "name" in err["fieldErrors"]
    assert err["details"] == {}


def test_missing_idempotency_key_rejected(client):
    resp = client.post("/api/v1/items", json={"name": "x"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_malformed_json_returns_bad_request(client):
    resp = client.post(
        "/api/v1/items",
        headers=idem(),
        content=b"{not-a-json",
        content_type="application/json",
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "BAD_REQUEST"


def test_not_found_envelope(client):
    resp = client.get("/api/v1/items/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"
    assert resp.json()["requestId"]


def test_idempotency_allows_retry_after_failure(client, create_item):
    item = create_item()
    key = idem("retry")
    failed = _upload(client, item["id"], 5, key=key)
    assert failed.status_code == 409

    retried = _upload(client, item["id"], 1, key=key)
    assert retried.status_code == 201, retried.text
    assert retried.json()["data"]["item"]["revision"] == 2


def test_ai_failure_marks_job_failed_without_polluting_item(client, create_item):
    item = create_item(name="智能手表X1")
    uploaded = _upload(client, item["id"], 1).json()["data"]
    container = client.app.state.container
    container.extraction_service._extractor = _BoomExtractor()

    job = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": [uploaded["file"]["id"]]},
    ).json()["data"]
    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    assert polled["status"] == "failed"
    assert polled["result"] is None
    assert polled["error"]["code"] == "EXTRACTION_FAILED"

    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail["revision"] == 2
    assert detail["status"] == "pending"
    assert detail["name"] == "智能手表X1"


def test_second_extraction_reports_job_in_progress(client, create_item):
    item = create_item()
    uploaded = _upload(client, item["id"], 1).json()["data"]
    container = client.app.state.container
    with container.db.transaction() as conn:
        container.extractions.insert(
            conn,
            {
                "id": "ext_active",
                "item_id": item["id"],
                "owner_id": "user_a",
                "item_revision": 2,
                "status": "queued",
                "file_ids": json.dumps([uploaded["file"]["id"]]),
                "result": None,
                "error": None,
                "created_at": "2026-10-11T00:00:00Z",
                "updated_at": "2026-10-11T00:00:00Z",
            },
        )
    resp = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": [uploaded["file"]["id"]]},
    )
    assert resp.status_code == 409
    body = resp.json()["error"]
    assert body["code"] == "JOB_IN_PROGRESS"
    assert body["details"]["jobId"] == "ext_active"


def test_file_content_headers_and_ownership(client_factory):
    client = client_factory(dev_user_id=None, session_secret=TEST_SESSION_SECRET)
    cookie = signed_session("user_a")
    item = client.post(
        "/api/v1/items", headers=idem(), cookies=cookie, json={"name": "甲的物品"}
    ).json()["data"]
    uploaded = client.post(
        f"/api/v1/items/{item['id']}/files",
        headers=idem(),
        cookies=cookie,
        files={"file": ("receipt.png", png_bytes(), "image/png")},
        data={"kind": "receipt", "expectedRevision": "1"},
    ).json()["data"]
    file_id = uploaded["file"]["id"]

    inline = client.get(f"/api/v1/items/{item['id']}/files/{file_id}/content", cookies=cookie)
    assert inline.status_code == 200
    assert inline.headers["content-disposition"].startswith("inline")
    assert inline.headers["x-content-type-options"] == "nosniff"
    assert inline.headers["cache-control"] == "private, no-store"

    download = client.get(
        f"/api/v1/items/{item['id']}/files/{file_id}/content", cookies=cookie, params={"download": "true"}
    )
    assert download.headers["content-disposition"].startswith("attachment")

    # 其他用户不可见（统一 404）
    other = client.get(
        f"/api/v1/items/{item['id']}/files/{file_id}/content",
        cookies=signed_session("user_b"),
    )
    assert other.status_code == 404
