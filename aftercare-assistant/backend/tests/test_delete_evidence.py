"""真实路由/SQLite/文件系统的单凭证删除与失败补偿回归。"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.application.container import build_container
from app.core.errors import ApiError
from tests.conftest import idem
from tests.session_support import TEST_SESSION_SECRET, signed_session
from tests.support import make_settings, png_bytes


def upload(client, item, *, name="合成票据.png"):
    response = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(),
                           data={"kind": "receipt", "expectedRevision": str(item["revision"])},
                           files={"file": (name, png_bytes(), "image/png")})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def delete(client, item, file_id, *, key=None, revision=None, **kwargs):
    return client.request("DELETE", f"/api/v1/items/{item['id']}/files/{file_id}",
                          headers=key or idem(), json={"expectedRevision": item["revision"] if revision is None else revision}, **kwargs)


def file_path(container, file_id):
    with container.db.read() as conn:
        return container.storage.path(container.files.get(conn, file_id, "user_a")["storage_key"])


def test_delete_only_selected_file_preserves_confirmed_fields_and_status(client, create_item):
    original = create_item(name="合成物品", model="型号A", merchant="合成商店", priceInCents=2690,
                           purchaseDate="2026-10-01", quote="仅合成承诺")
    first = upload(client, original)
    second = upload(client, first["item"], name="另一凭证.png")
    fields = {key: second["item"][key] for key in ("name", "model", "category", "merchant", "priceInCents", "purchaseDate", "quote", "duration", "deadline")}
    confirm = client.post(f"/api/v1/items/{original['id']}/confirm", headers=idem(),
                          json={"expectedRevision": 3, "fields": fields}).json()["data"]
    container = client.app.state.container
    removed_path, kept_path = file_path(container, first["file"]["id"]), file_path(container, second["file"]["id"])
    result = delete(client, confirm, first["file"]["id"])
    assert result.status_code == 200, result.text
    body = result.json()
    updated = body["data"]["item"]
    assert body["requestId"] and body["data"]["deletedFileId"] == first["file"]["id"]
    assert updated["revision"] == 5 and updated["status"] == "confirmed"
    assert {key: updated[key] for key in fields} == fields
    assert [row["id"] for row in updated["files"]] == [second["file"]["id"]]
    assert sum(event["title"] == "删除凭证" for event in updated["events"]) == 1
    assert not removed_path.exists() and kept_path.is_file()
    assert client.get(f"/api/v1/items/{original['id']}/files/{first['file']['id']}/content").status_code == 404
    assert client.get(f"/api/v1/items/{original['id']}/files/{second['file']['id']}/content").content == png_bytes()
    assert client.get(f"/api/v1/items/{original['id']}").json()["data"] == updated


def test_delete_last_file_keeps_item_and_revision(client, create_item):
    data = upload(client, create_item())
    result = delete(client, data["item"], data["file"]["id"])
    assert result.status_code == 200
    item = result.json()["data"]["item"]
    assert item["files"] == [] and item["name"] == data["item"]["name"]
    assert item["revision"] == 3 and item["status"] == "pending"


@pytest.mark.parametrize("revision", [0, -1, True, "2", 2.0, None])
def test_delete_strict_revision_json_boundary(client, create_item, revision):
    data = upload(client, create_item())
    response = client.request("DELETE", f"/api/v1/items/{data['item']['id']}/files/{data['file']['id']}",
                              headers=idem(), json={"expectedRevision": revision})
    assert response.status_code == 422
    assert file_path(client.app.state.container, data["file"]["id"]).is_file()


def test_delete_stale_revision_no_mutation(client, create_item):
    data = upload(client, create_item())
    response = delete(client, data["item"], data["file"]["id"], revision=1)
    assert response.status_code == 409 and response.json()["error"]["code"] == "REVISION_CONFLICT"
    assert client.get(f"/api/v1/items/{data['item']['id']}").json()["data"] == data["item"]


def test_delete_requires_valid_idempotency_key(client, create_item):
    data = upload(client, create_item())
    path = f"/api/v1/items/{data['item']['id']}/files/{data['file']['id']}"
    for headers in ({}, {"Idempotency-Key": "invalid"}):
        response = client.request("DELETE", path, headers=headers, json={"expectedRevision": 2})
        assert response.status_code == 422
    assert file_path(client.app.state.container, data["file"]["id"]).is_file()


def test_delete_replay_returns_original_result_and_conflicting_body_rejected(client, create_item):
    data = upload(client, create_item())
    key = idem()
    first = delete(client, data["item"], data["file"]["id"], key=key)
    replay = delete(client, data["item"], data["file"]["id"], key=key)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    conflict = delete(client, data["item"], data["file"]["id"], key=key, revision=3)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    new_key = delete(client, data["item"], data["file"]["id"])
    assert new_key.status_code == 404
    updated = client.get(f"/api/v1/items/{data['item']['id']}").json()["data"]
    assert updated["revision"] == 3 and len(updated["events"]) == 2


def test_delete_not_owned_wrong_item_and_missing_are_404(tmp_path):
    from tests.support import ASGIClient

    client = ASGIClient.from_settings(make_settings(tmp_path, dev_user_id=None, session_secret=TEST_SESSION_SECRET))
    a, b = signed_session("user_a"), signed_session("user_b")
    item = client.post("/api/v1/items", headers=idem(), cookies=a, json={"name": "合成隔离"}).json()["data"]
    response = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(), cookies=a,
                           data={"kind": "receipt", "expectedRevision": "1"}, files={"file": ("x.png", png_bytes(), "image/png")})
    data = response.json()["data"]
    path = f"/api/v1/items/{item['id']}/files/{data['file']['id']}"
    assert client.request("DELETE", path, headers=idem(), json={"expectedRevision": 2}).status_code == 401
    assert client.request("DELETE", path, headers=idem(), cookies=b, json={"expectedRevision": 2}).status_code == 404
    wrong = client.post("/api/v1/items", headers=idem(), cookies=a, json={"name": "另一物品"}).json()["data"]
    assert delete(client, wrong, data["file"]["id"], cookies=a).status_code == 404
    assert delete(client, data["item"], "missing", cookies=a).status_code == 404
    assert client.get(path + "/content", cookies=a).status_code == 200


@pytest.mark.parametrize("kind,state", [(kind, state) for kind in ("extraction", "export") for state in ("queued", "processing")])
def test_active_jobs_block_deletion_atomically(client, create_item, kind, state):
    data = upload(client, create_item())
    c = client.app.state.container
    service = getattr(c, kind + "_service")
    repo = c.extractions if kind == "extraction" else c.exports
    job = service.create("user_a", data["item"]["id"], 2, [data["file"]["id"]] if kind == "extraction" else "zip")
    if state == "processing":
        with c.db.transaction() as conn:
            assert repo.claim(conn, job.id, job.updated_at)
    response = delete(client, data["item"], data["file"]["id"])
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_IN_PROGRESS"
    assert response.json()["error"]["details"]["jobId"] == job.id
    assert client.get(f"/api/v1/items/{data['item']['id']}").json()["data"] == data["item"]
    assert file_path(c, data["file"]["id"]).is_file()


def test_old_candidate_and_zip_containing_deleted_evidence_are_invalidated(client, create_item):
    data = upload(client, create_item())
    c = client.app.state.container
    empty = c.export_service.create("user_a", data["item"]["id"], 2, "zip")
    c.export_service.run(empty.id)
    second = upload(client, data["item"])
    extraction = c.extraction_service.create("user_a", data["item"]["id"], 3, [second["file"]["id"]])
    c.extraction_service.run(extraction.id)
    keep_extraction = c.extraction_service.create("user_a", data["item"]["id"], 3, [data["file"]["id"]])
    c.extraction_service.run(keep_extraction.id)
    export = c.export_service.create("user_a", data["item"]["id"], 3, "zip")
    c.export_service.run(export.id)
    with c.db.read() as conn:
        old_zip = Path(c.exports.get_any(conn, export.id)["artifact_path"])
    response = delete(client, second["item"], second["file"]["id"])
    assert response.status_code == 200, response.text
    old = client.get(f"/api/v1/extractions/{extraction.id}").json()["data"]
    assert old["status"] == "failed" and old["result"] is None and old["error"]["code"] == "EVIDENCE_REMOVED"
    assert client.get(f"/api/v1/extractions/{keep_extraction.id}").json()["data"]["status"] == "succeeded"
    with c.db.read() as conn:
        assert json.loads(c.extractions.get_any(conn, extraction.id)["file_ids"]) == []
        invalid = c.exports.get_any(conn, export.id)
        assert invalid["artifact_path"] is None and invalid["snapshot"] == "{}"
    expired = client.get(f"/api/v1/exports/{export.id}/content")
    assert expired.status_code == 409 and expired.json()["error"]["code"] == "EVIDENCE_REMOVED"
    assert not old_zip.exists()
    # The earlier export contains only the retained evidence, so remains valid.
    assert client.get(f"/api/v1/exports/{empty.id}/content").status_code == 200
    fresh = c.export_service.create("user_a", data["item"]["id"], 4, "zip")
    c.export_service.run(fresh.id)
    payload, _ = c.export_service.open_content("user_a", fresh.id)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert [entry["fileId"] for entry in manifest["files"]] == [data["file"]["id"]]


@pytest.mark.parametrize("failure", ["move", "event", "idempotency"])
def test_failure_restores_files_rows_revision_and_jobs(client, create_item, monkeypatch, failure):
    data = upload(client, create_item())
    c = client.app.state.container
    job = c.export_service.create("user_a", data["item"]["id"], 2, "zip")
    c.export_service.run(job.id)
    original = file_path(c, data["file"]["id"])
    before_zip, _ = c.export_service.open_content("user_a", job.id)
    key = idem()

    def fail(*args, **kwargs):
        raise OSError("synthetic failure, no user data")

    with monkeypatch.context() as patch:
        if failure == "move":
            patch.setattr(c.delete_evidence_service._evidence_stage, "stage", fail)
        elif failure == "event":
            patch.setattr(c.events, "insert", fail)
        else:
            patch.setattr(c.idempotency, "_store", fail)
        response = delete(client, data["item"], data["file"]["id"], key=key)
    assert response.status_code == 500
    assert client.get(f"/api/v1/items/{data['item']['id']}").json()["data"] == data["item"]
    assert original.read_bytes() == png_bytes()
    assert c.export_service.open_content("user_a", job.id)[0] == before_zip
    assert delete(client, data["item"], data["file"]["id"], key=key).status_code == 200


def test_missing_physical_original_can_be_deleted(client, create_item):
    data = upload(client, create_item())
    file_path(client.app.state.container, data["file"]["id"]).unlink()
    response = delete(client, data["item"], data["file"]["id"])
    assert response.status_code == 200 and response.json()["data"]["item"]["files"] == []


def test_post_commit_cleanup_failure_keeps_safe_staging_and_can_recover(client, create_item, monkeypatch, caplog):
    data = upload(client, create_item())
    c = client.app.state.container
    stage = c.delete_evidence_service._evidence_stage
    with monkeypatch.context() as patch:
        patch.setattr(stage, "purge", lambda key: (_ for _ in ()).throw(PermissionError("synthetic")))
        response = delete(client, data["item"], data["file"]["id"])
    assert response.status_code == 200
    assert [path for path in stage.directory.rglob("*") if path.is_file()]
    assert client.get(f"/api/v1/items/{data['item']['id']}/files/{data['file']['id']}/content").status_code == 404
    assert "PermissionError" in caplog.text and "synthetic" not in caplog.text
    c.delete_evidence_service.recover()
    assert not [path for path in stage.directory.rglob("*") if path.is_file()]


def test_concurrent_different_keys_delete_once_across_containers(tmp_path):
    settings = make_settings(tmp_path)
    containers = [build_container(settings), build_container(settings)]
    c = containers[0]
    item = c.item_service.create("user_a", {"name": "concurrent synthetic"})
    evidence, item = c.upload_service.upload("user_a", item.id, 1, "receipt", "x.png", png_bytes())
    barrier = threading.Barrier(2)

    def attempt(index):
        current = containers[index]
        barrier.wait(timeout=5)
        try:
            return current.idempotency.run(user_id="user_a", method="DELETE", path="/synthetic-delete",
                key=str(index), request_hash="same", handler=lambda: (200, current.delete_evidence_service.delete(
                    "user_a", item.id, evidence.id, 2).model_dump(by_alias=True)))[0]
        except ApiError as exc:
            return exc.http_status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 404]
    after = c.item_service.get("user_a", item.id)
    assert after.revision == 3 and after.files == []
    assert sum(event.title == "删除凭证" for event in after.events) == 1


def test_nested_commit_callbacks_are_discarded_on_savepoint_or_outer_rollback(client):
    db = client.app.state.container.db
    called = []
    with db.transaction():
        db.on_commit(lambda: called.append("outer"))
        with pytest.raises(ValueError):
            with db.transaction():
                db.on_commit(lambda: called.append("rolled-back-savepoint"))
                raise ValueError("synthetic")
        with db.transaction():
            db.on_commit(lambda: called.append("nested"))
        assert called == []
    assert called == ["outer", "nested"]
    with pytest.raises(ValueError):
        with db.transaction():
            db.on_commit(lambda: called.append("rolled-back-outer"))
            raise ValueError("synthetic")
    assert called == ["outer", "nested"]


def test_concurrent_same_key_while_deletion_is_staged_returns_in_progress(client, create_item, monkeypatch):
    data = upload(client, create_item())
    c = client.app.state.container
    stage = c.delete_evidence_service._evidence_stage
    original_stage = stage.stage
    entered, release = threading.Event(), threading.Event()

    def pause_after_move(key):
        moved = original_stage(key)
        entered.set()
        assert release.wait(timeout=5)
        return moved

    def execute():
        return c.idempotency.run(user_id="user_a", method="DELETE", path="/synthetic-same-key",
            key="same", request_hash="same", handler=lambda: (200, c.delete_evidence_service.delete(
                "user_a", data["item"]["id"], data["file"]["id"], 2).model_dump(by_alias=True)))

    monkeypatch.setattr(stage, "stage", pause_after_move)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(execute)
        try:
            assert entered.wait(timeout=5)
            with pytest.raises(ApiError) as error:
                execute()
            assert error.value.code == "REQUEST_IN_PROGRESS"
        finally:
            release.set()
        assert future.result(timeout=5)[0] == 200
    assert execute()[0] == 200  # Replay does not move or delete anything again.
    assert c.item_service.get("user_a", data["item"]["id"]).revision == 3


def test_recovery_supports_existing_relative_export_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = build_container(make_settings(Path(".")))
    item = c.item_service.create("user_a", {"name": "relative synthetic"})
    job = c.export_service.create("user_a", item.id, 1, "zip")
    c.export_service.run(job.id)
    with c.db.read() as conn:
        path = c.exports.get_any(conn, job.id)["artifact_path"]
    assert not Path(path).is_absolute()
    stage = c.delete_evidence_service._export_stage
    relative = Path(path).resolve().relative_to(stage.root).as_posix()
    assert stage.stage(relative)
    c.delete_evidence_service.recover()
    assert Path(path).is_file()
    assert c.export_service.open_content("user_a", job.id)[0].startswith(b"PK")


def test_delete_openapi_declares_body_auth_idempotency_and_error_envelopes(client):
    spec = client.app.openapi()
    operation = spec["paths"]["/api/v1/items/{itemId}/files/{fileId}"]["delete"]
    assert operation["operationId"] == "deleteEvidence"
    assert {"sessionCookie": []} in operation["security"]
    assert operation["requestBody"]["required"] is True
    assert operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/DeleteEvidenceRequest")
    assert any(parameter["name"] == "Idempotency-Key" and parameter["required"] for parameter in operation["parameters"])
    revision = spec["components"]["schemas"]["DeleteEvidenceRequest"]["properties"]["expectedRevision"]
    assert revision["type"] == "integer" and revision["minimum"] == 1
    for status in (400, 401, 403, 404, 409, 422, 500):
        assert operation["responses"][str(status)]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorEnvelope")


@pytest.mark.parametrize("committed", [False, True])
def test_real_process_crash_recovers_staged_original_and_zip(tmp_path, committed):
    backend = Path(__file__).resolve().parents[1]
    script = r'''
import json, os, sys
from pathlib import Path
from app.application.container import build_container
from tests.support import make_settings, png_bytes
c = build_container(make_settings(Path(sys.argv[1])))
item = c.item_service.create('user_a', {'name': 'synthetic crash'})
file, item = c.upload_service.upload('user_a', item.id, 1, 'receipt', 'x.png', png_bytes())
job = c.export_service.create('user_a', item.id, 2, 'zip')
c.export_service.run(job.id)
print(json.dumps({'item':item.id, 'file':file.id, 'job':job.id}), flush=True)
if sys.argv[2] == 'True':
    c.delete_evidence_service._evidence_stage.purge = lambda key: None
    c.delete_evidence_service._export_stage.purge = lambda key: None
    c.delete_evidence_service.delete('user_a', item.id, file.id, 2)
else:
    with c.db.transaction():
        c.delete_evidence_service.delete('user_a', item.id, file.id, 2)
        os._exit(0)
os._exit(0)
'''
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(backend), str(backend / "src")])
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(committed)],
                            cwd=backend, env=env, capture_output=True, text=True, timeout=30, check=True)
    ids = json.loads(result.stdout)
    c = build_container(make_settings(tmp_path))
    item = c.item_service.get("user_a", ids["item"])
    assert item.revision == (3 if committed else 2)
    assert bool(item.files) is not committed
    job = c.export_service.get("user_a", ids["job"])
    assert job.status == ("failed" if committed else "succeeded")
    if not committed:
        assert file_path(c, ids["file"]).read_bytes() == png_bytes()
        assert c.export_service.open_content("user_a", job.id)[0].startswith(b"PK")
    for stage in (c.delete_evidence_service._evidence_stage, c.delete_evidence_service._export_stage):
        assert not [path for path in stage.directory.rglob("*") if path.is_file()]
