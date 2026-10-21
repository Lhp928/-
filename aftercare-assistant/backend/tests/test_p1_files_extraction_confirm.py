"""P1 接口测试：上传、非法文件、AI 提取任务、人工确认。"""

from __future__ import annotations

import re

from tests.conftest import idem
from tests.support import png_bytes

_SHA256 = re.compile(r"^[a-f0-9]{64}$")


def _upload(client, item_id, revision, *, content=None, name="receipt.png", kind="receipt"):
    return client.post(
        f"/api/v1/items/{item_id}/files",
        headers=idem(),
        files={"file": (name, content if content is not None else png_bytes(), "image/png")},
        data={"kind": kind, "expectedRevision": str(revision)},
    )


def _run_extraction(client, item_id, revision, file_ids):
    resp = client.post(
        f"/api/v1/items/{item_id}/extractions",
        headers=idem(),
        json={"expectedRevision": revision, "fileIds": file_ids},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()["data"]


def test_upload_success_bumps_revision_and_status(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1)
    assert resp.status_code == 201
    data = resp.json()["data"]
    file = data["file"]
    assert file["kind"] == "receipt"
    assert file["mimeType"] == "image/png"
    assert file["sizeBytes"] > 0
    assert _SHA256.match(file["sha256"])
    assert data["item"]["revision"] == 2
    assert data["item"]["status"] == "pending"
    assert [e["title"] for e in data["item"]["events"]] == ["上传凭证"]


def test_upload_rejects_fake_image(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1, content=b"this is not an image")
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
    # 失败不产生半条数据
    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail["revision"] == 1 and detail["files"] == []


def test_upload_invalid_kind(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1, kind="unknown")
    assert resp.status_code == 422


def test_upload_revision_conflict(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 5)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_extraction_produces_candidates_without_writing_item(client, create_item):
    item = create_item(name="智能手表X1")
    uploaded = _upload(client, item["id"], 1).json()["data"]
    file_id = uploaded["file"]["id"]

    job = _run_extraction(client, item["id"], 2, [file_id])
    assert job["status"] == "queued"

    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    assert polled["status"] == "succeeded"
    assert polled["error"] is None
    fields = polled["result"]["fields"]
    assert fields["name"]["value"]
    assert fields["name"]["evidence"][0]["fileId"] == file_id
    assert fields["name"]["evidence"][0]["quote"]
    assert fields["priceInCents"]["value"] == 129900

    # AI 结果绝不写入 Item
    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail["revision"] == 2
    assert detail["status"] == "pending"
    assert detail["name"] == "智能手表X1"


def test_extraction_unknown_file_not_found(client, create_item):
    item = create_item()
    _upload(client, item["id"], 1)
    resp = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": ["missing"]},
    )
    assert resp.status_code == 404


def test_extraction_ai_unavailable(client_factory):
    client = client_factory(extraction_provider="deepseek")  # 未配置密钥
    item = client.post("/api/v1/items", headers=idem(), json={"name": "x"}).json()["data"]
    uploaded = _upload(client, item["id"], 1).json()["data"]
    resp = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": [uploaded["file"]["id"]]},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "AI_UNAVAILABLE"


def test_confirm_success(client, create_item):
    item = create_item()
    resp = client.post(
        f"/api/v1/items/{item['id']}/confirm",
        headers=idem(),
        json={
            "expectedRevision": 1,
            "fields": {
                "name": "智能手表X1",
                "model": "",
                "category": "数码",
                "merchant": "星辰数码旗舰店",
                "priceInCents": 129900,
                "purchaseDate": "2026-10-01",
                "quote": "",
                "duration": "12个月",
                "deadline": None,
            },
            "extractionJobId": None,
            "usedSuggestionFields": [],
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "confirmed"
    assert data["revision"] == 2
    assert data["category"] == "数码"
    assert [e["title"] for e in data["events"]] == ["用户核对信息"]


def test_confirm_revision_conflict(client, create_item):
    item = create_item()
    # 先制造一次变更使 revision 前进
    client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "x"}},
    )
    resp = client.post(
        f"/api/v1/items/{item['id']}/confirm",
        headers=idem(),
        json={
            "expectedRevision": 1,
            "fields": {
                "name": "n",
                "model": "",
                "category": "未分类",
                "merchant": "",
                "priceInCents": None,
                "purchaseDate": None,
                "quote": "",
                "duration": "",
                "deadline": None,
            },
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_confirm_used_suggestion_must_match_candidate(client, create_item):
    item = create_item(name="智能手表X1")
    uploaded = _upload(client, item["id"], 1).json()["data"]
    job = _run_extraction(client, item["id"], 2, [uploaded["file"]["id"]])
    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    candidate_name = polled["result"]["fields"]["name"]["value"]

    base = {
        "model": "",
        "category": "未分类",
        "merchant": "",
        "priceInCents": None,
        "purchaseDate": None,
        "quote": "",
        "duration": "",
        "deadline": None,
    }

    # 值与候选不一致 -> 422
    bad = client.post(
        f"/api/v1/items/{item['id']}/confirm",
        headers=idem("bad"),
        json={
            "expectedRevision": 2,
            "fields": {**base, "name": "被改写的名称"},
            "extractionJobId": job["id"],
            "usedSuggestionFields": ["name"],
        },
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"

    # 与候选一致 -> 200
    ok = client.post(
        f"/api/v1/items/{item['id']}/confirm",
        headers=idem("ok"),
        json={
            "expectedRevision": 2,
            "fields": {**base, "name": candidate_name},
            "extractionJobId": job["id"],
            "usedSuggestionFields": ["name"],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["data"]["status"] == "confirmed"