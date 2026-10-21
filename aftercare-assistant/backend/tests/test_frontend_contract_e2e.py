"""前后端真实联调契约测试：逐条复现前端 ``services/api/*.ts`` 的请求序列。

环境说明（为何不用浏览器/Node 真实 fetch）：
当前沙箱在 Windows 上禁用了 loopback socket 收发，无法启动 uvicorn 供前端真实
``fetch``。本测试改用 ``tests.support.ASGIClient`` 在同一线程内驱动**真实 FastAPI
应用**（真实路由、依赖注入、中间件、异常处理、SQLite、幂等存储、业务逻辑），
按前端实际的 path/method/headers/body 发起请求，并用**与前端相同的校验规则**
校验响应。因此这是等价的真实联调，而非 mock。

前端对照文件：
- ``src/services/http.ts``           信封校验、错误码映射、Idempotency-Key
- ``src/services/api/items.ts``      /health、/items、/items/{id}
- ``src/services/api/evidence.ts``   /items/{id}/files、/files/{fid}/content
- ``src/services/api/extractions.ts``/items/{id}/extractions、/extractions/{jid}
- ``src/services/api/confirm.ts``    /items/{id}/confirm
- ``src/services/api/exports.ts``    /items/{id}/exports、/exports/{jid}(/content)
"""

from __future__ import annotations

import re

from tests.conftest import idem
from tests.support import png_bytes

# ---- 与前端运行时校验等价的断言工具 ----

_UTC_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?Z$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")

# 前端 ExtractionFields 要求的 9 个候选字段
_CANDIDATE_FIELDS = {
    "name", "model", "category", "merchant", "priceInCents",
    "purchaseDate", "quote", "duration", "deadline",
}
_ITEM_STR_FIELDS = (
    "id", "name", "model", "category", "merchant", "status", "source",
    "missing", "quote", "duration", "icon", "art",
)
_EVIDENCE_STR_FIELDS = ("id", "name", "kind", "mimeType", "sha256", "uploadedAt")
_JOB_STATUSES = {"queued", "processing", "succeeded", "failed"}


def assert_item_dto(item: dict) -> None:
    """等价于前端 ``validateItemDTO`` + ``mapItemDTO`` 的字段要求。"""
    for key in _ITEM_STR_FIELDS:
        assert isinstance(item.get(key), str), f"item.{key} 必须是字符串"
    assert item["priceInCents"] is None or isinstance(item["priceInCents"], int)
    assert item["purchaseDate"] is None or isinstance(item["purchaseDate"], str)
    assert item["deadline"] is None or isinstance(item["deadline"], str)
    assert isinstance(item["revision"], int) and item["revision"] >= 1
    assert isinstance(item["createdAt"], str) and item["createdAt"]
    assert isinstance(item["updatedAt"], str) and item["updatedAt"]
    assert isinstance(item["files"], list) and isinstance(item["events"], list)
    for f in item["files"]:
        for key in _EVIDENCE_STR_FIELDS:
            assert isinstance(f.get(key), str), f"file.{key} 必须是字符串"
        assert isinstance(f["sizeBytes"], int)
    for e in item["events"]:
        for key in ("id", "date", "title", "note"):
            assert isinstance(e.get(key), str), f"event.{key} 必须是字符串"


def assert_extraction_job(job: dict) -> None:
    """等价于前端 ``validateExtractionJob``。"""
    assert isinstance(job["id"], str) and job["id"]
    assert isinstance(job["itemId"], str) and job["itemId"]
    assert isinstance(job["itemRevision"], int) and job["itemRevision"] >= 1
    assert job["status"] in _JOB_STATUSES
    assert isinstance(job["createdAt"], str) and job["createdAt"]
    assert isinstance(job["updatedAt"], str) and job["updatedAt"]
    if job["status"] == "succeeded":
        assert job["result"] is not None and job["error"] is None
        fields = job["result"]["fields"]
        assert set(fields.keys()) == _CANDIDATE_FIELDS, "提取字段名集合与前端不一致"
        for name, candidate in fields.items():
            value, evidence = candidate["value"], candidate["evidence"]
            assert isinstance(evidence, list)
            # 前端：value 为 null 当且仅当 evidence 为空
            assert (value is None) == (len(evidence) == 0), f"{name} 值与依据不一致"
            for ref in evidence:
                assert isinstance(ref["fileId"], str) and ref["fileId"]
                assert isinstance(ref["quote"], str) and ref["quote"]
    elif job["status"] == "failed":
        assert job["result"] is None and job["error"] is not None
        assert job["error"]["code"] and job["error"]["message"]
    else:
        assert job["result"] is None and job["error"] is None


def assert_export_job(job: dict) -> None:
    """等价于前端 ``validateExportJob``（注意其要求严格 UTC ``Z`` 时间戳）。"""
    assert isinstance(job["id"], str) and job["id"]
    assert isinstance(job["itemId"], str) and job["itemId"]
    assert isinstance(job["itemRevision"], int) and job["itemRevision"] >= 1
    assert job["status"] in _JOB_STATUSES
    assert _UTC_Z.match(job["createdAt"]), "createdAt 必须是 UTC Z 时间戳"
    assert _UTC_Z.match(job["updatedAt"]), "updatedAt 必须是 UTC Z 时间戳"
    if job["status"] == "succeeded":
        assert _UTC_Z.match(job["expiresAt"] or ""), "succeeded 任务必须带 UTC Z expiresAt"
    else:
        assert job["expiresAt"] is None
    if job["status"] == "failed":
        assert job["error"] is not None


# ---- 辅助请求 ----

def _create(client, **fields) -> dict:
    """等价于前端 ``createItem``：始终带 Idempotency-Key 与 toCreateRequest 字段。"""
    payload = {
        "name": "智能手表X1", "model": "X1-42mm", "category": "数码",
        "merchant": "星辰数码旗舰店", "priceInCents": 129900,
        "purchaseDate": "2026-10-01", "quote": "",
    }
    payload.update(fields)
    resp = client.post("/api/v1/items", headers=idem(), json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _upload(client, item_id, revision, *, content=None, name="receipt.png", kind="receipt"):
    """等价于前端 ``uploadEvidenceFile``：multipart file/kind/expectedRevision。"""
    return client.post(
        f"/api/v1/items/{item_id}/files",
        headers=idem(),
        files={"file": (name, content if content is not None else png_bytes(), "image/png")},
        data={"kind": kind, "expectedRevision": str(revision)},
    )


# ---- P0：健康检查、列表、创建、编辑、revision 冲突 ----

def test_frontend_health_list_create_patch(client):
    # checkHealth（initialize 前必调）
    health = client.get("/api/v1/health").json()
    assert health["data"] == {"status": "ok", "database": "ok"} and health["requestId"]

    # fetchItems（initialize）：items 数组 + counts
    listing = client.get("/api/v1/items").json()["data"]
    assert isinstance(listing["items"], list)
    assert set(listing["counts"].keys()) == {"all", "pending", "confirmed"}

    # createItem
    item = _create(client)
    assert_item_dto(item)
    assert item["revision"] == 1 and item["status"] == "pending" and item["source"] == "manual"

    # fetchItem（详情）
    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail == item

    # patchItem：成功改为「更改态」并前进 revision
    patched = client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "木白家居", "priceInCents": None}},
    )
    assert patched.status_code == 200
    data = patched.json()["data"]
    assert_item_dto(data)
    assert data["revision"] == 2 and data["merchant"] == "木白家居"

    # 过期 expectedRevision -> 409 REVISION_CONFLICT（前端保留草稿并提示刷新）
    conflict = client.patch(
        f"/api/v1/items/{item['id']}",
        json={"expectedRevision": 1, "changes": {"merchant": "x"}},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "REVISION_CONFLICT"


def test_frontend_create_idempotent_replay(client):
    # 前端会复用同一 Idempotency-Key 重试，后端必须返回同一资源
    key = idem("fe-replay")
    body = {"name": "阅读台灯"}
    first = client.post("/api/v1/items", headers=key, json=body).json()["data"]
    second = client.post("/api/v1/items", headers=key, json=body).json()["data"]
    assert first["id"] == second["id"]
    assert client.get("/api/v1/items").json()["data"]["counts"]["all"] == 1


# ---- P1：上传、原图、AI 提取候选、人工确认 ----

def test_frontend_upload_extraction_confirm_closed_loop(client):
    item = _create(client)

    # uploadEvidenceFile -> data.file + data.item
    uploaded = _upload(client, item["id"], 1)
    assert uploaded.status_code == 201, uploaded.text
    payload = uploaded.json()["data"]
    assert payload["file"]["kind"] == "receipt"
    assert payload["file"]["mimeType"] == "image/png"
    assert isinstance(payload["file"]["sizeBytes"], int) and payload["file"]["sizeBytes"] > 0
    assert _SHA256.match(payload["file"]["sha256"])
    file_id = payload["file"]["id"]
    assert_item_dto(payload["item"])
    assert payload["item"]["revision"] == 2

    # getEvidenceBlob（原图内容）
    content = client.get(f"/api/v1/items/{item['id']}/files/{file_id}/content")
    assert content.status_code == 200
    assert content.headers["content-type"] == "image/png"
    assert content.content[:8] == b"\x89PNG\r\n\x1a\n"

    # createExtraction：请求体 {expectedRevision, fileIds} + Idempotency-Key
    created = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem("fe-extract"),
        json={"expectedRevision": 2, "fileIds": [file_id]},
    )
    assert created.status_code == 202, created.text
    job = created.json()["data"]
    assert_extraction_job(job)
    assert job["status"] == "queued"

    # fetchExtractionJob（轮询至终态）
    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    assert_extraction_job(polled)
    assert polled["status"] == "succeeded"
    assert polled["itemId"] == item["id"] and polled["itemRevision"] == 2
    assert polled["result"]["fields"]["name"]["evidence"][0]["fileId"] == file_id

    # AI 候选绝不写入 Item
    after = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert after["revision"] == 2 and after["status"] == "pending"

    # confirmItem：只发送契约字段；成功 revision = expected+1 且 status=confirmed
    candidate_name = polled["result"]["fields"]["name"]["value"]
    confirm = client.post(
        f"/api/v1/items/{item['id']}/confirm",
        headers=idem("fe-confirm"),
        json={
            "expectedRevision": 2,
            "fields": {
                "name": candidate_name, "model": "", "category": "数码",
                "merchant": "", "priceInCents": None, "purchaseDate": None,
                "quote": "", "duration": "", "deadline": None,
            },
            "extractionJobId": job["id"],
            "usedSuggestionFields": ["name"],
        },
    )
    assert confirm.status_code == 200, confirm.text
    confirmed = confirm.json()["data"]
    assert_item_dto(confirmed)
    assert confirmed["id"] == item["id"]
    assert confirmed["status"] == "confirmed"
    assert confirmed["revision"] == 3  # expected(2) + 1


def test_frontend_upload_rejects_fake_image(client):
    item = _create(client)
    resp = _upload(client, item["id"], 1, content=b"not-an-image")
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
    # 失败不产生半条数据（前端仅在后端返回 file+item 后更新列表）
    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail["revision"] == 1 and detail["files"] == []


def test_frontend_extraction_ai_failure_isolated(client):
    item = _create(client)
    file_id = _upload(client, item["id"], 1).json()["data"]["file"]["id"]

    class _BoomExtractor:
        def extract(self, *args, **kwargs):
            raise RuntimeError("模型不可用")

    container = client.app.state.container
    container.extraction_service._extractor = _BoomExtractor()

    job = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": [file_id]},
    ).json()["data"]
    polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
    assert_extraction_job(polled)
    assert polled["status"] == "failed"
    assert polled["error"]["code"] == "EXTRACTION_FAILED"
    # 失败不污染物品
    detail = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert detail["revision"] == 2 and detail["status"] == "pending"


# ---- P2：导出 ZIP ----

def test_frontend_export_zip_closed_loop(client):
    item = _create(client)
    file_id = _upload(client, item["id"], 1).json()["data"]["file"]["id"]

    # createExport：{expectedRevision, format:'zip'} + Idempotency-Key
    created = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem("fe-export"),
        json={"expectedRevision": 2, "format": "zip"},
    )
    assert created.status_code == 202, created.text
    job = created.json()["data"]
    assert_export_job(job)
    assert job["status"] == "queued"

    # fetchExportJob（轮询至终态）
    polled = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    assert_export_job(polled)
    assert polled["status"] == "succeeded"
    assert polled["itemId"] == item["id"] and polled["itemRevision"] == 2

    # fetchExportDownload：application/zip + PK 头（前端只校验 ZIP 标识）
    download = client.get(f"/api/v1/exports/{job['id']}/content")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    assert "attachment" in download.headers["content-disposition"]
    assert download.content[:2] == b"PK"


def test_frontend_export_revision_conflict(client):
    item = _create(client)
    resp = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem(),
        json={"expectedRevision": 9, "format": "zip"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


# ---- 错误信封、鉴权、AI 不可用（前端错误分支直接依赖） ----

def test_frontend_error_envelopes(client):
    # 400 malformed JSON -> BAD_REQUEST
    bad_json = client.post(
        "/api/v1/items", headers=idem(), content=b"{not-json", content_type="application/json",
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["error"]["code"] == "BAD_REQUEST"

    # 404 NOT_FOUND（fetchItem / reloadItem 删除分支）
    missing = client.get("/api/v1/items/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
    assert missing.json()["requestId"]

    # 422 VALIDATION_ERROR + fieldErrors（前端映射到表单字段）
    invalid = client.post("/api/v1/items", headers=idem(), json={"priceInCents": 100})
    assert invalid.status_code == 422
    body = invalid.json()
    assert set(body.keys()) == {"error", "requestId"}
    assert set(body["error"].keys()) == {"code", "message", "fieldErrors", "details"}
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "name" in body["error"]["fieldErrors"]


def test_frontend_unauthorized(client_factory):
    client = client_factory(dev_user_id=None)
    resp = client.get("/api/v1/items")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


def test_frontend_ai_unavailable(client_factory):
    client = client_factory(extraction_provider="deepseek")  # 未配置密钥
    item = _create(client)
    file_id = _upload(client, item["id"], 1).json()["data"]["file"]["id"]
    resp = client.post(
        f"/api/v1/items/{item['id']}/extractions",
        headers=idem(),
        json={"expectedRevision": 2, "fileIds": [file_id]},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "AI_UNAVAILABLE"