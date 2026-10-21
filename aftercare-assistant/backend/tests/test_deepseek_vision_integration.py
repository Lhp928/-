"""DeepSeek vision HTTP integration using synthetic images and MockTransport only."""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import OpenAI

from app.core.config import Settings
from app.integrations.providers import build_ocr_provider, providers_configured
from tests.conftest import idem
from tests.support import make_settings, png_bytes

_KEY = "synthetic-vision-integration-key-not-a-real-secret"


@pytest.fixture(autouse=True)
def forbid_real_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("integration tests must never invoke a real HTTP transport")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)


def _completion(content):
    return {"id": "synthetic-response", "object": "chat.completion", "created": 1,
            "model": "deepseek-flash", "choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": content}}]}


def _vision_response(content):
    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(_completion(content)).encode("utf-8")))


def _upload(client, item, content):
    response = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(),
                           files={"file": ("合成凭证.png", content, "image/png")},
                           data={"kind": "receipt", "expectedRevision": str(item["revision"])})
    assert response.status_code == 201
    return response.json()["data"]


def _vision_client(client_factory, monkeypatch, handler):
    # Isolate the OCR module's transport binding, leaving SDK HTTPX type checks intact.
    real_client = httpx.Client
    transport = httpx.MockTransport(handler)
    extraction_client = OpenAI(api_key=_KEY, base_url="https://api.deepseek.com",
                               max_retries=0, http_client=real_client(transport=transport))
    from buycare.adapters.ocr import deepseek_vision
    def mock_client(**kwargs):
        return real_client(transport=transport, **kwargs)
    monkeypatch.setattr(deepseek_vision, "httpx", SimpleNamespace(Client=mock_client, TimeoutException=httpx.TimeoutException))
    client = client_factory(ocr_provider="deepseek_vision", extraction_provider="deepseek",
                            deepseek_api_key=_KEY, ocr_model="deepseek-flash")
    container = client.app.state.container
    assert container.extraction_service._ocr is not None
    assert container.extraction_service._extractor is not None
    container.extraction_service._extractor._client = extraction_client
    return client, extraction_client


def test_default_settings_choose_api_vision_without_reading_personal_env(monkeypatch, tmp_path):
    monkeypatch.setattr("app.core.config._env", lambda name: None)
    settings = Settings.from_env(tmp_path / "absent.env")
    assert settings.ocr_provider == "deepseek_vision"
    assert settings.ocr_model == "deepseek-flash" and settings.ocr_timeout == 30.0
    assert settings.extraction_provider == "deepseek" and settings.deepseek_model == "deepseek-flash"
    assert settings.deepseek_api_key is None
    assert not providers_configured(settings)


def test_vision_environment_overrides_and_repr_hide_the_key(monkeypatch, tmp_path):
    values = {"OCR_PROVIDER": "deepseek_vision", "OCR_MODEL": "deepseek-flash",
              "OCR_TIMEOUT": "7.5", "DEEPSEEK_API_KEY": _KEY, "DEEPSEEK_MODEL": "deepseek-flash",
              "DEEPSEEK_BASE_URL": "https://api.deepseek.com/v1", "ROOT_DIR": str(tmp_path)}
    for name, value in values.items():
        monkeypatch.setenv("BUYCARE_" + name, value)
    settings = Settings.from_env(tmp_path / "absent.env")
    assert settings.ocr_timeout == 7.5 and settings.ocr_model == "deepseek-flash"
    assert settings.deepseek_api_key == _KEY and settings.deepseek_base_url == values["DEEPSEEK_BASE_URL"]
    assert _KEY not in repr(settings)
    assert providers_configured(settings)


def test_vision_settings_load_a_synthetic_env_file(monkeypatch, tmp_path):
    values = {"OCR_PROVIDER": "deepseek_vision", "EXTRACTION_PROVIDER": "deepseek",
              "OCR_MODEL": "deepseek-flash", "OCR_TIMEOUT": "4.5", "DEEPSEEK_API_KEY": _KEY,
              "DEEPSEEK_MODEL": "deepseek-flash"}
    for name in values:
        # Register an undo even when the variable was originally absent;
        # load_dotenv writes directly to os.environ rather than monkeypatch.
        monkeypatch.setenv("BUYCARE_" + name, "synthetic-placeholder")
        monkeypatch.delenv("BUYCARE_" + name)
    path = tmp_path / "synthetic.env"
    path.write_text("\n".join("BUYCARE_" + name + "=" + value for name, value in values.items()), encoding="utf-8")
    settings = Settings.from_env(path)
    assert settings.ocr_provider == "deepseek_vision" and settings.ocr_timeout == 4.5
    assert settings.extraction_provider == "deepseek" and settings.deepseek_model == "deepseek-flash"
    assert settings.deepseek_api_key == _KEY and _KEY not in repr(settings)


def test_vision_factory_passes_shared_credentials_and_limits(monkeypatch, tmp_path):
    from buycare.adapters.ocr import deepseek_vision
    received = []
    sentinel = SimpleNamespace()
    def provider(**kwargs):
        received.append(kwargs)
        return sentinel
    monkeypatch.setattr(deepseek_vision, "DeepSeekVisionOcrProvider", provider)
    settings = make_settings(tmp_path, ocr_provider="deepseek_vision", deepseek_api_key=_KEY,
                             deepseek_base_url="https://api.deepseek.com/v1", ocr_timeout=7.5,
                             max_image_bytes=2048, max_image_pixels=1024)
    assert build_ocr_provider(settings) is sentinel
    assert received == [{"api_key": _KEY, "base_url": settings.deepseek_base_url,
                         "model": "deepseek-flash", "timeout": 7.5,
                         "max_image_bytes": 2048, "max_image_pixels": 1024}]


@pytest.mark.parametrize("key", [None, "", "   "])
@pytest.mark.parametrize("extractor", ["deepseek", "fake"])
def test_missing_vision_key_returns_503_without_job_or_fake_fallback(client_factory, key, extractor):
    client = client_factory(ocr_provider="deepseek_vision", extraction_provider=extractor, deepseek_api_key=key)
    container = client.app.state.container
    assert container.extraction_service._ocr is None
    item = client.post("/api/v1/items", headers=idem(), json={"name": "未识别档案"}).json()["data"]
    uploaded = _upload(client, item, png_bytes())
    item = uploaded["item"]
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                           json={"expectedRevision": item["revision"], "fileIds": [uploaded["file"]["id"]]})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == item
    with container.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM extraction_jobs").fetchone()[0] == 0


def test_vision_two_images_keep_sources_and_never_update_item(client_factory, monkeypatch):
    images = [png_bytes(12, 15), png_bytes(25, 20)]
    lines = [["商品名称：合成台灯"], ["商家：合成商家B", "实付金额：23.40"]]
    vision_requests = []; extraction_requests = []
    def handler(request):
        assert request.url.path == "/chat/completions"
        payload = json.loads(request.content)
        assert payload["model"] == "deepseek-flash"
        assert payload["thinking"] == {"type": "disabled"}
        content = payload["messages"][-1]["content"]
        if isinstance(content, list):
            image = next(part for part in content if part["type"] == "image_url")
            prefix, encoded = image["image_url"]["url"].split(",", 1)
            assert prefix == "data:image/png;base64"
            data = base64.b64decode(encoded, validate=True)
            assert data in images
            vision_requests.append(data)
            return _vision_response(json.dumps({"lines": lines[images.index(data)]}, ensure_ascii=False))
        extraction_requests.append(payload)
        blocks = json.loads(content)["text_blocks"]
        fields = []
        for name, marker, value in [("product_name", "商品名称", "合成台灯"),
                                    ("merchant", "商家", "合成商家B"), ("amount", "实付金额", "23.40")]:
            block = next(block for block in blocks if marker in block["text"])
            fields.append({"name": name, "status": "PENDING", "value": value,
                           "source_evidence_id": block["evidence_id"],
                           "source_block_id": block["text_block_id"], "quote": block["text"]})
        return httpx.Response(200, json=_completion(json.dumps({"fields": fields}, ensure_ascii=False)))
    client, sdk = _vision_client(client_factory, monkeypatch, handler)
    try:
        item = client.post("/api/v1/items", headers=idem(), json={"name": "用户原名称", "priceInCents": 99}).json()["data"]
        first = _upload(client, item, images[0])
        second = _upload(client, first["item"], images[1])
        before = second["item"]
        job = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                          json={"expectedRevision": before["revision"], "fileIds": [first["file"]["id"], second["file"]["id"]]}).json()["data"]
        polled = client.get(f"/api/v1/extractions/{job['id']}").json()["data"]
        assert polled["status"] == "succeeded", {"error": polled["error"], "ocr_requests": len(vision_requests), "extraction_requests": len(extraction_requests)}
        fields = polled["result"]["fields"]
        assert fields["name"]["value"] == "合成台灯"
        assert fields["priceInCents"]["value"] == 2340
        assert fields["name"]["evidence"][0]["fileId"] == first["file"]["id"]
        assert fields["merchant"]["evidence"][0]["fileId"] == second["file"]["id"]
        assert len(vision_requests) == 2 and len(extraction_requests) == 1
        assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == before
    finally:
        sdk.close()


@pytest.mark.parametrize("scenario", ["invalid_json", "invalid_lines", "timeout", "provider_error"])
def test_vision_failure_is_a_failed_job_without_item_pollution(client_factory, monkeypatch, scenario):
    calls = []
    def handler(request):
        payload = json.loads(request.content)
        assert isinstance(payload["messages"][-1]["content"], list), "extraction must not run after OCR failure"
        calls.append(request.url.path)
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        if scenario == "provider_error":
            return httpx.Response(500, stream=httpx.ByteStream(b'{"error":{"message":"synthetic private provider text"}}'))
        content = "not-json" if scenario == "invalid_json" else json.dumps({"lines": [123]})
        return _vision_response(content)
    client, sdk = _vision_client(client_factory, monkeypatch, handler)
    try:
        item = client.post("/api/v1/items", headers=idem(), json={"name": "保留用户输入"}).json()["data"]
        uploaded = _upload(client, item, png_bytes())
        before = uploaded["item"]
        job_response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                                   json={"expectedRevision": before["revision"], "fileIds": [uploaded["file"]["id"]]})
        assert job_response.status_code == 202
        job = client.get(f"/api/v1/extractions/{job_response.json()['data']['id']}").json()["data"]
        assert job["status"] == "failed" and job["result"] is None
        assert job["error"]["code"] == "EXTRACTION_FAILED"
        assert "private provider text" not in job["error"]["message"] and _KEY not in job["error"]["message"]
        assert calls and client.get(f"/api/v1/items/{item['id']}").json()["data"] == before
    finally:
        sdk.close()


@pytest.mark.parametrize("alias", ["price", "purchase_date", "productName"])
def test_uncontracted_model_field_still_fails_without_changing_item(client_factory, monkeypatch, alias):
    calls = []

    def handler(request):
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload["thinking"] == {"type": "disabled"}
        content = payload["messages"][-1]["content"]
        if isinstance(content, list):
            return _vision_response(json.dumps({"lines": ["商品：合成台灯；实付：23.40"]}))
        block = json.loads(content)["text_blocks"][0]
        result = {"fields": [{
            "name": alias, "status": "PENDING", "value": "23.40",
            "source_evidence_id": block["evidence_id"],
            "source_block_id": block["text_block_id"], "quote": "23.40",
        }]}
        return httpx.Response(200, json=_completion(json.dumps(result)))

    client, sdk = _vision_client(client_factory, monkeypatch, handler)
    try:
        item = client.post("/api/v1/items", headers=idem(), json={"name": "保留人工原值"}).json()["data"]
        uploaded = _upload(client, item, png_bytes())
        before = uploaded["item"]
        response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                               json={"expectedRevision": before["revision"],
                                     "fileIds": [uploaded["file"]["id"]]})
        assert response.status_code == 202
        job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
        assert job["status"] == "failed" and job["result"] is None
        assert job["error"] == {"code": "EXTRACTION_FAILED", "message": "提取失败，请稍后重试"}
        assert len(calls) == 2
        assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == before
    finally:
        sdk.close()


@pytest.mark.parametrize("adopt_category", [True, False])
def test_vision_category_is_an_editable_candidate_until_explicit_confirmation(client_factory, monkeypatch, adopt_category):
    requests = []
    product = "合成智能手表X1"
    lines = ["商品名称：" + product, "实付金额：23.40"]

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert payload["thinking"] == {"type": "disabled"}
        content = payload["messages"][-1]["content"]
        if isinstance(content, list):
            return _vision_response(json.dumps({"lines": lines,
                "category": {"value": "数码", "quote": product}}, ensure_ascii=False))
        blocks = json.loads(content)["text_blocks"]
        # Classification metadata never becomes a fabricated OCR line or a
        # extra category fact sent to the strict text extractor.
        assert [block["text"] for block in blocks] == lines
        assert "category_hint" not in content
        fields = []
        for name, index, value in [("product_name", 0, product), ("amount", 1, "23.40")]:
            block = blocks[index]
            fields.append({"name": name, "status": "PENDING", "value": value,
                           "source_evidence_id": block["evidence_id"],
                           "source_block_id": block["text_block_id"], "quote": block["text"]})
        return httpx.Response(200, json=_completion(json.dumps({"fields": fields}, ensure_ascii=False)))

    client, sdk = _vision_client(client_factory, monkeypatch, handler)
    try:
        original = client.post("/api/v1/items", headers=idem(),
                               json={"name": "人工名称", "category": "家居", "priceInCents": 17}).json()["data"]
        uploaded = _upload(client, original, png_bytes())
        before = uploaded["item"]
        response = client.post(f"/api/v1/items/{original['id']}/extractions", headers=idem(),
                               json={"expectedRevision": before["revision"],
                                     "fileIds": [uploaded["file"]["id"]]})
        assert response.status_code == 202
        job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
        assert job["status"] == "succeeded"
        assert job["result"]["fields"]["category"] == {"value": "数码", "evidence": [
            {"fileId": uploaded["file"]["id"], "quote": product},
        ]}
        assert any("推断" in warning for warning in job["result"]["warnings"])
        assert len(requests) == 2
        assert client.get(f"/api/v1/items/{original['id']}").json()["data"] == before
        category = "数码" if adopt_category else "其他"
        fields = {name: before[name] for name in ["name", "model", "merchant", "priceInCents",
                                                  "purchaseDate", "quote", "duration", "deadline"]}
        fields["category"] = category
        confirmed = client.post(f"/api/v1/items/{original['id']}/confirm", headers=idem(), json={
            "expectedRevision": before["revision"], "fields": fields, "extractionJobId": job["id"],
            "usedSuggestionFields": ["category"] if adopt_category else [],
        })
        assert confirmed.status_code == 200
        saved = confirmed.json()["data"]
        assert saved["category"] == category and saved["status"] == "confirmed"
        assert saved["revision"] == before["revision"] + 1
        assert saved["name"] == before["name"] and saved["priceInCents"] == before["priceInCents"]
    finally:
        sdk.close()
