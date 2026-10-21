"""Payment and warranty source regressions through real parsing, without network."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.integrations.extraction_pipeline import run_extraction
from app.schemas.extraction import ExtractionResultOut
from buycare.adapters.llm.deepseek import DeepSeekExtractionProvider
from buycare.modules.extraction.domain import OcrResult, TextBlock
from tests.conftest import idem
from tests.support import png_bytes


class Ocr:
    def __init__(self, texts):
        self.texts = texts if isinstance(texts, dict) else {"f1": texts}

    def recognize(self, image_path, evidence_id):
        return OcrResult(evidence_id, [
            # Match the cloud OCR: these boxes cover the whole image and must
            # never be treated as precise line/amount positions.
            TextBlock(evidence_id, f"b{index}", text, (0, 0, 800, 1200), 0,
                      800, 1200, "full-image-synthetic")
            for index, text in enumerate(self.texts[evidence_id], 1)
        ])


def field(name, value, quote, block=1, file="f1"):
    return {"name": name, "status": "PENDING", "value": value,
            "source_evidence_id": file, "source_block_id": f"b{block}",
            "quote": quote, "alternatives": [], "reason": None}


def provider(fields):
    result = DeepSeekExtractionProvider(SimpleNamespace(
        deepseek_api_key="synthetic-payment-test-key", deepseek_model="synthetic",
        deepseek_base_url="https://example.invalid", deepseek_timeout=1,
        deepseek_max_retries=1,
    ))
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=json.dumps({"fields": fields, "policies": []})
    ))])
    result._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: response
    )))
    return result


def run(texts, fields):
    ocr = Ocr(texts)
    result = run_extraction("synthetic-item", [(file, Path("not-read.png")) for file in ocr.texts],
                            ocr, provider(fields))
    ExtractionResultOut.model_validate(result)
    assert len(result["fields"]) == 9
    return result


def price(texts, amount, quote=None, block=1, file="f1"):
    source = texts[file][block - 1] if isinstance(texts, dict) else texts[block - 1]
    return run(texts, [field("amount", amount, source if quote is None else quote, block, file)])


def unknown(result):
    assert result["fields"]["priceInCents"] == {"value": None, "evidence": []}
    assert any("金额" in warning for warning in result["warnings"])


def test_unreadable_actual_payment_cannot_be_filled_from_visible_product_price():
    unknown(price(["商品名称：合成手表", "¥459", "实付款", "已遮挡"], "459.00", block=2))


@pytest.mark.parametrize("line,amount,cents", [
    ("实付款：¥10727.00", "10727.00", 1072700),
    ("实付：¥874（免运费）", "874.00", 87400),
    ("实付款：¥26.90", "26.90", 2690),
    ("实付金额：￥0.00", "0.00", 0),
    ("合计：¥34.75", "34.75", 3475),
    ("价税合计 ¥23.40", "23.40", 2340),
    ("总计：1,299.00元", "1299.00", 129900),
    ("0.29", "0.29", 29), ("￥0.00", "0.00", 0),
])
def test_actual_payment_totals_and_standalone_receipts_remain_usable(line, amount, cents):
    result = price([line], amount)
    assert result["fields"]["priceInCents"] == {
        "value": cents, "evidence": [{"fileId": "f1", "quote": line}],
    }


@pytest.mark.parametrize("amount,block", [("950", 1), ("3", 3)])
def test_product_price_or_discount_cannot_replace_clear_actual_payment(amount, block):
    unknown(price(["¥950", "实付：¥874", "优惠：¥3"], amount, block=block))


@pytest.mark.parametrize("candidate", ["29.90", "3.00"])
def test_amount_value_must_equal_its_payment_semantics_not_any_number_in_quote(candidate):
    unknown(price(["商品总价：29.90，实付款：26.90，优惠：3.00"], candidate))


def test_numeric_only_reference_can_use_payment_label_in_its_own_original_block():
    result = price(["实付款：¥26.90"], "26.90", quote="26.90")
    assert result["fields"]["priceInCents"]["value"] == 2690
    assert result["fields"]["priceInCents"]["evidence"][0]["quote"] == "26.90"


@pytest.mark.parametrize("texts,amount,cents", [
    (["实付款", "¥69.00"], "69.00", 6900),
    (["到手¥28.75", "¥32.3", "实付款", "共减¥3.55", "合计¥34.75"], "34.75", 3475),
    (["到手¥48.51", "¥78.3", "实付款", "共减¥35.79", "合计¥48.51"], "48.51", 4851),
])
def test_strict_payment_section_can_span_amount_or_one_discount_then_total(texts, amount, cents):
    result = price(texts, amount, block=len(texts))
    assert result["fields"]["priceInCents"]["value"] == cents
    assert result["fields"]["priceInCents"]["evidence"][0]["quote"] == texts[-1]


@pytest.mark.parametrize("amount,block", [("28.75", 1), ("32.3", 2), ("3.55", 4)])
def test_advertised_arrival_price_product_price_and_discount_are_not_paid_total(amount, block):
    unknown(price(["到手¥28.75", "¥32.3", "实付款", "共减¥3.55", "合计¥34.75"], amount, block=block))


def test_equal_advertised_price_still_requires_the_actual_payment_reference():
    unknown(price(["到手¥48.51", "实付款", "合计¥48.51"], "48.51", block=1))


@pytest.mark.parametrize("lines", [
    ["实付款", "订单信息", "¥69.00"],
    ["实付款", "共减¥3", "订单信息", "¥69.00"],
    ["单价：¥69.00"], ["商品金额：¥69.00"],
    ["优惠合计：¥69.00"], ["商品金额合计：¥69.00"],
    ["实付款：¥4**.90"],
])
def test_unrelated_rows_or_masked_digits_do_not_complete_payment(lines):
    block = len(lines)
    unknown(price(lines, "4" if "4**" in lines[-1] else "69", block=block))


def test_different_actual_payment_values_in_one_file_are_ambiguous():
    unknown(price(["实付：¥20", "实付：¥25"], "20"))


def test_other_evidence_payment_marker_cannot_invalidate_standalone_receipt():
    result = price({"f1": ["¥5.20"], "f2": ["实付款", "已遮挡"]}, "5.20")
    assert result["fields"]["priceInCents"]["value"] == 520
    assert result["fields"]["priceInCents"]["evidence"] == [{"fileId": "f1", "quote": "¥5.20"}]


def test_matching_payment_from_another_file_cannot_substantiate_wrong_value():
    unknown(price({"f1": ["¥20"], "f2": ["实付款：¥10"]}, "10"))


@pytest.mark.parametrize("quote,quantity,unit,expected", [
    ("保障服务：3年全保修x1", 3, "year", "3年"),
    ("保障服务：三年全保修×1", 3, "year", "3年"),
    ("12个月全保修", 12, "month", "12个月"),
    ("保障服务：两年质保", 2, "year", "2年"),
    ("保修：一年", 1, "year", "1年"),
])
def test_explicit_forward_or_reverse_warranty_period_remains_literal(quote, quantity, unit, expected):
    result = run([quote], [field("warranty_duration_value", quantity, quote),
                           field("warranty_duration_unit", unit, quote)])
    assert result["fields"]["duration"]["value"] == expected
    assert result["fields"]["deadline"]["value"] is None


@pytest.mark.parametrize("quote,quantity,unit", [
    ("3年价保", 3, "year"), ("30天退货", 30, "day"),
    ("7天退货；整机保修1年", 7, "day"),
    ("赠品AppleCare+：2年全保修", 2, "year"),
    ("AC+ 2年全保修（赠品）", 2, "year"),
    ("保障服务：2年全保修x1", 3, "year"),
])
def test_reverse_warranty_support_does_not_promote_policy_period_or_gift_service(quote, quantity, unit):
    result = run([quote], [field("warranty_duration_value", quantity, quote),
                           field("warranty_duration_unit", unit, quote)])
    assert result["fields"]["duration"] == {"value": None, "evidence": []}
    assert result["fields"]["deadline"]["value"] is None


def test_unknown_paid_total_is_a_successful_partial_candidate_without_item_changes(client, create_item):
    item = create_item(name="合成手表金额回归", priceInCents=3700)
    container = client.app.state.container
    uploaded, current = container.upload_service.upload(
        "user_a", item["id"], item["revision"], "receipt", "合成遮挡实付.png", png_bytes(),
    )
    container.extraction_service._ocr = Ocr({uploaded.id: ["¥459", "实付款", "已遮挡"]})
    container.extraction_service._extractor = provider([
        field("amount", "459", "¥459", file=uploaded.id),
    ])
    before = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(), json={
        "expectedRevision": current.revision, "fileIds": [uploaded.id],
    })
    assert response.status_code == 202
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    unknown(job["result"])
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == before
