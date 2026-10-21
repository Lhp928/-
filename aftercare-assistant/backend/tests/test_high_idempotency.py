"""R03：业务提交、成功缓存和文件补偿必须作为一个可回滚操作。"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import sqlite3

import pytest

from app.core.errors import ApiError
from tests.conftest import idem
from tests.support import png_bytes


def _run(container, key, handler, path="/api/v1/items"):
    return container.idempotency.run(
        user_id="user_a", method="POST", path=path, key=key,
        request_hash="same-request", handler=handler,
    )


def _response(data, status=201):
    return status, {"data": data.model_dump(by_alias=True), "requestId": "req_high"}


def _fail_cache_once(container, monkeypatch):
    original = container.idempotency_records.mark_succeeded
    failures = [True]

    def mark(*args, **kwargs):
        result = original(*args, **kwargs)
        if failures:
            failures.pop()
            raise RuntimeError("injected success-cache failure")
        return result

    monkeypatch.setattr(container.idempotency_records, "mark_succeeded", mark)


def _upload(client, item, seed="upload"):
    response = client.post(
        f"/api/v1/items/{item['id']}/files", headers=idem(seed),
        files={"file": ("original.png", png_bytes(), "image/png")},
        data={"kind": "receipt", "expectedRevision": str(item["revision"])},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_create_and_success_cache_roll_back_together_then_same_key_retries(client, monkeypatch):
    container = client.app.state.container
    key = str(uuid.uuid4())
    _fail_cache_once(container, monkeypatch)

    def create():
        return _response(container.item_service.create("user_a", {"name": "atomic item"}))

    with pytest.raises(RuntimeError, match="success-cache"):
        _run(container, key, create)
    assert container.item_service.list("user_a")[1].all == 0
    with container.db.read() as conn:
        assert container.idempotency_records.get(conn, "user_a", "POST", "/api/v1/items", key) is None

    first = _run(container, key, create)
    replay = _run(container, key, lambda: pytest.fail("replay must not execute business"))
    assert replay == first
    assert container.item_service.list("user_a")[1].all == 1


def test_upload_cache_failure_removes_only_new_file_and_restores_item(client, create_item, monkeypatch):
    uploaded = _upload(client, create_item())
    item = uploaded["item"]
    container = client.app.state.container
    originals = list(container.storage.base_dir.rglob("*.png"))
    assert len(originals) == 1
    original_bytes = originals[0].read_bytes()
    _fail_cache_once(container, monkeypatch)
    key = str(uuid.uuid4())

    def upload():
        file, updated = container.upload_service.upload(
            "user_a", item["id"], item["revision"], "receipt", "new.png", png_bytes(),
        )
        return 201, {"data": {"file": file.model_dump(by_alias=True), "item": updated.model_dump(by_alias=True)}, "requestId": "req_high"}

    with pytest.raises(RuntimeError, match="success-cache"):
        _run(container, key, upload, f"/api/v1/items/{item['id']}/files")
    assert container.item_service.get("user_a", item["id"]).model_dump(by_alias=True) == item
    assert list(container.storage.base_dir.rglob("*.png")) == originals
    assert originals[0].read_bytes() == original_bytes

    status, body = _run(container, key, upload, f"/api/v1/items/{item['id']}/files")
    assert status == 201
    assert body["data"]["item"]["revision"] == item["revision"] + 1
    assert len(body["data"]["item"]["files"]) == 2
    assert len(body["data"]["item"]["events"]) == len(item["events"]) + 1


def test_confirm_cache_failure_restores_fields_status_revision_and_events(client, create_item, monkeypatch):
    item = create_item()
    container = client.app.state.container
    _fail_cache_once(container, monkeypatch)
    fields = {
        "name": "confirmed name", "model": "", "category": "未分类", "merchant": "",
        "price_in_cents": 0, "purchase_date": None, "quote": "", "duration": "", "deadline": None,
    }
    key = str(uuid.uuid4())
    path = f"/api/v1/items/{item['id']}/confirm"

    def confirm():
        return _response(container.confirm_service.confirm("user_a", item["id"], 1, fields, None, []), 200)

    with pytest.raises(RuntimeError, match="success-cache"):
        _run(container, key, confirm, path)
    assert container.item_service.get("user_a", item["id"]).model_dump(by_alias=True) == item
    _, body = _run(container, key, confirm, path)
    assert body["data"]["status"] == "confirmed"
    assert body["data"]["revision"] == 2
    assert len(body["data"]["events"]) == 1


@pytest.mark.parametrize("kind", ["extraction", "export"])
def test_job_and_cache_failure_leave_no_active_job(client, create_item, monkeypatch, kind):
    uploaded = _upload(client, create_item())
    item = uploaded["item"]
    container = client.app.state.container
    _fail_cache_once(container, monkeypatch)
    key = str(uuid.uuid4())
    service = container.extraction_service if kind == "extraction" else container.export_service
    repo = container.extractions if kind == "extraction" else container.exports
    path = f"/api/v1/items/{item['id']}/{kind}s"

    def create():
        argument = [uploaded["file"]["id"]] if kind == "extraction" else "zip"
        return _response(service.create("user_a", item["id"], item["revision"], argument), 202)

    with pytest.raises(RuntimeError, match="success-cache"):
        _run(container, key, create, path)
    with container.db.read() as conn:
        assert repo.find_active(conn, item["id"]) is None
    _, body = _run(container, key, create, path)
    service.run(body["data"]["id"])
    assert service.get("user_a", body["data"]["id"]).status == "succeeded"


def test_replay_after_lost_response_and_new_connection_does_not_create_again(client):
    from app.application.idempotency import IdempotencyGuard
    from app.repositories.database import Database
    from app.repositories.idempotency_repository import IdempotencyRepository

    container = client.app.state.container
    key = str(uuid.uuid4())
    first = _run(container, key, lambda: _response(container.item_service.create("user_a", {"name": "response lost"})))
    other = IdempotencyGuard(Database(container.db.path), IdempotencyRepository(), 86400)
    replay = other.run(
        user_id="user_a", method="POST", path="/api/v1/items", key=key,
        request_hash="same-request", handler=lambda: pytest.fail("committed response must replay"),
    )
    assert replay == first
    assert container.item_service.list("user_a")[1].all == 1


def test_concurrent_same_key_sees_reservation_without_waiting_for_business(client):
    container = client.app.state.container
    key = str(uuid.uuid4())
    entered = threading.Event()
    release = threading.Event()

    def create():
        entered.set()
        assert release.wait(5), "test must release business operation"
        return _response(container.item_service.create("user_a", {"name": "concurrent"}))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_run, container, key, create)
        assert entered.wait(5)
        try:
            duplicate = pool.submit(_run, container, key, lambda: pytest.fail("in-progress duplicate ran"))
            with pytest.raises(ApiError) as failure:
                duplicate.result(timeout=2)
            assert failure.value.code == "REQUEST_IN_PROGRESS"
        finally:
            release.set()
        first.result(timeout=5)
    assert container.item_service.list("user_a")[1].all == 1


def test_outer_commit_failure_rolls_back_business_and_releases_key(client, monkeypatch):
    container = client.app.state.container
    original = container.db._connect
    failure = [True]

    class CommitFails:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            if sql == "COMMIT" and failure and self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]:
                failure.pop()
                raise RuntimeError("injected outer commit failure")
            return self.conn.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    monkeypatch.setattr(container.db, "_connect", lambda: CommitFails(original()))
    key = str(uuid.uuid4())
    create = lambda: _response(container.item_service.create("user_a", {"name": "commit failure"}))
    with pytest.raises(RuntimeError, match="outer commit"):
        _run(container, key, create)
    assert container.item_service.list("user_a")[1].all == 0
    _run(container, key, create)
    assert container.item_service.list("user_a")[1].all == 1


def test_nested_failure_rolls_back_savepoint_without_committing_outer_work(client):
    db = client.app.state.container.db
    with db.transaction() as conn:
        conn.execute("CREATE TABLE nested_regression (value TEXT)")
        conn.execute("INSERT INTO nested_regression VALUES ('outer')")
        with pytest.raises(RuntimeError):
            with db.transaction() as nested:
                assert nested is conn
                nested.execute("INSERT INTO nested_regression VALUES ('inner')")
                raise RuntimeError("inner failure")
        with db.read() as reading:
            assert reading is conn
            assert [r[0] for r in reading.execute("SELECT value FROM nested_regression")] == ["outer"]
    with db.read() as conn:
        assert [r[0] for r in conn.execute("SELECT value FROM nested_regression")] == ["outer"]


def test_partial_file_save_failure_cleans_file_and_allows_same_key_retry(client, create_item, monkeypatch):
    item = create_item()
    container = client.app.state.container
    original = container.storage.save
    failure = [True]

    def save(data, storage_key):
        if failure:
            failure.pop()
            original(data[:len(data) // 2], storage_key)
            raise OSError("injected partial write")
        original(data, storage_key)

    monkeypatch.setattr(container.storage, "save", save)
    key = str(uuid.uuid4())

    def upload():
        _, updated = container.upload_service.upload("user_a", item["id"], 1, "receipt", "new.png", png_bytes())
        return _response(updated)

    with pytest.raises(OSError, match="partial write"):
        _run(container, key, upload)
    assert list(container.storage.base_dir.rglob("*.png")) == []
    assert container.item_service.get("user_a", item["id"]).model_dump(by_alias=True) == item
    _run(container, key, upload)
    assert len(list(container.storage.base_dir.rglob("*.png"))) == 1


def test_success_body_serialization_failure_rolls_back_business(client):
    container = client.app.state.container
    key = str(uuid.uuid4())

    def create():
        item = container.item_service.create("user_a", {"name": "serialization"})
        return 201, {"data": item.model_dump(), "invalid": object()}

    with pytest.raises(TypeError):
        _run(container, key, create)
    assert container.item_service.list("user_a")[1].all == 0
    _run(container, key, lambda: _response(container.item_service.create("user_a", {"name": "serialization"})))
    assert container.item_service.list("user_a")[1].all == 1


@pytest.mark.parametrize("release_while_processing", [False, True])
def test_expired_attempt_cleanup_cannot_delete_replacement(client, monkeypatch, release_while_processing):
    from app.application import idempotency

    container = client.app.state.container
    guard = container.idempotency
    guard._ttl = 2
    clock = [idempotency.utc_now()]
    monkeypatch.setattr(idempotency, "utc_now", lambda: clock[0])
    _fail_cache_once(container, monkeypatch)
    key = str(uuid.uuid4())
    original_release = guard._release
    replacement = []

    def release_old(user, method, path, request_key, old_token):
        clock[0] += timedelta(seconds=3)

        def create_replacement():
            if release_while_processing:
                original_release(user, method, path, request_key, old_token)
                with container.db.read() as conn:
                    current = container.idempotency_records.get(conn, user, method, path, request_key)
                    assert current is not None and current["attempt_token"] != old_token
            return _response(container.item_service.create("user_a", {"name": "replacement"}))

        replacement.append(_run(container, key, create_replacement))
        if not release_while_processing:
            original_release(user, method, path, request_key, old_token)

    monkeypatch.setattr(guard, "_release", release_old)
    with pytest.raises(RuntimeError, match="success-cache"):
        _run(container, key, lambda: _response(container.item_service.create("user_a", {"name": "old attempt"})))
    replay = _run(container, key, lambda: pytest.fail("replacement cache was lost"))
    assert replay == replacement[0]
    assert container.item_service.list("user_a")[1].all == 1


def test_legacy_database_migration_preserves_unknown_attempt_and_refuses_reexecution(tmp_path):
    from app.application.idempotency import IdempotencyGuard
    from app.repositories.database import Database
    from app.repositories.idempotency_repository import IdempotencyRepository

    path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(path)
    sql = Path(__file__).resolve().parents[1] / "app" / "migrations" / "0001_init.sql"
    conn.executescript(sql.read_text(encoding="utf-8"))
    key = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO idempotency_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("user_a", "POST", "/api/v1/items", key, "same-request", "in_progress", None, None,
         "2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z"),
    )
    conn.commit()
    conn.close()
    db = Database(path)
    db.initialize()
    db.initialize()  # migration is repeatable without dropping records
    repo = IdempotencyRepository()
    guard = IdempotencyGuard(db, repo, 86400)
    with pytest.raises(ApiError) as failure:
        guard.run(
            user_id="user_a", method="POST", path="/api/v1/items", key=key,
            request_hash="same-request", handler=lambda: pytest.fail("legacy business may already be committed"),
        )
    assert failure.value.code == "REQUEST_IN_PROGRESS"
    assert "旧版本" in failure.value.message
    with db.read() as conn:
        assert repo.get(conn, "user_a", "POST", "/api/v1/items", key)["attempt_token"] is None


def test_concurrent_containers_apply_internal_migration_once(tmp_path):
    from app.repositories.database import Database

    path = tmp_path / "parallel-upgrade.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    sql = Path(__file__).resolve().parents[1] / "app" / "migrations" / "0001_init.sql"
    conn.executescript(sql.read_text(encoding="utf-8"))
    conn.close()
    start = threading.Barrier(2)

    def initialize():
        database = Database(path)
        start.wait(timeout=5)
        database.initialize()
        return database

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(initialize) for _ in range(2)]
        databases = [future.result(timeout=10) for future in futures]
    for database in databases:
        with database.read() as conn:
            columns = [row["name"] for row in conn.execute("PRAGMA table_info(idempotency_records)")]
            assert columns.count("attempt_token") == 1
