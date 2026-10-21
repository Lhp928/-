"""Execute real core/adapters and HTTP candidate mapping, without remote calls."""

from __future__ import annotations

from pathlib import Path
from decimal import localcontext
from types import SimpleNamespace
import json

import pytest

from app.integrations.extraction_pipeline import run_extraction
from app.schemas.extraction import ExtractionResultOut
from buycare.adapters.llm.deepseek import DeepSeekExtractionProvider
from buycare.adapters.llm.fake import FakeExtractionProvider
from buycare.adapters.ocr.fake import FakeOcrProvider
from buycare.modules.extraction.domain import TextBlock
from tests.conftest import idem
from tests.support import png_bytes


def _block(text: str, block_id: str = "b1") -> TextBlock:
    return TextBlock("", block_id, text, (0, 0, 100, 20), 0.99, 100, 100, "test")


def _fields(text: str, *, field: str = "product_name", value=None, quote=None, evidence_id="file_0"):
    # The actual DeepSeek adapter parses a structured provider response, then
    # the actual core service verifies it against OCR before HTTP mapping.
    content = json.dumps({"fields": [{
        "name": field, "status": "PENDING", "value": text if value is None else value,
        "source_evidence_id": evidence_id, "source_block_id": "b1",
        "quote": text if quote is None else quote,
    }]}, ensure_ascii=True)
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: response)))
    config = SimpleNamespace(
        deepseek_api_key="synthetic-test-key", deepseek_model="synthetic-model",
        deepseek_base_url="https://example.invalid", deepseek_timeout=1, deepseek_max_retries=0,
    )
    provider = DeepSeekExtractionProvider(config)
    provider._client = client
    return provider


def _run(ocr=None, extractor=None, count=1):
    result = run_extraction(
        "item_test", [(f"file_{index}", Path(f"image_{index}.png")) for index in range(count)],
        ocr or FakeOcrProvider(), extractor or FakeExtractionProvider(),
    )
    ExtractionResultOut.model_validate(result)
    return result


@pytest.mark.parametrize("count", [1, 2, 5])
def test_default_fake_providers_keep_verified_candidates_for_multiple_files(count):
    result = _run(count=count)
    for name in ("name", "merchant", "priceInCents", "purchaseDate", "duration"):
        candidate = result["fields"][name]
        assert candidate["value"] is not None
        assert candidate["evidence"]
        assert candidate["evidence"][0]["fileId"] == "file_0"
    assert result["fields"]["priceInCents"]["value"] == 129900
    assert not any("来源引用无法核验" in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote", [" ", "\t\n", "\u3000 \t"])
def test_model_whitespace_reference_is_demoted_to_unknown(quote):
    result = _run(extractor=_fields("fabricated name", quote=quote))
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    assert result["warnings"] == ["商品名称缺少原文依据，请对照原图手动填写"]


@pytest.mark.parametrize("quote", ["\ufeff", "\ufeff \t\ufeff \u3000", "\n\ufeff\t \ufeff \r"])
def test_model_bom_only_reference_cannot_substantiate_a_candidate(quote):
    result = _run(
        ocr=FakeOcrProvider(blocks=[_block("actual name\ufeff")]),
        extractor=_fields("fabricated name", quote=quote),
    )
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    assert result["warnings"] == ["商品名称缺少原文依据，请对照原图手动填写"]


@pytest.mark.parametrize("edge", ["\ufeff \t\ufeff\u3000", "\n\ufeff \ufeff \r"])
def test_valid_reference_with_arbitrary_mixed_bom_edges_is_trimmed(edge):
    result = _run(
        ocr=FakeOcrProvider(blocks=[_block("actual name")]),
        extractor=_fields("actual name", quote=edge + "actual name" + edge),
    )
    assert result["fields"]["name"] == {
        "value": "actual name", "evidence": [{"fileId": "file_0", "quote": "actual name"}],
    }
    assert result["warnings"] == []


@pytest.mark.parametrize("field,api_field", [
    ("product_name", "name"), ("merchant", "merchant"), ("merchant_commitment", "quote"),
])
@pytest.mark.parametrize("value", ["\ufeff", " \ufeff\t\ufeff \u3000"])
def test_bom_only_model_text_is_unknown_even_with_nonempty_valid_reference(field, api_field, value):
    result = _run(
        ocr=FakeOcrProvider(blocks=[_block("valid original reference")]),
        extractor=_fields("valid original reference", field=field, value=value),
    )
    assert result["fields"][api_field] == {"value": None, "evidence": []}
    label = {"name": "商品名称", "merchant": "商家", "quote": "售后承诺"}[api_field]
    assert result["warnings"] == [f"未能确认{label}，请对照原图手动填写"]


@pytest.mark.parametrize("field,api_field", [
    ("product_name", "name"), ("merchant", "merchant"), ("merchant_commitment", "quote"),
])
@pytest.mark.parametrize("edge", ["\ufeff \t\ufeff\u3000", "\n\ufeff \ufeff \r"])
def test_valid_model_text_with_mixed_bom_edges_remains_usable(field, api_field, edge):
    value = edge + "valid text" + edge
    result = _run(
        ocr=FakeOcrProvider(blocks=[_block("valid text")]),
        extractor=_fields("valid text", field=field, value=value, quote=value),
    )
    assert result["fields"][api_field] == {
        "value": "valid text", "evidence": [{"fileId": "file_0", "quote": "valid text"}],
    }
    assert result["warnings"] == (["请对照原图补充其他退货、价保承诺及适用条件"]
                                   if field == "merchant_commitment" else [])


@pytest.mark.parametrize("length,accepted", [(30, True), (31, False)])
def test_name_limits_use_utf16_units(length, accepted):
    text = "😀" * length
    result = _run(ocr=FakeOcrProvider(blocks=[_block("商品名称：" + text)]))
    assert result["fields"]["name"]["value"] == (text if accepted else None)
    if not accepted:
        assert result["fields"]["name"]["evidence"] == []
        assert result["warnings"] == ["未能确认商品名称，请对照原图手动填写"]


@pytest.mark.parametrize("amount,expected", [("0.00", 0), ("0.01", 1), ("0.29", 29), ("999999.99", 99999999), ("0.001", None), ("1000000.00", None)])
def test_real_fake_provider_amounts_preserve_zero_and_exact_cents(amount, expected):
    result = _run(ocr=FakeOcrProvider(blocks=[_block("实付金额：￥" + amount)]))
    candidate = result["fields"]["priceInCents"]
    assert candidate["value"] == expected
    assert bool(candidate["evidence"]) == (expected is not None)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), True, -1])
def test_invalid_model_amounts_become_unknown_without_breaking_result(value):
    result = _run(extractor=_fields("1299.00", field="amount", value=value))
    assert result["fields"]["priceInCents"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("amount,expected", [
    ("0.29000000000000000000000000000001", None),
    ("1e-10000000", None),
    ("1e10000000", None),
    ("0.29000000000000000000000000000000", 29),
])
@pytest.mark.parametrize("precision", [2, 28])
def test_model_amount_precision_does_not_depend_on_decimal_context(amount, expected, precision):
    with localcontext() as context:
        context.prec = precision
        result = _run(
            ocr=FakeOcrProvider(blocks=[_block(amount)]),
            extractor=_fields(amount, field="amount", value=amount),
        )
    candidate = result["fields"]["priceInCents"]
    assert candidate["value"] == expected
    assert bool(candidate["evidence"]) == (expected is not None)


def test_overlong_reference_is_not_truncated_into_incomplete_evidence():
    quote = "name " + "😀" * 251
    result = _run(ocr=FakeOcrProvider(blocks=[_block(quote)]), extractor=_fields("name", quote=quote))
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    assert any("缺少原文依据" in warning for warning in result["warnings"])


def test_missing_file_identity_and_duplicate_blocks_cannot_substantiate_candidates():
    result = _run(extractor=_fields("智能手表X1运动版", evidence_id=None))
    assert result["fields"]["name"]["value"] is None
    duplicated = FakeOcrProvider(blocks=[_block("商品名称：first"), _block("商品名称：second")])
    result = _run(ocr=duplicated)
    assert result["fields"]["name"]["value"] is None


def test_composite_block_identity_preserves_different_text_in_each_file():
    class ByFile:
        def recognize(self, image_path, evidence_id):
            provider = FakeOcrProvider(blocks=[_block("商品名称：" + evidence_id)])
            return provider.recognize(image_path, evidence_id)

    result = _run(ocr=ByFile(), count=2)
    assert result["fields"]["name"] == {
        "value": "file_0", "evidence": [{"fileId": "file_0", "quote": "file_0"}],
    }


@pytest.mark.parametrize("count", [1, 2, 5])
def test_api_multi_file_jobs_keep_candidates_without_overwriting_item(client, create_item, count):
    item = create_item(name="human saved name", priceInCents=0)
    container = client.app.state.container
    files = []
    for _ in range(count):
        file, current = container.upload_service.upload(
            "user_a", item["id"], 1 + len(files), "receipt", "receipt.png", png_bytes()
        )
        files.append(file.id)
    response = client.post(
        f"/api/v1/items/{item['id']}/extractions", headers=idem(),
        json={"expectedRevision": current.revision, "fileIds": files},
    )
    assert response.status_code == 202
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    assert job["result"]["fields"]["name"]["value"] == "智能手表X1运动版"
    assert job["result"]["fields"]["name"]["evidence"][0]["fileId"] == files[0]
    saved = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert saved["name"] == "human saved name"
    assert saved["priceInCents"] == 0
    assert saved["revision"] == current.revision
    assert saved["status"] == "pending"


@pytest.mark.parametrize("scenario", ["whitespace", "long_emoji", "zero_amount"])
def test_api_invalid_or_zero_candidates_are_safe_and_do_not_write_item(client, create_item, scenario):
    item = create_item(name="human saved name", priceInCents=17)
    container = client.app.state.container
    file, current = container.upload_service.upload("user_a", item["id"], 1, "receipt", "receipt.png", png_bytes())
    if scenario == "whitespace":
        container.extraction_service._extractor = _fields("fabricated name", quote=" \t ", evidence_id=file.id)
    elif scenario == "long_emoji":
        container.extraction_service._ocr = FakeOcrProvider(blocks=[_block("商品名称：" + "😀" * 31)])
    else:
        container.extraction_service._ocr = FakeOcrProvider(blocks=[_block("实付金额：￥0.00")])
    response = client.post(
        f"/api/v1/items/{item['id']}/extractions", headers=idem(),
        json={"expectedRevision": current.revision, "fileIds": [file.id]},
    )
    assert response.status_code == 202
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    fields = job["result"]["fields"]
    if scenario == "zero_amount":
        assert fields["priceInCents"]["value"] == 0
        assert fields["priceInCents"]["evidence"]
    else:
        assert fields["name"] == {"value": None, "evidence": []}
        assert job["result"]["warnings"]
    saved = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert saved["name"] == "human saved name"
    assert saved["priceInCents"] == 17
    assert saved["revision"] == current.revision
