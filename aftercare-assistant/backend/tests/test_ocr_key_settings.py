"""Credential lifecycle uses only synthetic keys and isolated private dotenv files."""

from __future__ import annotations

from dataclasses import replace
import json
import os

import httpx
import pytest

from app.core.config import Settings
from tests.conftest import idem
from tests.session_support import TEST_SESSION_SECRET, signed_session
from tests.support import ASGIClient, png_bytes

_PATH = "/api/v1/settings/ocr-key"
_HEADERS = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:5173"}
_KEY = "synthetic-credential-for-local-tests"
_NEXT_KEY = "synthetic-replacement-for-local-tests"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("BUYCARE_"):
            monkeypatch.delenv(name)

    def forbidden(*args, **kwargs):
        pytest.fail("Credential settings must not make real provider requests")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)


@pytest.fixture
def environment_file(tmp_path):
    path = tmp_path / "中文 配置" / ".env"
    path.parent.mkdir()
    data = ("# synthetic configuration; preserve other settings\r\n"
            f"BUYCARE_ROOT_DIR='{(tmp_path / 'data').as_posix()}'\r\n"
            "BUYCARE_OCR_PROVIDER=deepseek_vision\r\n"
            "BUYCARE_EXTRACTION_PROVIDER=deepseek\r\n"
            "BUYCARE_DEV_USER_ID=user_a\r\n"
            "UNRELATED_CONFIGURATION='保留 原值'\r\n")
    path.write_bytes(data.encode("utf-8"))
    return path


def _client(path):
    return ASGIClient.from_settings(Settings.from_env(path))


def _request(client, method, *, key=None, headers=None, content=None):
    options = {"headers": _HEADERS if headers is None else headers}
    if key is not None:
        options["json"] = {"apiKey": key}
    if content is not None:
        options["content"] = content
        options["content_type"] = "application/json"
    return client.request(method, _PATH, **options)


def _status(response, expected):
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"configured": expected}
    assert response.json()["requestId"] == response.headers["x-request-id"]
    assert response.headers["cache-control"] == "no-store"


def test_save_refresh_reload_delete_and_reload_do_not_resurrect_key(environment_file):
    original = environment_file.read_bytes()
    client = _client(environment_file)
    _status(_request(client, "GET"), False)
    _status(_request(client, "PUT", key="  " + _KEY + "  "), True)
    assert _KEY.encode() in environment_file.read_bytes()
    assert original in environment_file.read_bytes()
    assert "BUYCARE_DEEPSEEK_API_KEY" not in os.environ
    runtime = client.app.state.container.extraction_service
    assert runtime._ocr._api_key == _KEY and runtime._extractor._api_key == _KEY
    assert client.app.state.container.settings.deepseek_api_key is None
    _status(_request(client, "GET"), True)
    restarted = _client(environment_file)
    _status(_request(restarted, "GET"), True)
    assert restarted.app.state.container.extraction_service._settings.deepseek_api_key == _KEY
    _status(_request(restarted, "DELETE"), False)
    runtime = restarted.app.state.container.extraction_service
    assert runtime._settings.deepseek_api_key is None
    assert runtime._ocr is None and runtime._extractor is None
    assert _KEY.encode() not in environment_file.read_bytes()
    assert environment_file.read_bytes() == original
    _status(_request(_client(environment_file), "GET"), False)
    assert "BUYCARE_DEEPSEEK_API_KEY" not in os.environ


def test_replace_and_delete_remove_every_duplicate_assignment(environment_file):
    with environment_file.open("a", encoding="utf-8", newline="") as target:
        target.write(f"BUYCARE_DEEPSEEK_API_KEY={_KEY}\n")
        target.write(f"export BUYCARE_DEEPSEEK_API_KEY='{_KEY}'\n")
        target.write("BUYCARE_DEEPSEEK_API_KEY='synthetic\nmultiline-old-key'\n")
    client = _client(environment_file)
    _status(_request(client, "PUT", key=_NEXT_KEY), True)
    text = environment_file.read_text(encoding="utf-8")
    assert text.count("BUYCARE_DEEPSEEK_API_KEY=") == 1
    assert _KEY not in text and "multiline-old-key" not in text
    _status(_request(client, "DELETE"), False)
    assert "BUYCARE_DEEPSEEK_API_KEY" not in environment_file.read_text(encoding="utf-8")
    assert "UNRELATED_CONFIGURATION='保留 原值'" in environment_file.read_text(encoding="utf-8")


def test_visible_punctuation_roundtrips_without_dotenv_injection(environment_file):
    key = "synthetic'quoted\\key\"$value#literal"
    client = _client(environment_file)
    _status(_request(client, "PUT", key=key), True)
    assert Settings.from_env(environment_file).deepseek_api_key == key
    _status(_request(client, "DELETE"), False)


def test_literal_interpolation_syntax_in_key_survives_reload(environment_file):
    key = "synthetic-${THIS_SYNTHETIC_VARIABLE_IS_ABSENT_20261015}-key"
    client = _client(environment_file)
    _status(_request(client, "PUT", key=key), True)
    reloaded = Settings.from_env(environment_file)
    assert reloaded.deepseek_api_key == key
    restarted = ASGIClient.from_settings(reloaded)
    _status(_request(restarted, "GET"), True)
    assert restarted.app.state.container.extraction_service._ocr._api_key == key
    _status(_request(restarted, "DELETE"), False)
    assert Settings.from_env(environment_file).deepseek_api_key is None


@pytest.mark.parametrize("key", ["", "short", "x" * 513, "synthetic key", "synthetic\nkey", "密钥-synthetic", None, 123])
def test_invalid_keys_are_rejected_without_persistence_or_echo(environment_file, key, caplog):
    original = environment_file.read_bytes()
    client = _client(environment_file)
    response = client.request("PUT", _PATH, headers=_HEADERS, json={"apiKey": key})
    assert response.status_code == 422
    assert environment_file.read_bytes() == original
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert not caplog.records
    _status(_request(client, "GET"), False)


@pytest.mark.parametrize("origin", [None, "null", "https://evil.invalid", "http://127.0.0.1:5173.evil.invalid"])
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_writes_require_trusted_origin_even_when_global_enforcement_is_off(environment_file, origin, method):
    original = environment_file.read_bytes()
    headers = {"Host": "127.0.0.1:8000"}
    if origin is not None:
        headers["Origin"] = origin
    response = _request(_client(environment_file), method, key=_KEY if method == "PUT" else None, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert environment_file.read_bytes() == original


def test_status_read_without_origin_is_safe_and_remote_clients_are_denied(environment_file):
    client = _client(environment_file)
    _status(_request(client, "GET", headers={"Host": "localhost:8000"}), False)
    original = client.app

    async def remote(scope, receive, send):
        scope["client"] = ("192.0.2.10", 12345)
        await original(scope, receive, send)
    client.app = remote
    assert _request(client, "GET").status_code == 403
    assert _request(client, "PUT", key=_KEY).status_code == 403


def test_rebinding_host_and_production_signed_user_cannot_manage_instance_key(environment_file):
    client = _client(environment_file)
    assert _request(client, "PUT", key=_KEY, headers={**_HEADERS, "Host": "evil.invalid"}).status_code == 403
    config = replace(Settings.from_env(environment_file), dev_user_id=None, session_secret=TEST_SESSION_SECRET)
    production = ASGIClient.from_settings(config)
    for method in ("GET", "PUT", "DELETE"):
        options = {"headers": _HEADERS, "cookies": signed_session("user_a")}
        if method == "PUT":
            options["json"] = {"apiKey": _KEY}
        assert production.request(method, _PATH, **options).status_code == 403


def test_malformed_host_is_denied_without_exposing_internal_error(environment_file):
    client = _client(environment_file)
    response = _request(client, "PUT", key=_KEY, headers={**_HEADERS, "Host": "[invalid"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    _status(_request(client, "GET"), False)


@pytest.mark.parametrize("external", ["", _KEY])
def test_external_environment_conflict_never_claims_successful_deletion(environment_file, monkeypatch, external):
    original = environment_file.read_bytes()
    monkeypatch.setenv("BUYCARE_DEEPSEEK_API_KEY", external)
    client = _client(environment_file)
    _status(_request(client, "GET"), bool(external))
    for method in ("PUT", "DELETE"):
        response = _request(client, method, key=_NEXT_KEY if method == "PUT" else None)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "KEY_MANAGED_EXTERNALLY"
    assert environment_file.read_bytes() == original
    assert os.environ["BUYCARE_DEEPSEEK_API_KEY"] == external


def test_write_failure_does_not_replace_file_or_runtime_and_does_not_leak(environment_file, monkeypatch, caplog):
    client = _client(environment_file)
    _status(_request(client, "PUT", key=_KEY), True)
    original = environment_file.read_bytes()
    runtime = client.app.state.container.extraction_service
    previous = runtime._ocr

    def failure(*args):
        raise OSError(_NEXT_KEY + " C:/synthetic/private/key-path")
    with monkeypatch.context() as patch:
        patch.setattr("app.integrations.credential_store.os.replace", failure)
        response = _request(client, "PUT", key=_NEXT_KEY)
    assert response.status_code == 500
    assert _NEXT_KEY not in response.text + caplog.text
    assert "synthetic/private" not in response.text + caplog.text
    assert environment_file.read_bytes() == original
    assert runtime._ocr is previous and runtime._settings.deepseek_api_key == _KEY
    assert not list(environment_file.parent.glob(".env.ocr-key-*.tmp"))


def test_delete_removes_component_owned_interrupted_write_copies(environment_file):
    client = _client(environment_file)
    _status(_request(client, "PUT", key=_KEY), True)
    stale = environment_file.parent / ".env.ocr-key-synthetic-interrupted.tmp"
    stale.write_text("BUYCARE_DEEPSEEK_API_KEY='" + _KEY + "'\n", encoding="utf-8")
    unrelated = environment_file.parent / "unrelated-user-note.txt"
    unrelated.write_text("preserve this synthetic note", encoding="utf-8")
    _status(_request(client, "DELETE"), False)
    assert not stale.exists()
    assert unrelated.read_text(encoding="utf-8") == "preserve this synthetic note"
    assert _KEY not in environment_file.read_text(encoding="utf-8")


@pytest.mark.parametrize("declared", [False, True])
def test_key_body_is_bounded_before_parsing(environment_file, declared):
    client = _client(environment_file)
    headers = dict(_HEADERS)
    body = json.dumps({"apiKey": "x" * 4096}).encode()
    if declared:
        headers["Content-Length"] = str(len(body))
    response = _request(client, "PUT", headers=headers, content=body)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
    assert response.json()["requestId"] == response.headers["x-request-id"]
    assert "x" * 100 not in response.text


def test_delete_disables_new_and_queued_real_jobs_without_item_pollution(environment_file, monkeypatch):
    from buycare.adapters.ocr.fake import FakeOcrProvider
    from buycare.adapters.llm.fake import FakeExtractionProvider
    calls = []

    class RecordingOcr(FakeOcrProvider):
        def recognize(self, *args):
            calls.append("synthetic-ocr")
            return super().recognize(*args)
    monkeypatch.setattr("app.application.credential_service.build_ocr_provider", lambda settings: RecordingOcr())
    monkeypatch.setattr("app.application.credential_service.build_extraction_provider", lambda settings: FakeExtractionProvider())
    client = _client(environment_file)
    _status(_request(client, "PUT", key=_KEY), True)
    item = client.post("/api/v1/items", headers=idem(), json={"name": "保留用户名称"}).json()["data"]
    uploaded = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(),
                           files={"file": ("synthetic.png", png_bytes(), "image/png")},
                           data={"kind": "receipt", "expectedRevision": "1"}).json()["data"]
    before = uploaded["item"]
    runtime = client.app.state.container.extraction_service
    completed = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                            json={"expectedRevision": before["revision"], "fileIds": [uploaded["file"]["id"]]})
    assert completed.status_code == 202 and calls == ["synthetic-ocr"]
    queued = runtime.create("user_a", item["id"], before["revision"], [uploaded["file"]["id"]])
    _status(_request(client, "DELETE"), False)
    runtime.run(queued.id)
    assert runtime.get("user_a", queued.id).status == "failed"
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                           json={"expectedRevision": before["revision"], "fileIds": [uploaded["file"]["id"]]})
    assert response.status_code == 503 and calls == ["synthetic-ocr"]
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == before


def test_new_openapi_credential_request_is_write_only_and_response_is_status_only(environment_file):
    spec = _client(environment_file).app.openapi()
    assert set(spec["paths"]["/api/v1/settings/ocr-key"]) == {"get", "put", "delete"}
    field = spec["components"]["schemas"]["OcrKeyRequest"]["properties"]["apiKey"]
    assert field["writeOnly"] is True and field["format"] == "password"
    assert field["minLength"] == 8 and field["maxLength"] == 512
    assert set(spec["components"]["schemas"]["OcrKeyStatus"]["properties"]) == {"configured"}
