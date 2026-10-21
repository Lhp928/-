"""R06/R07/R08/R09/R17/R20 transport and application regressions."""

from __future__ import annotations

import ast
import asyncio
import io
import json
import logging
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from app.api.uploads import read_bounded_upload
from app.core.clock import shanghai_today
from app.core.errors import ApiError
from tests.conftest import idem
from tests.support import _encode_multipart, png_bytes


def _fields():
    return {"name": "物品", "model": "", "category": "未分类", "merchant": "",
            "priceInCents": None, "purchaseDate": None, "quote": "", "duration": "", "deadline": None}


@pytest.mark.parametrize("operation", ["create", "patch", "confirm"])
def test_bom_only_name_is_rejected_without_writing(client, create_item, operation):
    name = " \ufeff\t\ufeff\n "
    item = create_item()
    if operation == "create":
        response = client.post("/api/v1/items", headers=idem(), json={"name": name})
    elif operation == "patch":
        response = client.patch(f"/api/v1/items/{item['id']}", json={"expectedRevision": 1, "changes": {"name": name}})
    else:
        fields = _fields()
        fields["name"] = name
        response = client.post(f"/api/v1/items/{item['id']}/confirm", headers=idem(), json={"expectedRevision": 1, "fields": fields})
    assert response.status_code == 422
    assert any(field.endswith("name") for field in response.json()["error"]["fieldErrors"])
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item
    assert client.get("/api/v1/items").json()["data"]["counts"]["all"] == 1


def test_text_trims_mixed_bom_edges_and_preserves_interior(client):
    name = "\ufeff \t\ufeff中文\ufeff名称\ufeff\n \ufeff"
    response = client.post("/api/v1/items", headers=idem(), json={"name": name, "merchant": " \ufeff商家\ufeff\t "})
    assert response.status_code == 201
    item = response.json()["data"]
    assert item["name"] == "中文\ufeff名称"
    assert item["merchant"] == "商家"
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


@pytest.mark.parametrize("field", ["name", "model", "category", "merchant", "quote"])
def test_patch_explicit_text_null_is_rejected_without_writing(client, create_item, field):
    item = create_item()
    response = client.patch(f"/api/v1/items/{item['id']}", json={"expectedRevision": 1, "changes": {field: None}})
    assert response.status_code == 422
    assert f"changes.{field}" in response.json()["error"]["fieldErrors"]
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


def test_empty_patch_is_rejected_and_nullable_fields_can_be_cleared(client, create_item):
    item = create_item(priceInCents=100, purchaseDate="2020-01-01")
    assert client.patch(f"/api/v1/items/{item['id']}", json={"expectedRevision": 1, "changes": {}}).status_code == 422
    response = client.patch(f"/api/v1/items/{item['id']}", json={"expectedRevision": 1, "changes": {"priceInCents": None, "purchaseDate": None}})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["priceInCents"] is None and data["purchaseDate"] is None and data["revision"] == 2


@pytest.mark.parametrize("revision", [True, 1.0, "1"])
@pytest.mark.parametrize("operation", ["patch", "confirm", "extractions", "exports"])
def test_revision_types_are_strict_on_every_json_write(client, create_item, revision, operation):
    item = create_item()
    payload = {"expectedRevision": revision}
    if operation == "patch":
        payload["changes"] = {"merchant": "new"}
        response = client.patch(f"/api/v1/items/{item['id']}", json=payload)
    else:
        payload.update({"confirm": {"fields": _fields()}, "extractions": {"fileIds": ["missing"]}, "exports": {"format": "zip"}}[operation])
        response = client.post(f"/api/v1/items/{item['id']}/{operation}", headers=idem(), json=payload)
    assert response.status_code == 422
    assert "expectedRevision" in response.json()["error"]["fieldErrors"]
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


@pytest.mark.parametrize("revision", ["²", "١", "9" * 5000, "0", "-1", "1.0"])
def test_invalid_multipart_revision_is_a_validation_error(client, create_item, revision):
    item = create_item()
    response = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(),
                           files={"file": ("证据.png", png_bytes(), "image/png")},
                           data={"kind": "receipt", "expectedRevision": revision})
    assert response.status_code == 422
    assert "expectedRevision" in response.json()["error"]["fieldErrors"]
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


@pytest.mark.parametrize("request_id", ["", "x" * 129, "中文", "bad\r\nheader"])
def test_invalid_request_id_is_replaced_on_success_and_error(client, request_id):
    for path, status in [("/api/v1/health", 200), ("/api/v1/items/missing", 404)]:
        response = client.get(path, headers={"X-Request-Id": request_id})
        assert response.status_code == status
        value = response.json()["requestId"]
        assert value.startswith("req_") and value.isascii() and len(value) <= 128
        assert response.headers["x-request-id"] == value


def test_unhandled_error_has_safe_log_and_header(client, monkeypatch, caplog):
    sensitive = "synthetic-key phone=13800000000 OCR=完整合成原文 C:\\private\\evidence.png"
    def fail(*args):
        raise RuntimeError(sensitive)
    monkeypatch.setattr(client.app.state.container.item_service, "get", fail)
    app = client.app
    class CaptureAfterResponse:
        state = app.state
        async def __call__(self, scope, receive, send):
            try:
                await app(scope, receive, send)
            except RuntimeError:
                pytest.fail("the ASGI server must not receive sensitive exception text to log")
    client.app = CaptureAfterResponse()
    with caplog.at_level(logging.ERROR, logger="aftercare"):
        response = client.get("/api/v1/items/anything", headers={"X-Request-Id": "x" * 129})
    assert response.status_code == 500
    assert response.headers["x-request-id"] == response.json()["requestId"]
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "RuntimeError" in caplog.text
    for text in [sensitive, "13800000000", "synthetic-key", "完整合成原文", str(Path(__file__).resolve()), "Traceback"]:
        assert text not in caplog.text and text not in response.text


def test_origin_rejection_has_the_same_correlation_header(client_factory):
    client = client_factory(frontend_origin="https://allowed.invalid", enforce_origin=True)
    response = client.post("/api/v1/items", headers={**idem(), "Origin": "https://other.invalid"}, json={"name": "物品"})
    assert response.status_code == 403
    assert response.headers["x-request-id"] == response.json()["requestId"]


def test_rate_limit_error_preserves_retry_after_header(client, monkeypatch):
    from fastapi import HTTPException
    def limited(*args):
        raise HTTPException(status_code=429, detail="稍后重试", headers={"Retry-After": "60"})
    monkeypatch.setattr(client.app.state.container.item_service, "get", limited)
    response = client.get("/api/v1/items/anything")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert response.headers["retry-after"] == "60"
    assert response.headers["x-request-id"] == response.json()["requestId"]


def test_safe_500_keeps_cors_headers_for_the_configured_frontend(client_factory, monkeypatch):
    origin = "https://allowed.invalid"
    client = client_factory(frontend_origin=origin)
    def fail(*args):
        raise RuntimeError("synthetic internal failure")
    monkeypatch.setattr(client.app.state.container.item_service, "get", fail)
    response = client.get("/api/v1/items/anything", headers={"Origin": origin})
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"
    assert response.headers["x-request-id"] == response.json()["requestId"]


@pytest.mark.parametrize("size", [32, 33])
def test_transport_reads_at_most_max_plus_one_and_closes_unknown_size_file(client, size):
    class TrackedUpload:
        size = None
        def __init__(self):
            self.data = io.BytesIO(b"x" * size)
            self.requests = []
            self.transferred = 0
            self.closed = False
        async def read(self, amount):
            self.requests.append(amount)
            value = self.data.read(amount)
            self.transferred += len(value)
            return value
        async def close(self):
            self.closed = True
    file = TrackedUpload()
    if size == 32:
        assert client._loop.run_until_complete(read_bounded_upload(file, 32)) == b"x" * 32
    else:
        with pytest.raises(ApiError) as failure:
            client._loop.run_until_complete(read_bounded_upload(file, 32))
        assert failure.value.http_status == 413
    assert file.transferred <= 33 and file.closed
    assert all(0 < amount <= 64 * 1024 for amount in file.requests)


def test_declared_oversized_upload_is_rejected_before_reading(client, create_item, monkeypatch):
    from fastapi import UploadFile
    item = create_item()
    async def must_not_read(*args):
        pytest.fail("oversized ingress must not reach UploadFile.read")
    monkeypatch.setattr(UploadFile, "read", must_not_read)
    response = client.post(f"/api/v1/items/{item['id']}/files",
                           headers={**idem(), "Content-Length": str(client.app.state.container.settings.max_image_bytes + 64 * 1024 + 1)},
                           files={"file": ("e.png", png_bytes(), "image/png")},
                           data={"kind": "receipt", "expectedRevision": "1"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert response.headers["x-request-id"] == response.json()["requestId"]
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


def _scope(path, content_type, headers):
    return {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.1"},
            "http_version": "1.1", "method": "POST", "scheme": "http", "path": path,
            "raw_path": path.encode(), "root_path": "", "query_string": b"",
            "headers": [(b"content-type", content_type.encode())] + [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": ("127.0.0.1", 1), "server": ("testserver", 80)}


def test_chunked_upload_stops_at_ingress_limit_without_content_length(client_factory, monkeypatch):
    from starlette import formparsers
    files = []
    original_spool = formparsers.SpooledTemporaryFile
    def track_spool(*args, **kwargs):
        file = original_spool(*args, **kwargs)
        files.append(file)
        return file
    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_spool)
    client = client_factory(max_image_bytes=64)
    item = client.post("/api/v1/items", headers=idem(), json={"name": "物品"}).json()["data"]
    body, content_type = _encode_multipart({"kind": "receipt", "expectedRevision": "1"}, {"file": ("e.png", b"x" * (70 * 1024), "image/png")})
    chunks = [body[index:index + 1024] for index in range(0, len(body), 1024)]
    received = []; sent = []
    async def receive():
        index = len(received)
        if index >= len(chunks):
            return {"type": "http.disconnect"}
        received.append(index)
        return {"type": "http.request", "body": chunks[index], "more_body": index + 1 < len(chunks)}
    async def send(message):
        sent.append(message)
    client._loop.run_until_complete(client.app(_scope(f"/api/v1/items/{item['id']}/files", content_type, idem()), receive, send))
    assert sent[0]["status"] == 413
    payload = json.loads(b"".join(message.get("body", b"") for message in sent))
    assert payload["error"]["code"] == "FILE_TOO_LARGE"
    assert len(received) < len(chunks)
    assert len(received) * 1024 <= 64 + 64 * 1024 + 1024
    assert files and all(file.closed for file in files)
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


def test_upload_heavy_work_yields_the_event_loop(client, create_item, monkeypatch):
    import anyio
    from anyio._core._eventloop import get_async_backend
    entered = threading.Event(); release = threading.Event()
    item = create_item()
    original_save = client.app.state.container.storage.save
    def delayed_save(data, key):
        entered.set()
        assert release.wait(3), "synchronous upload blocked the event loop"
        original_save(data, key)
    # Exercise the real AnyIO worker backend; test support normally inlines it.
    async def worker(func, *args, abandon_on_cancel=False, cancellable=None, limiter=None):
        return await get_async_backend().run_sync_in_worker_thread(func, args, abandon_on_cancel=abandon_on_cancel, limiter=limiter)
    monkeypatch.setattr(anyio.to_thread, "run_sync", worker)
    monkeypatch.setattr(client.app.state.container.storage, "save", delayed_save)
    body, content_type = _encode_multipart({"kind": "receipt", "expectedRevision": "1"}, {"file": ("e.png", png_bytes(), "image/png")})
    async def probe():
        task = asyncio.create_task(client._call(_scope(f"/api/v1/items/{item['id']}/files", content_type, idem()), body))
        try:
            for _ in range(100):
                await asyncio.sleep(0.01)
                if entered.is_set():
                    break
            assert entered.is_set() and not task.done()
            # A heartbeat continues while file storage is deliberately blocked.
            for _ in range(3):
                await asyncio.sleep(0.01)
                assert not task.done()
            release.set()
            while not task.done():
                await asyncio.sleep(0.01)
            return await task
        finally:
            release.set()
    assert client._loop.run_until_complete(probe()).status_code == 201


def test_runtime_openapi_declares_real_auth_errors_and_binary_content(client):
    spec = client.app.openapi()
    frozen = json.loads((Path(__file__).resolve().parents[2] / "docs/openapi-v1.json").read_text(encoding="utf-8"))
    assert spec["components"]["securitySchemes"]["sessionCookie"] == {"type": "apiKey", "in": "cookie", "name": "aftercare_session"}
    for path, operations in frozen["paths"].items():
        for method, operation in operations.items():
            actual = spec["paths"]["/api/v1" + path][method]
            assert actual["operationId"] == operation["operationId"]
            if path != "/health":
                assert {"sessionCookie": []} in actual["security"]
            for status in operation["responses"]:
                assert status in actual["responses"]
                if int(status) >= 400:
                    assert actual["responses"][status]["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/ErrorEnvelope"
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    assert set(spec["components"]["schemas"]["ErrorDetail"]["required"]) == {"code", "message", "fieldErrors", "details"}
    assert "application/zip" in spec["paths"]["/api/v1/exports/{jobId}/content"]["get"]["responses"]["200"]["content"]
    assert "image/png" in spec["paths"]["/api/v1/items/{itemId}/files/{fileId}/content"]["get"]["responses"]["200"]["content"]
    changes = spec["components"]["schemas"]["ItemChanges"]
    assert changes["minProperties"] == 1
    assert changes["properties"]["name"]["type"] == "string"
    assert changes["properties"]["name"]["maxLength"] == 60
    for field in ["name", "model", "category", "merchant", "quote"]:
        assert "default" not in changes["properties"][field]


def test_purchase_rule_is_enforced_by_application_entry_points(client, create_item):
    container = client.app.state.container
    future = (shanghai_today() + timedelta(days=1)).isoformat()
    with pytest.raises(ApiError) as failure:
        container.item_service.create("user_a", {"name": "future", "purchase_date": future})
    assert failure.value.http_status == 422
    item = create_item()
    with pytest.raises(ApiError):
        container.item_service.patch("user_a", item["id"], 1, {"purchase_date": future})
    fields = {"name": "future", "purchase_date": future}
    with pytest.raises(ApiError):
        container.confirm_service.confirm("user_a", item["id"], 1, fields, None, [])
    assert container.item_service.get("user_a", item["id"]).revision == 1


def test_api_routers_do_not_access_repositories_or_file_storage():
    directory = Path(__file__).resolve().parents[1] / "app/api/routers"
    forbidden = {"db", "items", "files", "events", "storage", "extractions", "exports"}
    for path in directory.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(("app.repositories", "app.integrations")), path
                assert all(alias.name != "ensure_not_future_purchase" for alias in node.names), path
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "container":
                assert node.attr not in forbidden, (path, node.lineno, node.attr)
