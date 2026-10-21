"""整物品删除的路由、真实文件/SQLite、幂等缓存及崩溃恢复回归。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.application.container import build_container
from app.core.errors import ApiError
from tests.conftest import idem
from tests.session_support import TEST_SESSION_SECRET, signed_session
from tests.support import ASGIClient, make_settings, png_bytes


def remove(client, item, *, headers=None, revision=None, **kwargs):
    return client.request("DELETE", f"/api/v1/items/{item['id']}", headers=headers or idem(),
                          json={"expectedRevision": item["revision"] if revision is None else revision}, **kwargs)


def seed(client, *, name="合成删除对象", file_count=2):
    create_key, create_body = idem(), {"name": name, "merchant": "仅合成商店"}
    item = client.post("/api/v1/items", headers=create_key, json=create_body).json()["data"]
    requests = [("POST", "/api/v1/items", create_key, {"json": create_body})]
    for number in range(file_count):
        path, key = f"/api/v1/items/{item['id']}/files", idem()
        body = {"data": {"kind": "receipt", "expectedRevision": str(item["revision"])},
                "files": {"file": (f"合成凭证{number}.png", png_bytes(48 + number, 48), "image/png")}}
        uploaded = client.post(path, headers=key, **body)
        assert uploaded.status_code == 201, uploaded.text
        item = uploaded.json()["data"]["item"]
        requests.append(("POST", path, key, body))
    return item, requests


def state(container, item_id):
    with container.db.read() as conn:
        return {
            table: [dict(row) for row in conn.execute(f"SELECT * FROM {table} WHERE {'id' if table == 'items' else 'item_id'} = ?", (item_id,))]
            for table in ("items", "evidence_files", "timeline_events", "extraction_jobs", "export_jobs")
        }


def paths(container, item_id):
    with container.db.read() as conn:
        originals = [container.storage.path(row["storage_key"]) for row in container.files.list_by_item(conn, item_id)]
        archives = [Path(row["artifact_path"]) for row in container.exports.list_by_item(conn, item_id) if row["artifact_path"]]
    return originals + archives


def test_delete_item_removes_all_children_and_bytes_and_keeps_other_item(client):
    item, _ = seed(client)
    other, _ = seed(client, name="另一合成对象", file_count=1)
    c = client.app.state.container
    extraction = c.extraction_service.create("user_a", item["id"], item["revision"], [item["files"][0]["id"]])
    c.extraction_service.run(extraction.id)
    export = c.export_service.create("user_a", item["id"], item["revision"], "zip")
    c.export_service.run(export.id)
    other_export = c.export_service.create("user_a", other["id"], other["revision"], "zip")
    c.export_service.run(other_export.id)
    before_other = state(c, other["id"])
    before_paths, other_paths = paths(c, item["id"]), paths(c, other["id"])
    response = remove(client, item)
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"deletedItemId": item["id"]}
    assert response.json()["requestId"] == response.headers["x-request-id"]
    assert all(not rows for rows in state(c, item["id"]).values())
    assert all(not path.exists() for path in before_paths)
    assert state(c, other["id"]) == before_other and all(path.is_file() for path in other_paths)
    assert client.get(f"/api/v1/items/{item['id']}").status_code == 404
    assert client.get(f"/api/v1/extractions/{extraction.id}").status_code == 404
    assert client.get(f"/api/v1/exports/{export.id}/content").status_code == 404
    assert client.get(f"/api/v1/exports/{other_export.id}/content").status_code == 200
    listed = client.get("/api/v1/items").json()["data"]
    assert [row["id"] for row in listed["items"]] == [other["id"]]
    assert listed["counts"] == {"all": 1, "pending": 1, "confirmed": 0}


def test_delete_item_without_files_succeeds_and_replays_original_200(client):
    item, _ = seed(client, file_count=0)
    key = idem()
    first = remove(client, item, headers=key)
    replay = remove(client, item, headers=key)
    assert first.status_code == replay.status_code == 200 and first.json() == replay.json()
    assert remove(client, item).status_code == 404
    conflict = remove(client, item, headers=key, revision=2)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert client.get("/api/v1/items").json()["data"]["counts"]["all"] == 0


@pytest.mark.parametrize("revision", [0, -1, True, "3", 3.0, None])
def test_delete_item_rejects_invalid_revision(client, revision):
    item, _ = seed(client, file_count=0)
    response = client.request("DELETE", f"/api/v1/items/{item['id']}", headers=idem(), json={"expectedRevision": revision})
    assert response.status_code == 422
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


def test_delete_item_rejects_stale_revision_and_missing_idempotency_key(client):
    item, _ = seed(client)
    stale = remove(client, item, revision=1)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "REVISION_CONFLICT"
    missing = client.request("DELETE", f"/api/v1/items/{item['id']}", json={"expectedRevision": item["revision"]})
    assert missing.status_code == 422
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item


def test_delete_item_auth_ownership_and_origin(tmp_path):
    client = ASGIClient.from_settings(make_settings(tmp_path, dev_user_id=None, session_secret=TEST_SESSION_SECRET,
        enforce_origin=True, frontend_origin="http://localhost:5173"))
    a, b = signed_session("user_a"), signed_session("user_b")
    item = client.post("/api/v1/items", headers=idem(), cookies=a, json={"name": "合成权限对象"}).json()["data"]
    assert remove(client, item).status_code == 401
    assert remove(client, item, cookies=b).status_code == 404
    response = remove(client, item, cookies=a, headers={**idem(), "Origin": "https://untrusted.invalid"})
    assert response.status_code == 403
    assert client.get(f"/api/v1/items/{item['id']}", cookies=a).status_code == 200
    assert remove(client, item, cookies=a, headers={**idem(), "Origin": "http://localhost:5173"}).status_code == 200


@pytest.mark.parametrize("kind,job_state", [(kind, status) for kind in ("extraction", "export") for status in ("queued", "processing")])
def test_delete_item_blocks_active_jobs(client, kind, job_state):
    item, _ = seed(client, file_count=1)
    c = client.app.state.container
    service = getattr(c, kind + "_service")
    repository = c.extractions if kind == "extraction" else c.exports
    job = service.create("user_a", item["id"], item["revision"], [item["files"][0]["id"]] if kind == "extraction" else "zip")
    if job_state == "processing":
        with c.db.transaction() as conn:
            repository.claim(conn, job.id, job.updated_at)
    before = state(c, item["id"])
    response = remove(client, item)
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_IN_PROGRESS"
    assert response.json()["error"]["details"]["jobId"] == job.id
    assert state(c, item["id"]) == before and all(path.is_file() for path in paths(c, item["id"]))


@pytest.mark.parametrize("failure", ["second_file", "archive_move", "item_delete", "idempotency"])
def test_delete_item_failure_restores_everything_including_old_cached_responses(client, monkeypatch, failure):
    item, requests = seed(client)
    c = client.app.state.container
    job = c.export_service.create("user_a", item["id"], item["revision"], "zip")
    c.export_service.run(job.id)
    before = state(c, item["id"])
    original_bytes = {path: path.read_bytes() for path in paths(c, item["id"])}
    key = idem()

    def fail(*args, **kwargs):
        raise OSError("synthetic item failure")

    with monkeypatch.context() as patch:
        if failure == "second_file":
            original_stage = c.delete_item_service._evidence_stage.stage
            called = []

            def second_file_fail(path):
                called.append(path)
                return original_stage(path) if len(called) == 1 else fail()

            patch.setattr(c.delete_item_service._evidence_stage, "stage", second_file_fail)
        elif failure == "archive_move":
            patch.setattr(c.delete_item_service._export_stage, "stage", fail)
        elif failure == "item_delete":
            patch.setattr(c.items, "delete", fail)
        else:
            patch.setattr(c.idempotency, "_store", fail)
        response = remove(client, item, headers=key)
    assert response.status_code == 500
    assert state(c, item["id"]) == before
    assert all(path.read_bytes() == data for path, data in original_bytes.items())
    method, path, old_key, body = requests[0]
    assert client.request(method, path, headers=old_key, **body).status_code == 201
    assert remove(client, item, headers=key).status_code == 200


def test_old_create_upload_confirm_job_and_file_delete_caches_become_safe_tombstones(client):
    item, requests = seed(client)
    other, other_requests = seed(client, name="保留的独立合成对象", file_count=0)
    for suffix, body in (
        ("extractions", {"expectedRevision": item["revision"], "fileIds": [item["files"][0]["id"]]}),
        ("exports", {"expectedRevision": item["revision"], "format": "zip"}),
    ):
        path, key = f"/api/v1/items/{item['id']}/{suffix}", idem()
        assert client.post(path, headers=key, json=body).status_code == 202
        requests.append(("POST", path, key, {"json": body}))
    confirm_body = {"expectedRevision": item["revision"], "fields": {
        **{name: item[name] for name in ("name", "model", "category", "merchant", "priceInCents", "purchaseDate", "quote", "duration", "deadline")},
    }}
    path, key = f"/api/v1/items/{item['id']}/confirm", idem()
    response = client.post(path, headers=key, json=confirm_body)
    assert response.status_code == 200, response.text
    item = response.json()["data"]
    requests.append(("POST", path, key, {"json": confirm_body}))
    path, key = f"/api/v1/items/{item['id']}/files/{item['files'][0]['id']}", idem()
    body = {"expectedRevision": item["revision"]}
    response = client.request("DELETE", path, headers=key, json=body)
    assert response.status_code == 200, response.text
    item = response.json()["data"]["item"]
    requests.append(("DELETE", path, key, {"json": body}))
    final_key = idem()
    assert remove(client, item, headers=final_key).status_code == 200
    c = client.app.state.container
    for method, path, old_key, body in requests:
        response = client.request(method, path, headers=old_key, **body)
        assert response.status_code == 410, response.text
        assert response.json()["error"]["code"] == "RESOURCE_REMOVED"
        assert item["name"] not in response.text and item["merchant"] not in response.text
        with c.db.read() as conn:
            row = c.idempotency_records.get(conn, "user_a", method, path, old_key["Idempotency-Key"])
        assert row["state"] == "invalidated" and row["response_body"] is None and row["response_status"] is None
    changed = client.post("/api/v1/items", headers=requests[0][2], json={"name": "different"})
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    method, path, key, body = other_requests[0]
    retained = client.request(method, path, headers=key, **body)
    assert retained.status_code == 201 and retained.json()["data"]["id"] == other["id"]
    assert client.get("/api/v1/items").json()["data"]["counts"]["all"] == 1
    assert remove(client, item, headers=final_key).status_code == 200


def test_delete_item_with_missing_original_and_post_commit_purge_failure_can_recover(client, monkeypatch):
    item, _ = seed(client)
    c = client.app.state.container
    originals = paths(c, item["id"])
    originals[0].unlink()
    with monkeypatch.context() as patch:
        patch.setattr(c.delete_item_service._evidence_stage, "purge", lambda key: (_ for _ in ()).throw(PermissionError("synthetic")))
        assert remove(client, item).status_code == 200
    staged = c.delete_item_service._evidence_stage.directory
    assert [path for path in staged.rglob("*") if path.is_file()]
    c.delete_evidence_service.recover()
    assert not [path for path in staged.rglob("*") if path.is_file()]
    assert all(not path.exists() for path in originals)


def test_two_containers_cannot_delete_item_twice(tmp_path):
    settings = make_settings(tmp_path)
    containers = [build_container(settings), build_container(settings)]
    c = containers[0]
    item = c.item_service.create("user_a", {"name": "synthetic concurrent item"})
    _, item = c.upload_service.upload("user_a", item.id, 1, "receipt", "x.png", png_bytes())
    barrier = threading.Barrier(2)

    def attempt(number):
        current, key = containers[number], str(number)
        barrier.wait(timeout=5)
        try:
            return current.idempotency.run(user_id="user_a", method="DELETE", path=f"/api/v1/items/{item.id}",
                key=key, request_hash="same", handler=lambda: (200, current.delete_item_service.delete(
                    "user_a", item.id, item.revision, key).model_dump(by_alias=True)))[0]
        except ApiError as exc:
            return exc.http_status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 404]
    assert all(not rows for rows in state(c, item.id).values())


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize("shared_root", [False, True])
def test_real_process_crash_during_item_deletion_restores_or_purges_all_resources(tmp_path, committed, shared_root):
    backend = Path(__file__).resolve().parents[1]
    script = r'''
import json, os, sys
from pathlib import Path
from app.application.container import build_container
from tests.support import make_settings, png_bytes
root = Path(sys.argv[1])
settings = make_settings(root, evidence_dir=root/'media', exports_dir=root/'media') if sys.argv[3] == 'True' else make_settings(root)
c = build_container(settings)
item = c.item_service.create('user_a', {'name': 'synthetic item crash'})
for i in range(2):
    _, item = c.upload_service.upload('user_a', item.id, item.revision, 'receipt', 'x.png', png_bytes(48+i, 48))
job = c.export_service.create('user_a', item.id, item.revision, 'zip')
c.export_service.run(job.id)
c.idempotency.run(user_id='user_a', method='POST', path='/api/v1/items', key='cached-create',
    request_hash='synthetic-hash', handler=lambda: (201, {'data':item.model_dump(by_alias=True), 'requestId':'synthetic'}))
print(json.dumps({'item':item.id, 'job':job.id}), flush=True)
if sys.argv[2] == 'True':
    c.delete_item_service._evidence_stage.purge = lambda key: None
    c.delete_item_service._export_stage.purge = lambda key: None
    c.delete_item_service.delete('user_a', item.id, item.revision)
else:
    with c.db.transaction():
        c.delete_item_service.delete('user_a', item.id, item.revision)
        os._exit(0)
os._exit(0)
'''
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(backend), str(backend / "src")])
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(committed), str(shared_root)], cwd=backend,
                            env=env, capture_output=True, text=True, timeout=30, check=True)
    ids = json.loads(result.stdout)
    settings = make_settings(tmp_path, evidence_dir=tmp_path / "media", exports_dir=tmp_path / "media") if shared_root else make_settings(tmp_path)
    c = build_container(settings)
    after = state(c, ids["item"])
    assert bool(after["items"]) is not committed
    with c.db.read() as conn:
        cache = c.idempotency_records.get(conn, "user_a", "POST", "/api/v1/items", "cached-create")
    assert cache["state"] == ("invalidated" if committed else "succeeded")
    assert (cache["response_body"] is None) is committed
    if not committed:
        assert len(after["evidence_files"]) == 2
        assert all(path.is_file() for path in paths(c, ids["item"]))
        assert c.export_service.open_content("user_a", ids["job"])[0].startswith(b"PK")
    else:
        assert all(not rows for rows in after.values())
    for stage in (c.delete_item_service._evidence_stage, c.delete_item_service._export_stage):
        assert not [path for path in stage.directory.rglob("*") if path.is_file()]


def test_invalidated_create_key_stays_removed_after_ttl_and_allows_no_handler(client):
    item, requests = seed(client, file_count=0)
    assert remove(client, item).status_code == 200
    key = requests[0][2]["Idempotency-Key"]
    c = client.app.state.container
    with c.db.transaction() as conn:
        conn.execute("UPDATE idempotency_records SET created_at = '2000-01-01T00:00:00Z' WHERE key = ?", (key,))
    response = client.post("/api/v1/items", headers=requests[0][2], **requests[0][3])
    assert response.status_code == 410 and response.json()["error"]["code"] == "RESOURCE_REMOVED"
    assert client.get("/api/v1/items").json()["data"]["items"] == []


@pytest.mark.parametrize("delete_kind", ["item", "evidence"])
def test_unregistered_zip_after_export_process_crash_is_deleted_with_its_owner(tmp_path, delete_kind):
    backend = Path(__file__).resolve().parents[1]
    script = r'''
import json, os, sys
from pathlib import Path
from app.application.container import build_container
from tests.support import make_settings, png_bytes
c = build_container(make_settings(Path(sys.argv[1])))
item = c.item_service.create('user_a', {'name': 'synthetic unregistered ZIP'})
file, item = c.upload_service.upload('user_a', item.id, 1, 'receipt', 'x.png', png_bytes())
job = c.export_service.create('user_a', item.id, item.revision, 'zip')
print(json.dumps({'item':item.id, 'file':file.id, 'job':job.id}), flush=True)
c.export_service._mark = lambda *args, **kwargs: os._exit(0)
c.export_service.run(job.id)
'''
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(backend), str(backend / "src")])
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], cwd=backend,
                            env=env, capture_output=True, text=True, timeout=30, check=True)
    ids = json.loads(result.stdout)
    client = ASGIClient.from_settings(make_settings(tmp_path))
    c = client.app.state.container
    item = client.get(f"/api/v1/items/{ids['item']}").json()["data"]
    archive = tmp_path / "exports" / (ids["job"] + ".zip")
    assert archive.is_file() and archive.read_bytes().startswith(b"PK")
    with c.db.read() as conn:
        interrupted = c.exports.get_any(conn, ids["job"])
        assert interrupted["status"] == "failed" and interrupted["artifact_path"] is None
    unrelated = tmp_path / "exports" / "unrelated-preserve.zip"
    unrelated.write_bytes(b"synthetic unrelated bytes")
    if delete_kind == "item":
        response = remove(client, item)
    else:
        response = client.request("DELETE", f"/api/v1/items/{ids['item']}/files/{ids['file']}",
                                  headers=idem(), json={"expectedRevision": item["revision"]})
    assert response.status_code == 200, response.text
    assert not archive.exists() and unrelated.read_bytes() == b"synthetic unrelated bytes"


def test_delete_item_openapi_declares_typed_body_and_safe_410(client):
    spec = client.app.openapi()
    operation = spec["paths"]["/api/v1/items/{itemId}"]["delete"]
    assert operation["operationId"] == "deleteItem"
    assert {"sessionCookie": []} in operation["security"]
    assert operation["requestBody"]["required"] is True
    assert operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/DeleteItemRequest")
    assert spec["components"]["schemas"]["DeleteItemData"]["required"] == ["deletedItemId"]
    for status in (400, 401, 403, 404, 409, 410, 422, 500):
        assert operation["responses"][str(status)]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorEnvelope")
