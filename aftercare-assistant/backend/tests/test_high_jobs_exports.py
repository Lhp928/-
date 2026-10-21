"""Regression coverage for interrupted workers and incomplete evidence exports."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import zipfile

import pytest

from app.application.container import build_container
from tests.support import make_settings, png_bytes

_BACKEND = Path(__file__).resolve().parents[1]


def _process(script: str, root: Path) -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(_BACKEND), str(_BACKEND / "src"), env.get("PYTHONPATH", "")]
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(root)],
        cwd=_BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=True,
    )
    return json.loads(result.stdout)


_SEED_IN_EXITED_PROCESS = """
import json, sys
from pathlib import Path
from app.application.container import build_container
from app.core.clock import to_rfc3339_z, utc_now
from tests.support import make_settings, png_bytes
c = build_container(make_settings(Path(sys.argv[1])))
records = []
for kind in ('extraction', 'export'):
    service = getattr(c, kind + '_service')
    repository = c.extractions if kind == 'extraction' else c.exports
    for state in ('queued', 'processing', 'succeeded', 'failed'):
        item = c.item_service.create('user_a', {'name': kind + state})
        file, item = c.upload_service.upload('user_a', item.id, 1, 'receipt', 'receipt.png', png_bytes())
        job = service.create('user_a', item.id, item.revision, [file.id] if kind == 'extraction' else 'zip')
        if state == 'processing':
            with c.db.transaction() as conn:
                repository.claim(conn, job.id, to_rfc3339_z(utc_now()))
        elif state == 'succeeded':
            service.run(job.id)
        elif state == 'failed':
            service._mark(job.id, {'status': 'failed', 'error': json.dumps({'code':'PREVIOUS_FAILURE', 'message':'retained'})})
        records.append({'kind':kind,'state':state,'job':job.id,'item':item.id,'revision':item.revision,'file':file.id,
                        'before':service.get('user_a', job.id).model_dump()})
print(json.dumps({'records': records}))
"""


def test_real_process_restart_recovers_jobs_and_preserves_terminal_states(tmp_path, monkeypatch):
    seeded = _process(_SEED_IN_EXITED_PROCESS, tmp_path)
    container = build_container(make_settings(tmp_path))
    for record in seeded["records"]:
        service = getattr(container, f"{record['kind']}_service")
        old = service.get("user_a", record["job"])
        if record["state"] in ("succeeded", "failed"):
            assert old.model_dump() == record["before"]
            continue
        assert old.status == "failed"
        assert old.error.code == "WORKER_RESTARTED"
        assert "重启" in old.error.message
        if record["kind"] == "extraction":
            assert old.result is None
        else:
            assert old.expires_at is None

        # A delayed callback for the interrupted ID must never restart its work.
        def unexpected(*args, **kwargs):
            pytest.fail("an interrupted task was executed again")

        with monkeypatch.context() as context:
            if record["kind"] == "extraction":
                context.setattr("app.application.extraction_service.run_extraction", unexpected)
            else:
                context.setattr(service, "_build_zip", unexpected)
            service.run(old.id)
        assert service.get("user_a", old.id).model_dump() == old.model_dump()

        fresh = service.create(
            "user_a", record["item"], record["revision"],
            [record["file"]] if record["kind"] == "extraction" else "zip",
        )
        service.run(fresh.id)
        assert service.get("user_a", fresh.id).status == "succeeded"


def test_other_live_process_cannot_take_ownership_or_fail_its_jobs(tmp_path):
    container = build_container(make_settings(tmp_path))
    item = container.item_service.create("user_a", {"name": "active process"})
    job = container.export_service.create("user_a", item.id, 1, "zip")
    attempted = _process("""
import json, sys
from pathlib import Path
from app.application.container import build_container
from tests.support import make_settings
try:
    build_container(make_settings(Path(sys.argv[1])))
except RuntimeError as exc:
    print(json.dumps({'refused': True, 'message': str(exc)}))
else:
    print(json.dumps({'refused': False}))
""", tmp_path)
    assert attempted["refused"] is True
    assert "多个 worker" in attempted["message"]
    assert container.export_service.get("user_a", job.id).status == "queued"
    container.export_service.run(job.id)
    assert container.export_service.get("user_a", job.id).status == "succeeded"


def test_same_process_containers_keep_live_jobs(tmp_path):
    first = build_container(make_settings(tmp_path))
    item = first.item_service.create("user_a", {"name": "same process"})
    job = first.export_service.create("user_a", item.id, 1, "zip")
    second = build_container(make_settings(tmp_path))
    assert second.job_runtime is first.job_runtime
    assert second.export_service.get("user_a", job.id).status == "queued"
    second.export_service.run(job.id)
    assert first.export_service.get("user_a", job.id).status == "succeeded"


@pytest.mark.parametrize("kind", ["extraction", "export"])
def test_concurrent_callbacks_claim_a_job_once(tmp_path, monkeypatch, kind):
    container = build_container(make_settings(tmp_path))
    item = container.item_service.create("user_a", {"name": "claim once"})
    file, item = container.upload_service.upload(
        "user_a", item.id, 1, "receipt", "receipt.png", png_bytes()
    )
    service = getattr(container, f"{kind}_service")
    job = service.create("user_a", item.id, item.revision, [file.id] if kind == "extraction" else "zip")
    entered, release = threading.Event(), threading.Event()
    calls = []
    if kind == "extraction":
        from app.application import extraction_service

        original = extraction_service.run_extraction
    else:
        original = service._build_zip

    def hold(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(timeout=5)
        return original(*args, **kwargs)

    if kind == "extraction":
        monkeypatch.setattr(extraction_service, "run_extraction", hold)
    else:
        monkeypatch.setattr(service, "_build_zip", hold)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(service.run, job.id)
        try:
            assert entered.wait(timeout=5)
            second = executor.submit(service.run, job.id)
            second.result(timeout=5)
            assert len(calls) == 1
        finally:
            release.set()
        first.result(timeout=5)
    assert service.get("user_a", job.id).status == "succeeded"


@pytest.mark.parametrize("damage", ["missing", "same_size_mutation", "truncated"])
def test_damaged_evidence_fails_export_and_can_be_retried(client, create_item, damage):
    container = client.app.state.container
    item = create_item(name="evidence integrity")
    content = png_bytes()
    file, item = container.upload_service.upload(
        "user_a", item["id"], 1, "receipt", "receipt.png", content
    )
    with container.db.read() as conn:
        row = container.files.get(conn, file.id, "user_a")
    path = container.storage.path(row["storage_key"])
    if damage == "missing":
        path.unlink()
    elif damage == "same_size_mutation":
        path.write_bytes(bytes([content[0] ^ 1]) + content[1:])
    else:
        path.write_bytes(content[:-1])
    job = container.export_service.create("user_a", item.id, item.revision, "zip")
    container.export_service.run(job.id)
    failed = container.export_service.get("user_a", job.id)
    assert failed.status == "failed"
    assert failed.error.code == "EXPORT_FAILED"
    assert "完整性" in failed.error.message
    assert str(path) not in failed.error.message
    assert failed.expires_at is None
    assert not (container.settings.exports_dir / f"{job.id}.zip").exists()
    response = client.get(f"/api/v1/exports/{job.id}/content")
    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": failed.error.code,
        "message": failed.error.message,
        "fieldErrors": {},
        "details": {},
    }
    assert response.json()["requestId"]

    path.write_bytes(content)
    fresh = container.export_service.create("user_a", item.id, item.revision, "zip")
    container.export_service.run(fresh.id)
    assert container.export_service.get("user_a", fresh.id).status == "succeeded"
    payload, _ = container.export_service.open_content("user_a", fresh.id)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        evidence_entries = [name for name in archive.namelist() if name.startswith("evidence/")]
        assert evidence_entries == [entry["zipPath"] for entry in manifest["files"]]
        for entry in manifest["files"]:
            actual = archive.read(entry["zipPath"])
            assert len(actual) == entry["sizeBytes"]
            assert hashlib.sha256(actual).hexdigest() == entry["sha256"]


def test_export_io_failure_does_not_disclose_exception_details(client, create_item, monkeypatch):
    container = client.app.state.container
    item = create_item(name="safe errors")
    _, item = container.upload_service.upload("user_a", item["id"], 1, "receipt", "receipt.png", png_bytes())
    secret = r"C:\private\13800138000\api-key-secret.png"

    def fail_read(*args):
        raise OSError(secret)

    monkeypatch.setattr(container.storage, "read", fail_read)
    job = container.export_service.create("user_a", item.id, item.revision, "zip")
    container.export_service.run(job.id)
    polled = client.get(f"/api/v1/exports/{job.id}")
    assert polled.status_code == 200
    assert polled.json()["data"]["status"] == "failed"
    assert polled.json()["data"]["error"]["message"] == "导出失败，请稍后重试"
    assert "13800138000" not in polled.text
    assert "api-key-secret" not in polled.text
    download = client.get(f"/api/v1/exports/{job.id}/content")
    assert download.status_code == 409
    assert download.json()["error"] == {
        **polled.json()["data"]["error"], "fieldErrors": {}, "details": {},
    }
    assert download.json()["requestId"]


@pytest.mark.parametrize("code", ["EXPORT_FAILED", "UNKNOWN_PROVIDER_ERROR"])
def test_download_redacts_legacy_failure_messages(client, create_item, code):
    container = client.app.state.container
    item = create_item(name="legacy failed export")
    job = container.export_service.create("user_a", item["id"], 1, "zip")
    container.export_service._mark(job.id, {
        "status": "failed",
        "error": json.dumps({"code": code, "message": r"C:\private\13800138000 api-key-secret"}),
    })
    response = client.get(f"/api/v1/exports/{job.id}/content")
    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": "EXPORT_FAILED", "message": "导出失败，请稍后重试",
        "fieldErrors": {}, "details": {},
    }
    assert response.json()["requestId"]
    assert "13800138000" not in response.text
    assert "api-key-secret" not in response.text
    assert "UNKNOWN_PROVIDER_ERROR" not in response.text


def test_extraction_failure_does_not_disclose_provider_details(client, create_item, monkeypatch):
    container = client.app.state.container
    item = create_item(name="safe extraction errors")
    file, item = container.upload_service.upload(
        "user_a", item["id"], 1, "receipt", "receipt.png", png_bytes()
    )

    def fail_extraction(*args, **kwargs):
        raise RuntimeError(r"C:\private\13800138000 api-key-secret full OCR text")

    monkeypatch.setattr("app.application.extraction_service.run_extraction", fail_extraction)
    job = container.extraction_service.create("user_a", item.id, item.revision, [file.id])
    container.extraction_service.run(job.id)
    polled = client.get(f"/api/v1/extractions/{job.id}")
    assert polled.status_code == 200
    data = polled.json()["data"]
    assert data["status"] == "failed"
    assert data["result"] is None
    assert data["error"] == {"code": "EXTRACTION_FAILED", "message": "提取失败，请稍后重试"}
    assert "13800138000" not in polled.text
    assert "api-key-secret" not in polled.text
    assert "full OCR text" not in polled.text
    assert container.item_service.get("user_a", item.id).revision == item.revision
