"""Real extraction parser/core/HTTP mapping regressions; synthetic OCR, zero network."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.integrations.extraction_pipeline import run_extraction
from app.schemas.extraction import ExtractionResultOut
from buycare.adapters.llm.deepseek import DeepSeekExtractionError, DeepSeekExtractionProvider
from buycare.adapters.llm.fake import FakeExtractionProvider
from buycare.adapters.ocr.fake import FakeOcrProvider
from buycare.modules.extraction.domain import (
    ALL_FIELD_NAMES, CandidateStatus, ExtractionResult, OcrResult, TextBlock,
)
from buycare.modules.extraction.service import ExtractionService
from tests.conftest import idem
from tests.support import png_bytes


def _block(text, index=1, file_id="f1"):
    return TextBlock(file_id, f"b{index}", text, (0, 0, 100, 20), 0, 100, 100, "synthetic")


class Ocr:
    def __init__(self, texts):
        self.texts = texts if isinstance(texts, dict) else {"f1": texts}

    def recognize(self, image_path, evidence_id):
        lines = self.texts.get(evidence_id, next(iter(self.texts.values())))
        return OcrResult(evidence_id, [_block(text, index, evidence_id) for index, text in enumerate(lines, 1)])


def _field(name, value, quote=None, *, block=1, file="f1", status="PENDING", alternatives=None):
    return {"name": name, "status": status, "value": value,
            "source_evidence_id": file, "source_block_id": f"b{block}",
            "quote": str(value) if quote is None else quote, "alternatives": alternatives or []}


def _part(quote, block=1, file="f1"):
    return {"source_evidence_id": file, "source_block_id": f"b{block}", "quote": quote}


def _policy(statements, conditions=(), *, kind="return", status="PENDING"):
    return {"kind": kind, "status": status, "statements": list(statements), "conditions": list(conditions)}


def _provider(payload):
    config = SimpleNamespace(deepseek_api_key="synthetic-only", deepseek_model="deepseek-flash",
                             deepseek_base_url="https://example.invalid", deepseek_timeout=1,
                             deepseek_max_retries=0)
    provider = DeepSeekExtractionProvider(config)

    def create(**kwargs):
        user = json.loads(kwargs["messages"][-1]["content"])
        data = payload(user) if callable(payload) else payload
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))])

    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return provider


def _run(texts, payload=None):
    ocr = Ocr(texts)
    result = run_extraction("item-synthetic", [(file, Path("synthetic.png")) for file in ocr.texts],
                            ocr, _provider(payload) if payload is not None else FakeExtractionProvider())
    ExtractionResultOut.model_validate(result)
    return result


def test_old_thirteen_fact_response_and_record_remain_readable():
    legacy_fields = [{"name": name, "status": "MISSING", "reason": "原文未提供"}
                     for name in ALL_FIELD_NAMES if name != "product_model"]
    assert len(legacy_fields) == 13
    provider = _provider({"fields": legacy_fields})
    result = provider.extract("d1", [OcrResult("f1")])
    assert len(result.fields) == 14 and result.get_field("product_model").status is CandidateStatus.MISSING
    assert result.policy_candidates is None
    primitive = result.to_primitive()
    primitive["fields"] = [field for field in primitive["fields"] if field["name"] != "product_model"]
    assert "policy_candidates" not in primitive
    old = ExtractionResult.from_primitive(primitive)
    assert old.get_field("product_model") is None and old.policy_candidates is None
    assert old.to_primitive() == primitive


@pytest.mark.parametrize("name", ["model", "price", "purchase_date"])
def test_unknown_fact_aliases_are_still_rejected(name):
    with pytest.raises(DeepSeekExtractionError):
        _provider({"fields": [_field(name, "X1")]}).extract("d1", [])


@pytest.mark.parametrize("name", ["product_name", "product_model"])
def test_duplicate_fact_names_are_rejected_instead_of_last_wins(name):
    with pytest.raises(DeepSeekExtractionError, match="字段重复"):
        _provider({"fields": [_field(name, "X1"), _field(name, "X2")]}).extract("d1", [])


@pytest.mark.parametrize("model", ["X1 256GB 黑色", "2000", "12345678", "😀" * 30])
def test_explicit_model_or_numeric_sku_maps_without_changing_external_fields(model):
    result = _run(["型号：" + model], {"fields": [_field("product_model", model)]})
    assert result["fields"]["model"]["value"] == model
    assert result["fields"]["model"]["evidence"]
    assert len(result["fields"]) == 9


@pytest.mark.parametrize("text,value", [
    ("商品名称：智能手表X1", "X1"), ("商家：X1专卖店", "X1专卖店"),
    ("实付金额：2000", "2000"), ("下单日期：2026-10-01", "2026-10-01"),
    ("型号：X1；商家：合成店", "合成店"), ("型号：X1", "X2"),
    ("型号：X1 商家：合成店", "合成店"),
    ("型号：" + "😀" * 31, "😀" * 31),
])
def test_model_needs_literal_explicit_variant_source_and_sixty_utf16_limit(text, value):
    result = _run([text], {"fields": [_field("product_model", value, text)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert result["warnings"]


def test_same_model_across_files_keeps_both_real_references():
    result = _run({"f1": ["型号：X1"], "f2": ["型号：X1"]}, {"fields": [_field("product_model", "X1")]})
    assert result["fields"]["model"]["value"] == "X1"
    assert {ref["fileId"] for ref in result["fields"]["model"]["evidence"]} == {"f1", "f2"}


def test_separately_labelled_model_and_specification_are_complementary_not_conflicting():
    result = _run(["型号：X1", "规格：256GB 黑色"])
    assert result["fields"]["model"]["value"] == "X1"
    assert not any("冲突" in warning for warning in result["warnings"])
    assert any("补充完整规格" in warning for warning in result["warnings"])


@pytest.mark.parametrize("fake", [False, True])
def test_explicit_cross_file_model_conflict_is_not_hidden_by_pending_first(fake):
    texts = {"f1": ["型号：X1"], "f2": ["型号：X2"]}
    result = _run(texts, None if fake else {"fields": [_field("product_model", "X1")]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("型号/规格" in warning and "冲突" in warning for warning in result["warnings"])


def test_explicit_model_conflict_retains_unknown():
    alternatives = [dict(value="X1", **_part("型号：X1", file="f1")),
                    dict(value="X2", **_part("型号：X2", file="f2"))]
    result = _run({"f1": ["型号：X1"], "f2": ["型号：X2"]}, {"fields": [
        _field("product_model", None, status="CONFLICT", alternatives=alternatives)]})
    assert result["fields"]["model"]["value"] is None
    assert any("冲突" in warning for warning in result["warnings"])


def test_pending_model_cannot_inject_unrequested_alternative_file_reference():
    result = _run(["型号：X1 256GB"], {"fields": [_field("product_model", "X1", alternatives=[
        dict(value="X1", **_part("X1", file="not-requested"))])]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_return_price_protection_and_separate_conditions_keep_complete_quotes():
    lines = ["七天无理由退货", "退货条件：商品未激活且包装完整",
             "30天价保", "价保条件：限自营同款同账号", "整机保修1年"]
    result = _run(lines, {"fields": [
        _field("warranty_duration_value", 1, lines[4], block=5),
        _field("warranty_duration_unit", "year", lines[4], block=5)], "policies": [
            _policy([_part(lines[0])], [_part(lines[1], 2)]),
            _policy([_part(lines[2], 3)], [_part(lines[3], 4)], kind="price_protection")]})
    assert result["fields"]["quote"] == {"value": "\n".join(lines[:4]), "evidence": [
        {"fileId": "f1", "quote": line} for line in lines[:4]]}
    assert result["fields"]["duration"]["value"] == "1年"
    assert result["fields"]["deadline"]["value"] is None
    assert result["fields"]["purchaseDate"]["value"] is None


def test_legal_empty_missing_policy_group_does_not_hide_other_valid_policies():
    result = _run(["未激活可退货"], {"fields": [], "policies": [
        _policy([_part("可退货")]), _policy([], kind="other", status="MISSING")]})
    assert result["fields"]["quote"]["value"] == "未激活可退货"


def test_fake_collects_unlabelled_explicit_return_and_price_policies_and_conditions():
    lines = ["型号/规格：X1 256GB 黑色", "七天无理由退货（未激活且包装完整）", "30天价保（限自营同款同账号）"]
    result = _run(lines)
    assert result["fields"]["model"]["value"] == "X1 256GB 黑色"
    assert result["fields"]["quote"]["value"] == "\n".join(lines[1:])
    assert result["fields"]["duration"]["value"] is None
    assert result["fields"]["deadline"]["value"] is None


@pytest.mark.parametrize("text", ["客户要求延长保修至三年", "可否七天退货？", "用户要求30天价保", "我想申请7天退货"])
def test_customer_request_or_question_does_not_become_a_seller_policy(text):
    assert _run([text])["fields"]["quote"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("text,short_quote", [("未激活可退货", "可退货"), ("不支持7天无理由退货", "7天无理由退货")])
def test_policy_substring_cannot_drop_same_block_condition_or_negation(text, short_quote):
    result = _run([text], {"fields": [], "policies": [_policy([_part(short_quote)])]})
    assert result["fields"]["quote"] == {"value": text, "evidence": [{"fileId": "f1", "quote": text}]}


def test_legacy_value_paraphrase_cannot_erase_condition_and_separate_condition_is_kept():
    lines = ["商家承诺：未激活可退货", "承诺条件：包装完整"]
    result = _run(lines, {"fields": [_field("merchant_commitment", "无条件退货", "可退货"),
                                    _field("commitment_conditions", "包装完整", block=2)]})
    assert result["fields"]["quote"]["value"] == "\n".join(lines)
    assert "无条件" not in result["fields"]["quote"]["value"]


@pytest.mark.parametrize("policies", [None, {}, [], [None], [_policy([_part("支持退货")], [_part("未激活", block=99)])],
    [_policy([_part("支持退货")], status="CONFLICT")],
    [_policy([_part("支持退货")]), _policy([_part("支持退货")])],
    [_policy([_part("支持退货")], kind="made-up")],
    [_policy([_part("支持退货")] * 13)],
])
def test_explicit_invalid_empty_conflicting_policy_metadata_never_legacy_fallback(policies):
    result = _run(["支持退货"], {"fields": [_field("merchant_commitment", "支持退货")], "policies": policies})
    assert result["fields"]["quote"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("text", [
    "姓名：合成人；手机号：13900000000；其他订单：SYN-OTHER；未激活可退货",
    "客服热线 13900000000；未激活可退货", "邮箱 synthetic@example.invalid；未激活可退货",
])
def test_full_policy_block_with_unrelated_private_labels_is_not_exposed(legacy, text):
    payload = {"fields": [_field("merchant_commitment", "可退货", "可退货")]}
    if not legacy:
        payload["policies"] = [_policy([_part("可退货")])]
    result = _run([text], payload)
    assert result["fields"]["quote"] == {"value": None, "evidence": []}
    assert "13900000000" not in json.dumps(result)
    assert result["warnings"]


def test_combined_policy_over_five_hundred_utf16_is_unknown_without_truncating_conditions():
    lines = ["支持7天退货：" + "😀" * 120, "条件：" + "😀" * 130 + "；未激活"]
    result = _run(lines, {"fields": [], "policies": [_policy([_part(lines[0])], [_part(lines[1], 2)])]})
    assert result["fields"]["quote"] == {"value": None, "evidence": []}
    assert any("未截断" in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote,value", [("支持七天无理由退货", "2026-10-08"),
    ("支持三十天价保", "2026-10-08"), ("下单日期：2026-10-01；7天退货", "2026-10-08"),
    ("下单日期：2024-01-01；支持七天无理由退货", "2024-01-01")])
def test_relative_return_or_price_period_cannot_support_invented_expiry_date(quote, value):
    result = _run([quote], {"fields": [_field("stated_expiry_date", value, quote)]})
    assert result["fields"]["deadline"] == {"value": None, "evidence": []}
    assert any("原文明示日期" in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote", ["保修到期：2027年10月01日", "保修到期：2027/10/01", "保修到期：2027-10-01"])
def test_explicit_equivalent_expiry_date_remains_available(quote):
    result = _run([quote], {"fields": [_field("stated_expiry_date", "2027-10-01", quote)]})
    assert result["fields"]["deadline"]["value"] == "2027-10-01"


def test_fake_explicit_expiry_preserves_label_for_the_deadline_guard():
    result = _run(["保修到期：2027-10-01"])
    assert result["fields"]["deadline"] == {"value": "2027-10-01", "evidence": [
        {"fileId": "f1", "quote": "保修到期：2027-10-01"}]}


@pytest.mark.parametrize("quote,quantity,unit", [("7天退货", 7, "day"), ("30天价保", 30, "day"),
    ("7天退货；整机保修1年", 7, "year")])
def test_policy_period_does_not_become_warranty_duration(quote, quantity, unit):
    result = _run([quote], {"fields": [_field("warranty_duration_value", quantity, quote),
                                     _field("warranty_duration_unit", unit, quote)]})
    assert result["fields"]["duration"]["value"] is None
    assert any("保修" in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote,quantity,unit,expected", [
    ("整机保修一年", 1, "year", "1年"), ("质保两年", 2, "year", "2年"),
    ("保修十二个月", 12, "month", "12个月"),
])
@pytest.mark.parametrize("fake", [False, True])
def test_explicit_chinese_warranty_duration_still_normalizes_without_inference(quote, quantity, unit, expected, fake):
    result = _run([quote], None if fake else {"fields": [_field("warranty_duration_value", quantity, quote),
                                                       _field("warranty_duration_unit", unit, quote)]})
    assert result["fields"]["duration"]["value"] == expected
    assert result["fields"]["duration"]["evidence"]


def test_chinese_return_period_cannot_override_the_explicit_chinese_warranty_duration():
    quote = "七天退货；整机保修一年"
    result = _run([quote], {"fields": [_field("warranty_duration_value", 7, quote),
                                     _field("warranty_duration_unit", "year", quote)]})
    assert result["fields"]["duration"]["value"] is None


@pytest.mark.parametrize("policies", [None, []])
def test_metadata_round_trip_preserves_absent_versus_explicit_empty(policies):
    result = _provider({"fields": [], **({"policies": policies} if policies is not None else {})}).extract("d1", [])
    restored = ExtractionResult.from_primitive(result.to_primitive())
    assert restored.policy_candidates == policies
    assert ("policy_candidates" in restored.to_primitive()) is (policies is not None)


def test_verified_group_metadata_round_trips_with_conditions():
    lines = ["支持7天退货", "未激活且包装完整"]
    result = ExtractionService(Ocr(lines), _provider({"fields": [], "policies": [
        _policy([_part(lines[0])], [_part(lines[1], 2)])]})).run("d1", [("f1", Path("synthetic.png"))])
    restored = ExtractionResult.from_primitive(result.to_primitive())
    assert restored.to_primitive() == result.to_primitive()
    assert restored.policy_candidates[0].conditions[0].quote == lines[1]


@pytest.mark.parametrize("adopt", [True, False])
def test_http_candidate_confirm_and_reload_keep_model_and_complete_policies(client, create_item, adopt):
    item = create_item(name="人工档案", model="原型号", quote="原承诺")
    container = client.app.state.container
    uploaded, current = container.upload_service.upload("user_a", item["id"], item["revision"],
                                                      "receipt", "中文订单.png", png_bytes())
    lines = ["型号：X1 256GB 黑色", "7天无理由退货（未激活且包装完整）", "30天价保（限自营同款同账号）"]
    container.extraction_service._ocr = Ocr(lines)

    def payload(user):
        file = user["text_blocks"][0]["evidence_id"]
        return {"fields": [_field("product_model", "X1 256GB 黑色", lines[0], file=file)],
                "policies": [_policy([_part(lines[1], 2, file)]),
                             _policy([_part(lines[2], 3, file)], kind="price_protection")]}

    container.extraction_service._extractor = _provider(payload)
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                           json={"expectedRevision": current.revision, "fileIds": [uploaded.id]})
    assert response.status_code == 202
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    candidates = job["result"]["fields"]
    assert candidates["model"]["value"] == "X1 256GB 黑色"
    assert candidates["quote"]["value"] == "\n".join(lines[1:])
    before = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert before["model"] == "原型号" and before["quote"] == "原承诺"
    fields = {key: before[key] for key in ("name", "model", "category", "merchant", "priceInCents",
                                           "purchaseDate", "quote", "duration", "deadline")}
    fields["model"] = candidates["model"]["value"] if adopt else "人工编辑规格"
    fields["quote"] = candidates["quote"]["value"] if adopt else "人工核实后的承诺与条件"
    confirmed = client.post(f"/api/v1/items/{item['id']}/confirm", headers=idem(), json={
        "expectedRevision": before["revision"], "fields": fields, "extractionJobId": job["id"],
        "usedSuggestionFields": ["model", "quote"] if adopt else []})
    assert confirmed.status_code == 200, confirmed.text
    saved = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert saved["model"] == fields["model"] and saved["quote"] == fields["quote"]
    assert saved["status"] == "confirmed" and saved["revision"] == before["revision"] + 1
    # Reconstruct the application against the same isolated SQLite files.
    from tests.support import ASGIClient
    reloaded = ASGIClient.from_settings(container.settings)
    assert reloaded.get(f"/api/v1/items/{item['id']}").json()["data"] == saved
