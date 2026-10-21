"""Round1 工程测试：8 类场景的端到端回归与边界补充。

覆盖：健康检查、Item 生命周期、幂等/并发、revision 冲突、文件上传边界、
AI 提取、人工确认、导出 ZIP。所有用例通过真实 FastAPI 应用 + 同线程 ASGI
客户端驱动（见 ``tests/support.py``），不修改任何 API 契约。
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import timedelta
from io import BytesIO

from PIL import Image

from app.core.clock import shanghai_today, utc_now
from tests.conftest import idem
from tests.support import idem_key, jpeg_bytes, png_bytes

# --------------------------------------------------------------------------- #
# 公共辅助
# --------------------------------------------------------------------------- #

_ITEM_PATH = "/api/v1/items"


def _create(client, **fields):
    payload = {"name": "阅读台灯"}
    payload.update(fields)
    resp = client.post(_ITEM_PATH, headers=idem(), json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _upload(client, item_id, revision, *, content=None, name="receipt.png", kind="receipt", key=None):
    return client.post(
        f"{_ITEM_PATH}/{item_id}/files",
        headers=idem() if key is None else {"Idempotency-Key": key},
        files={"file": (name, png_bytes() if content is None else content, "image/png")},
        data={"kind": kind, "expectedRevision": str(revision)},
    )


def _upload_ok(client, item_id, revision=1):
    resp = _upload(client, item_id, revision)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _confirm_payload(revision, fields, **extra):
    base = {
        "name": "阅读台灯",
        "model": "",
        "category": "未分类",
        "merchant": "",
        "priceInCents": None,
        "purchaseDate": None,
        "quote": "",
        "duration": "",
        "deadline": None,
    }
    base.update(fields)
    payload = {"expectedRevision": revision, "fields": base}
    payload.update(extra)
    return payload


def _active_extraction(client, item_id, *, status="queued", revision=1, result=None, job_id="job_active"):
    container = client.app.state.container
    ts = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
    with container.db.transaction() as conn:
        container.extractions.insert(
            conn,
            {
                "id": job_id,
                "item_id": item_id,
                "owner_id": "user_a",
                "item_revision": revision,
                "status": status,
                "file_ids": json.dumps(["f1"]),
                "result": result,
                "error": None,
                "created_at": ts,
                "updated_at": ts,
            },
        )
    return job_id


def _active_export(client, item_id, *, status="queued", revision=1, job_id="exp_active"):
    container = client.app.state.container
    ts = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
    with container.db.transaction() as conn:
        container.exports.insert(
            conn,
            {
                "id": job_id,
                "item_id": item_id,
                "owner_id": "user_a",
                "item_revision": revision,
                "status": status,
                "snapshot": json.dumps({"item": {}, "files": [], "events": []}),
                "artifact_path": None,
                "error": None,
                "created_at": ts,
                "updated_at": ts,
                "expires_at": None,
            },
        )
    return job_id


def _evidence_files(client):
    base = client.app.state.container.storage.base_dir
    return [p for p in base.rglob("*") if p.is_file()]


def _gif_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buffer, format="GIF")
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
# 场景 1：健康检查
# --------------------------------------------------------------------------- #


def test_health_envelope_and_request_id(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["data"] == {"status": "ok", "database": "ok"}
    assert body["requestId"]
    assert resp.headers["x-request-id"] == body["requestId"]


def test_health_echoes_client_request_id(client):
    resp = client.get("/api/v1/health", headers={"X-Request-Id": "req_fixed_123"})
    assert resp.json()["requestId"] == "req_fixed_123"
    assert resp.headers["x-request-id"] == "req_fixed_123"


# --------------------------------------------------------------------------- #
# 场景 2：Item 生命周期
# --------------------------------------------------------------------------- #


def test_item_defaults_persist_across_app_instances(client, client_factory):
    item = _create(client, name="电饭煲", category="家电", priceInCents=19900)
    assert item["category"] == "家电"
    assert item["source"] == "manual"
    assert item["missing"] == ""

    # 同一个数据库目录新起一个应用实例，数据必须持久化
    fresh = client_factory()
    detail = fresh.get(f"{_ITEM_PATH}/{item['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["name"] == "电饭煲"


def test_price_boundary_values(client):
    ok = _create(client, name="上限", priceInCents=99_999_999)
    assert ok["priceInCents"] == 99_999_999

    over = client.post(_ITEM_PATH, headers=idem("over"), json={"name": "超限", "priceInCents": 100_000_000})
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "VALIDATION_ERROR"

    negative = client.post(_ITEM_PATH, headers=idem("neg"), json={"name": "负", "priceInCents": -1})
    assert negative.status_code == 422


def test_name_too_long_or_blank_rejected(client):
    too_long = "长" * 61
    assert (
        client.post(_ITEM_PATH, headers=idem("long"), json={"name": too_long}).status_code == 422
    )
    # 纯空白 trim 后为空 -> 长度不足
    assert (
        client.post(_ITEM_PATH, headers=idem("blank"), json={"name": "   "}).status_code == 422
    )
    # 60 个字符恰好合法
    assert (
        client.post(_ITEM_PATH, headers=idem("ok60"), json={"name": "长" * 60}).status_code == 201
    )


def test_invalid_category_rejected(client):
    resp = client.post(_ITEM_PATH, headers=idem("cat"), json={"name": "x", "category": "不存在"})
    assert resp.status_code == 422


def test_purchase_date_today_allowed_future_rejected(client):
    today = shanghai_today().isoformat()
    assert _create(client, purchaseDate=today)["purchaseDate"] == today

    future = (shanghai_today() + timedelta(days=1)).isoformat()
    resp = client.post(_ITEM_PATH, headers=idem("future2"), json={"name": "x", "purchaseDate": future})
    assert resp.status_code == 422
    assert resp.json()["error"]["fieldErrors"].get("purchaseDate")


def test_duplicate_create_with_distinct_keys(client):
    _create(client, name="同名物品")
    _create(client, name="同名物品")
    body = client.get(_ITEM_PATH).json()["data"]
    assert body["counts"]["all"] == 2


def test_get_and_patch_missing_item_not_found(client):
    assert client.get(f"{_ITEM_PATH}/does-not-exist").status_code == 404
    resp = client.patch(
        f"{_ITEM_PATH}/does-not-exist",
        json={"expectedRevision": 1, "changes": {"merchant": "x"}},
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_patch_no_change_then_change_updates_counts(client, create_item):
    item = create_item()
    noop = client.patch(
        f"{_ITEM_PATH}/{item['id']}",
        json={"expectedRevision": 1, "changes": {"name": "阅读台灯"}},
    )
    assert noop.json()["data"]["revision"] == 1

    changed = client.patch(
        f"{_ITEM_PATH}/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "木白家居", "priceInCents": 32900}},
    )
    data = changed.json()["data"]
    assert data["revision"] == 2
    assert data["status"] == "pending"
    assert [e["title"] for e in data["events"]] == ["修改档案"]


# --------------------------------------------------------------------------- #
# 场景 3：幂等与并发
# --------------------------------------------------------------------------- #


def test_idempotent_create_replays_identical_response(client):
    key = {"Idempotency-Key": idem_key("key-replay")}
    first = client.post(_ITEM_PATH, headers=key, json={"name": "甲"})
    second = client.post(_ITEM_PATH, headers=key, json={"name": "甲"})
    assert first.status_code == second.status_code == 201
    assert first.json()["data"] == second.json()["data"]
    assert client.get(_ITEM_PATH).json()["data"]["counts"]["all"] == 1


def test_idempotency_conflict_on_different_body(client):
    key = {"Idempotency-Key": idem_key("key-conflict")}
    assert client.post(_ITEM_PATH, headers=key, json={"name": "甲"}).status_code == 201
    resp = client.post(_ITEM_PATH, headers=key, json={"name": "乙"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_request_in_progress_when_reservation_active(client):
    container = client.app.state.container
    ts = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
    reserve_key = idem_key("key-inflight")
    with container.db.transaction() as conn:
        container.idempotency_records.insert(
            conn,
            {
                "user_id": "user_a",
                "method": "POST",
                "path": _ITEM_PATH,
                "key": reserve_key,
                "request_hash": "deadbeef",
                "state": "in_progress",
                "response_status": None,
                "response_body": None,
                "created_at": ts,
                "updated_at": ts,
            },
        )
    resp = client.post(_ITEM_PATH, headers={"Idempotency-Key": reserve_key}, json={"name": "甲"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REQUEST_IN_PROGRESS"


def test_failed_request_releases_key_for_retry(client, create_item):
    item = create_item()
    key = idem_key("key-retry")
    bad = _upload(client, item["id"], 1, content=b"not an image", key=key)
    assert bad.status_code == 415

    # 失败后幂等键被释放：同键改用合法文件应成功
    ok = _upload(client, item["id"], 1, key=key)
    assert ok.status_code == 201, ok.text


def test_idempotent_upload_replays_same_file(client):
    item = _create(client, name="幂等上传")
    key = idem_key("key-upload-replay")
    content = jpeg_bytes()
    first = _upload(client, item["id"], 1, content=content, name="a.jpg", key=key).json()["data"]
    second = _upload(client, item["id"], 1, content=content, name="a.jpg", key=key).json()["data"]
    assert first["file"]["id"] == second["file"]["id"]
    assert client.get(f"{_ITEM_PATH}/{item['id']}").json()["data"]["revision"] == 2


# --------------------------------------------------------------------------- #
# 场景 4：revision 冲突
# --------------------------------------------------------------------------- #


def test_patch_stale_revision_conflict_keeps_state(client, create_item):
    item = create_item()
    client.patch(f"{_ITEM_PATH}/{item['id']}", json={"expectedRevision": 1, "changes": {"merchant": "A"}})
    resp = client.patch(
        f"{_ITEM_PATH}/{item['id']}", json={"expectedRevision": 1, "changes": {"merchant": "B"}}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"
    detail = client.get(f"{_ITEM_PATH}/{item['id']}").json()["data"]
    assert detail["revision"] == 2
    assert detail["merchant"] == "A"


def test_upload_revision_conflict_cleans_dropped_file(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 9)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"
    # 落盘失败必须回滚，磁盘无残留，数据库无脏记录
    assert _evidence_files(client) == []
    assert client.get(f"{_ITEM_PATH}/{item['id']}").json()["data"]["files"] == []


def test_extraction_revision_conflict(client, create_item):
    item = create_item()
    uploaded = _upload_ok(client, item["id"], 1)
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/extractions",
        headers=idem("ex-stale"),
        json={"expectedRevision": 1, "fileIds": [uploaded["file"]["id"]]},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_confirm_revision_conflict(client, create_item):
    item = create_item()
    client.patch(f"{_ITEM_PATH}/{item['id']}", json={"expectedRevision": 1, "changes": {"merchant": "A"}})
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-stale"),
        json=_confirm_payload(1, {}),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_export_revision_conflict(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/exports",
        headers=idem("ex-stale2"),
        json={"expectedRevision": 9, "format": "zip"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


# --------------------------------------------------------------------------- #
# 场景 5：文件上传边界
# --------------------------------------------------------------------------- #


def test_upload_empty_file_rejected(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1, content=b"")
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_oversized_file_rejected(client, create_item):
    item = create_item()
    oversize = png_bytes() + b"\x00" * (10 * 1024 * 1024)
    resp = _upload(client, item["id"], 1, content=oversize)
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert _evidence_files(client) == []


def test_upload_corrupted_image_rejected(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1, content=b"\x89PNG\r\n\x1a\n" + b"garbage")
    assert resp.status_code == 415
    assert _evidence_files(client) == []


def test_upload_unsupported_format_rejected(client, create_item):
    item = create_item()
    resp = _upload(client, item["id"], 1, content=_gif_bytes(), name="anim.gif")
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_invalid_expected_revision_rejected(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/files",
        headers=idem("bad-rev"),
        files={"file": ("r.png", png_bytes(), "image/png")},
        data={"kind": "receipt", "expectedRevision": "abc"},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_upload_to_missing_item_not_found(client):
    resp = _upload(client, "missing-item", 1)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_uploaded_file_content_round_trip_with_chinese_name(client, create_item):
    item = create_item()
    content = jpeg_bytes()
    uploaded = _upload(client, item["id"], 1, content=content, name="收据凭证.jpg").json()["data"]
    file_id = uploaded["file"]["id"]
    assert uploaded["file"]["name"] == "收据凭证.jpg"

    got = client.get(f"{_ITEM_PATH}/{item['id']}/files/{file_id}/content")
    assert got.status_code == 200
    assert got.content == content
    assert hashlib.sha256(got.content).hexdigest() == uploaded["file"]["sha256"]
    assert "UTF-8''" in got.headers["content-disposition"]

    download = client.get(
        f"{_ITEM_PATH}/{item['id']}/files/{file_id}/content", params={"download": "true"}
    )
    assert download.headers["content-disposition"].startswith("attachment")


# --------------------------------------------------------------------------- #
# 场景 6：AI 提取
# --------------------------------------------------------------------------- #


def _run_extraction(client, item_id, revision, file_ids, key=None):
    return client.post(
        f"{_ITEM_PATH}/{item_id}/extractions",
        headers=idem() if key is None else {"Idempotency-Key": key},
        json={"expectedRevision": revision, "fileIds": file_ids},
    )


def test_extraction_success_candidates_have_evidence(client, create_item):
    item = create_item(name="智能手表X1")
    uploaded = _upload_ok(client, item["id"], 1)
    file_id = uploaded["file"]["id"]

    resp = _run_extraction(client, item["id"], 2, [file_id])
    assert resp.status_code == 202
    job = resp.json()["data"]
    assert job["status"] == "queued"
    assert job["itemRevision"] == 2

    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    assert polled["status"] == "succeeded"
    fields = polled["result"]["fields"]
    for name, candidate in fields.items():
        if candidate["value"] is not None:
            assert candidate["evidence"], name
            assert candidate["evidence"][0]["fileId"] == file_id
            assert candidate["evidence"][0]["quote"]


def test_extraction_never_writes_item(client, create_item):
    item = create_item(name="智能手表X1")
    uploaded = _upload_ok(client, item["id"], 1)
    job = _run_extraction(client, item["id"], 2, [uploaded["file"]["id"]], key=idem_key("ex-nowrite")).json()["data"]
    client.get(f"/api/v1/extractions/{job['id']}")

    detail = client.get(f"{_ITEM_PATH}/{item['id']}").json()["data"]
    assert detail["revision"] == 2
    assert detail["status"] == "pending"
    assert detail["name"] == "智能手表X1"
    assert detail["priceInCents"] is None


def test_extraction_job_not_found(client):
    resp = client.get("/api/v1/extractions/no-such-job")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_extraction_missing_item_not_found(client):
    resp = _run_extraction(client, "missing-item", 1, ["f1"], key=idem_key("ex-missing-item"))
    assert resp.status_code == 404


def test_extraction_rejects_duplicate_and_empty_file_ids(client, create_item):
    item = create_item()
    _upload_ok(client, item["id"], 1)
    dup = _run_extraction(client, item["id"], 2, ["same", "same"], key=idem_key("ex-dup"))
    assert dup.status_code == 422

    empty = _run_extraction(client, item["id"], 2, [], key=idem_key("ex-empty"))
    assert empty.status_code == 422


def test_extraction_job_in_progress(client, create_item):
    item = create_item()
    _active_extraction(client, item["id"], revision=1)
    resp = _run_extraction(client, item["id"], 1, ["f1"], key=idem_key("ex-inflight"))
    assert resp.status_code == 409
    body = resp.json()["error"]
    assert body["code"] == "JOB_IN_PROGRESS"
    assert body["details"]["jobId"] == "job_active"


def test_extraction_ai_unavailable(client_factory):
    client = client_factory(extraction_provider="deepseek")
    item = _create(client, name="x")
    uploaded = _upload_ok(client, item["id"], 1)
    resp = _run_extraction(client, item["id"], 2, [uploaded["file"]["id"]], key=idem_key("ex-unavail"))
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "AI_UNAVAILABLE"


# --------------------------------------------------------------------------- #
# 场景 7：人工确认
# --------------------------------------------------------------------------- #


def test_confirm_success_sets_confirmed_and_counts(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-ok"),
        json=_confirm_payload(1, {"merchant": "星辰数码", "priceInCents": 129900, "duration": "12个月"}),
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "confirmed"
    assert data["revision"] == 2
    assert [e["title"] for e in data["events"]] == ["用户核对信息"]

    counts = client.get(_ITEM_PATH).json()["data"]["counts"]
    assert counts == {"all": 1, "pending": 0, "confirmed": 1}


def test_confirm_missing_item_not_found(client):
    resp = client.post(
        f"{_ITEM_PATH}/missing/confirm", headers=idem("cf-missing"), json=_confirm_payload(1, {})
    )
    assert resp.status_code == 404


def test_confirm_unknown_job_not_found(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-badjob"),
        json=_confirm_payload(1, {"name": "X"}, extractionJobId="nope", usedSuggestionFields=["name"]),
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_confirm_job_not_succeeded_rejected(client, create_item):
    item = create_item()
    _active_extraction(client, item["id"], status="queued", revision=1, job_id="job_q")
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-q"),
        json=_confirm_payload(1, {}, extractionJobId="job_q", usedSuggestionFields=[]),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_confirm_used_fields_requires_job_id(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-nouserjob"),
        json=_confirm_payload(1, {"name": "X"}, usedSuggestionFields=["name"]),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["fieldErrors"].get("usedSuggestionFields")


def test_confirm_candidate_without_evidence_rejected(client, create_item):
    item = create_item()
    result = json.dumps(
        {"fields": {"name": {"value": "X", "evidence": []}}, "warnings": []},
        ensure_ascii=False,
    )
    _active_extraction(client, item["id"], status="succeeded", revision=1, result=result, job_id="job_no_ev")
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-noev"),
        json=_confirm_payload(1, {"name": "X"}, extractionJobId="job_no_ev", usedSuggestionFields=["name"]),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["fieldErrors"].get("name")


def test_confirm_future_purchase_date_rejected(client, create_item):
    item = create_item()
    future = (shanghai_today() + timedelta(days=3)).isoformat()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-future"),
        json=_confirm_payload(1, {"purchaseDate": future}),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["fieldErrors"].get("purchaseDate")


def test_confirm_invalid_category_rejected(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/confirm",
        headers=idem("cf-cat"),
        json=_confirm_payload(1, {"category": "不存在"}),
    )
    assert resp.status_code == 422


def test_confirm_is_idempotent(client, create_item):
    item = create_item()
    key = {"Idempotency-Key": idem_key("cf-replay")}
    payload = _confirm_payload(1, {"merchant": "A"})
    first = client.post(f"{_ITEM_PATH}/{item['id']}/confirm", headers=key, json=payload)
    second = client.post(f"{_ITEM_PATH}/{item['id']}/confirm", headers=key, json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()["data"] == second.json()["data"]
    assert client.get(f"{_ITEM_PATH}/{item['id']}").json()["data"]["revision"] == 2


# --------------------------------------------------------------------------- #
# 场景 8：导出 ZIP
# --------------------------------------------------------------------------- #


def test_export_zip_round_trip_and_manifest(client, create_item):
    item = create_item(name="阅读台灯")
    uploaded = _upload_ok(client, item["id"], 1)
    file_id = uploaded["file"]["id"]
    sha = uploaded["file"]["sha256"]

    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/exports",
        headers=idem("exp-ok"),
        json={"expectedRevision": 2, "format": "zip"},
    )
    assert resp.status_code == 202
    job = resp.json()["data"]
    assert job["status"] == "queued"

    status = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    assert status["status"] == "succeeded"
    assert status["expiresAt"]

    download = client.get(f"/api/v1/exports/{job['id']}/content")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    disposition = download.headers["content-disposition"]
    assert disposition.startswith("attachment")
    assert "r2" in disposition

    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        names = set(archive.namelist())
        assert {"report.html", "manifest.json", f"evidence/{file_id}.png"} <= names
        assert hashlib.sha256(archive.read(f"evidence/{file_id}.png")).hexdigest() == sha
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["itemId"] == item["id"]
        assert manifest["revision"] == 2
        assert manifest["files"][0]["fileId"] == file_id
        assert manifest["files"][0]["zipPath"] == f"evidence/{file_id}.png"


def test_export_without_evidence_notes_missing(client, create_item):
    item = create_item(name="无凭证")
    job = client.post(
        f"{_ITEM_PATH}/{item['id']}/exports",
        headers=idem("exp-noev"),
        json={"expectedRevision": 1, "format": "zip"},
    ).json()["data"]
    download = client.get(f"/api/v1/exports/{job['id']}/content")
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["note"] == "未附原始凭证"
        assert manifest["files"] == []


def test_export_invalid_format_rejected(client, create_item):
    item = create_item()
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/exports",
        headers=idem("exp-badfmt"),
        json={"expectedRevision": 1, "format": "pdf"},
    )
    assert resp.status_code == 422


def test_export_missing_item_not_found(client):
    resp = client.post(
        f"{_ITEM_PATH}/missing/exports",
        headers=idem("exp-missing"),
        json={"expectedRevision": 1, "format": "zip"},
    )
    assert resp.status_code == 404


def test_export_job_in_progress(client, create_item):
    item = create_item()
    _active_export(client, item["id"], revision=1)
    resp = client.post(
        f"{_ITEM_PATH}/{item['id']}/exports",
        headers=idem("exp-inflight"),
        json={"expectedRevision": 1, "format": "zip"},
    )
    assert resp.status_code == 409
    body = resp.json()["error"]
    assert body["code"] == "JOB_IN_PROGRESS"
    assert body["details"]["jobId"] == "exp_active"


def test_export_download_missing_job_not_found(client):
    resp = client.get("/api/v1/exports/no-such-job/content")
    assert resp.status_code == 404


def test_export_not_ready_returns_409(client, create_item):
    item = create_item()
    _active_export(client, item["id"], status="queued", revision=1, job_id="exp_queued_x")
    resp = client.get("/api/v1/exports/exp_queued_x/content")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "EXPORT_NOT_READY"