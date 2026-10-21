"""P2 接口测试：证据 ZIP 导出与文件完整性。"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

from tests.conftest import idem
from tests.support import png_bytes


def _create_with_file(client):
    item = client.post("/api/v1/items", headers=idem(), json={"name": "阅读台灯"}).json()["data"]
    content = png_bytes()
    resp = client.post(
        f"/api/v1/items/{item['id']}/files",
        headers=idem(),
        files={"file": ("receipt.png", content, "image/png")},
        data={"kind": "receipt", "expectedRevision": "1"},
    )
    uploaded = resp.json()["data"]
    return item, uploaded, content


def test_export_zip_manifest_and_file_integrity(client):
    item, uploaded, content = _create_with_file(client)
    file_id = uploaded["file"]["id"]
    file_sha = uploaded["file"]["sha256"]

    resp = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem(),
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
    assert "attachment" in download.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        names = archive.namelist()
        assert "report.html" in names
        assert "manifest.json" in names
        evidence_name = f"evidence/{file_id}.png"
        assert evidence_name in names

        evidence = archive.read(evidence_name)
        assert hashlib.sha256(evidence).hexdigest() == file_sha
        assert evidence == content

        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["files"][0]["sha256"] == file_sha
        assert manifest["files"][0]["fileId"] == file_id

        html = archive.read("report.html").decode("utf-8")
        assert "档案说明" in html


def test_export_revision_conflict(client):
    item = client.post("/api/v1/items", headers=idem(), json={"name": "x"}).json()["data"]
    resp = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem(),
        json={"expectedRevision": 9, "format": "zip"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REVISION_CONFLICT"


def test_export_not_ready(client, create_item):
    item = create_item()
    container = client.app.state.container
    with container.db.transaction() as conn:
        container.exports.insert(
            conn,
            {
                "id": "exp_queued",
                "item_id": item["id"],
                "owner_id": "user_a",
                "item_revision": 1,
                "status": "queued",
                "snapshot": json.dumps({"item": {}, "files": [], "events": []}),
                "artifact_path": None,
                "error": None,
                "created_at": "2026-10-11T00:00:00Z",
                "updated_at": "2026-10-11T00:00:00Z",
                "expires_at": None,
            },
        )
    resp = client.get("/api/v1/exports/exp_queued/content")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "EXPORT_NOT_READY"


def test_export_expired(client, create_item):
    item = create_item()
    resp = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem(),
        json={"expectedRevision": 1, "format": "zip"},
    )
    job_id = resp.json()["data"]["id"]
    container = client.app.state.container
    with container.db.transaction() as conn:
        container.exports.update(conn, job_id, {"expires_at": "2000-01-01T00:00:00Z"})
    download = client.get(f"/api/v1/exports/{job_id}/content")
    assert download.status_code == 410
    assert download.json()["error"]["code"] == "EXPORT_EXPIRED"


def test_export_without_evidence_notes_missing(client):
    item = client.post("/api/v1/items", headers=idem(), json={"name": "无凭证"}).json()["data"]
    resp = client.post(
        f"/api/v1/items/{item['id']}/exports",
        headers=idem(),
        json={"expectedRevision": 1, "format": "zip"},
    )
    job_id = resp.json()["data"]["id"]
    download = client.get(f"/api/v1/exports/{job_id}/content")
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["note"] == "未附原始凭证"
        html = archive.read("report.html").decode("utf-8")
        assert "未附原始凭证" in html