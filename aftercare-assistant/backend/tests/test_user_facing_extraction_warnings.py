"""提示格式化只输出静态中文，不泄漏提供方备注或内部字段/失败细节。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.integrations.extraction_pipeline import run_extraction
from app.integrations.extraction_warnings import user_facing_warnings
from app.schemas.extraction import EXTRACTION_FIELD_NAMES, ExtractionResultOut
from buycare.modules.extraction.domain import (
    CandidateField, CandidateStatus, ExtractionResult, OcrResult, TextBlock,
)
from tests.conftest import idem
from tests.support import png_bytes


def _empty():
    return {name: {"value": None, "evidence": []} for name in EXTRACTION_FIELD_NAMES}


def _candidate(name, value, *, quote="伪造来源", text_id="b1"):
    return CandidateField(name, CandidateStatus.PENDING, value, "f1", text_id, quote)


def _run(fields, texts, notes=()):
    result = ExtractionResult("synthetic", ["f1"], fields, True, list(notes))

    class Ocr:
        def recognize(self, path, evidence_id):
            return OcrResult(evidence_id, [TextBlock(evidence_id, f"b{index}", text,
                (0, 0, 100, 20), 0.5, 100, 100, "synthetic") for index, text in enumerate(texts, 1)])

    class Extractor:
        def extract(self, dossier_id, results):
            return result

    actual = run_extraction("synthetic", [("f1", Path("synthetic.png"))], Ocr(), Extractor())
    ExtractionResultOut.model_validate(actual)
    return actual, result


@pytest.mark.parametrize("internal,external,value,text,label", [
    ("product_name", "name", "台灯", "商品名称：台灯", "商品名称"),
    ("product_model", "model", "X1", "型号：X1", "规格"),
    ("merchant", "merchant", "合成商店", "商家：合成商店", "商家"),
    ("amount", "priceInCents", "12.00", "实付金额：12.00", "实付金额"),
    ("order_date", "purchaseDate", "2026-01-01", "下单日期：2026-01-01", "购买日期"),
    ("merchant_commitment", "quote", "七天无理由退货", "七天无理由退货", "售后承诺"),
    ("warranty_duration_value", "duration", 12, "保修12个月", "保修时长"),
    ("stated_expiry_date", "deadline", "2027-01-01", "保修截止日期：2027-01-01", "截止日期"),
])
def test_real_core_source_failures_map_to_field_specific_chinese(internal, external, value, text, label):
    actual, raw = _run([_candidate(internal, value)], [text])
    assert actual["fields"][external] == {"value": None, "evidence": []}
    assert any(label in message and "手动填写" in message for message in actual["warnings"])
    assert any("未通过核验" in note for note in raw.notes)  # Domain diagnostics remain intact.
    assert all("未通过核验" not in message and "来源引用" not in message and internal not in message
               for message in actual["warnings"])
    if external == "model":
        assert actual["warnings"] == ["未提取到规格，请手动填写"]


def test_missing_fields_without_notes_do_not_create_new_warnings():
    actual, _ = _run([], [])
    assert actual["warnings"] == []
    assert all(candidate["value"] is None for candidate in actual["fields"].values())


@pytest.mark.parametrize("field,label", [
    ("name", "商品名称"), ("model", "规格"), ("category", "商品分类"), ("merchant", "商家"),
    ("priceInCents", "实付金额"), ("purchaseDate", "购买日期"), ("quote", "售后承诺"),
    ("duration", "保修时长"), ("deadline", "截止日期"),
])
def test_all_nine_api_fields_with_missing_evidence_have_friendly_guidance(field, label):
    messages = user_facing_warnings([], [f"字段 {field} 缺少原文依据，已置为未知"], {}, _empty())
    assert len(messages) == 1 and label in messages[0] and "手动" in messages[0]
    assert "字段 " not in messages[0] and "已置为未知" not in messages[0]
    if field == "model":
        assert messages == ["未提取到规格，请手动填写"]


@pytest.mark.parametrize("internal,label", [
    ("product_name", "商品名称"), ("product_model", "规格"), ("merchant", "商家"),
    ("amount", "实付金额"), ("order_date", "购买日期"), ("payment_date", "购买日期"),
    ("delivery_date", "购买日期"), ("stated_expiry_date", "截止日期"),
    ("warranty_duration_value", "保修时长"), ("warranty_duration_unit", "保修时长"),
    ("warranty_start_date", "保修时长"), ("warranty_start_basis", "保修时长"),
    ("merchant_commitment", "售后承诺"), ("commitment_conditions", "售后承诺"),
])
def test_internal_fact_names_and_technical_reasons_never_reach_api(internal, label):
    messages = user_facing_warnings([f"字段 {internal} 未通过核验：字段值类型不符合语义"], [], {}, _empty())
    assert len(messages) == 1 and label in messages[0] and "手动填写" in messages[0]
    assert internal not in messages[0] and "语义" not in messages[0] and "核验" not in messages[0]


def test_repeated_model_failures_use_exact_approved_message_once():
    notes = ["字段 product_model 未通过核验：来源引用无法核验"] * 3
    mapped = ["字段 model 的候选值不合法，已置为未知", "字段 model 缺少原文依据，已置为未知"]
    assert user_facing_warnings(notes, mapped, {}, _empty()) == ["未提取到规格，请手动填写"]


@pytest.mark.parametrize("internal,external,label", [
    ("product_name", "name", "商品名称"), ("product_model", "model", "规格"),
    ("merchant", "merchant", "商家"), ("amount", "priceInCents", "实付金额"),
    ("order_date", "purchaseDate", "购买日期"), ("merchant_commitment", "quote", "售后承诺"),
    ("warranty_duration_value", "duration", "保修时长"), ("stated_expiry_date", "deadline", "截止日期"),
])
def test_conflicts_override_generic_failure_and_request_concrete_review(internal, external, label):
    candidate = SimpleNamespace(status=CandidateStatus.CONFLICT)
    messages = user_facing_warnings([f"字段 {internal} 未通过核验：内部原因"], [], {internal: candidate}, _empty())
    assert len(messages) == 1 and "冲突" in messages[0] and label in messages[0]
    assert "对照原图" in messages[0] and "手动填写" in messages[0]


def test_category_conflict_and_inference_keep_editable_user_guidance():
    messages = user_facing_warnings([], [
        "不同凭证的商品分类提示存在冲突，分类已置为未知，请手动选择",
        "商品分类根据商品描述推断，仅为可编辑建议，请人工核对",
    ], {}, _empty())
    assert messages == ["不同凭证的商品分类存在冲突，请核对商品后手动选择"]


@pytest.mark.parametrize("note,expected", [
    ("金额候选不是有限数，已置为未知", "实付金额"),
    ("金额候选含无法表示的分以下小数，已置为未知", "元、角、分"),
    ("购买日期候选晚于今天，已置为未知", "晚于今天"),
    ("到期日期缺少原文明示日期，已置为未知，不根据退货或价保期限推算", "不能仅按退货或价保天数推算"),
    ("完整承诺与适用条件超过500字长度限制，已置为未知，请人工整理；未截断原文", "未截断适用条件"),
    ("政策原文混有无关个人信息，无法安全分离完整条款，已置为未知", "仅填写相关条款和适用条件"),
    ("保修时长缺少明确保修原文，退货/价保时长不能代替保修时长", "不能代替保修"),
])
def test_amount_dates_policy_and_warranty_failures_remain_actionable(note, expected):
    messages = user_facing_warnings([], [note], {}, _empty())
    assert len(messages) == 1 and expected in messages[0]
    assert "候选" not in messages[0] and "已置为未知" not in messages[0]


def test_arbitrary_provider_notes_reasons_paths_html_and_json_are_not_echoed():
    injected = [
        "OCR timeout synthetic-secret-123 C:/synthetic/private.png",
        'LLM malformed JSON {"api_key":"synthetic-only-token"}',
        "<img src=x onerror=alert(1)> synthetic-private-contact",
        "字段 injected_field 未通过核验：arbitrary synthetic provider details",
        {"unexpected": "synthetic-body"},
    ]
    notes = list(injected)
    actual, raw = _run([], [], notes)
    assert actual["warnings"] == ["部分信息暂未识别清楚，请对照原图核对或重新识别"]
    assert raw.notes == injected
    assert "synthetic" not in str(actual) and "api_key" not in str(actual) and "<img" not in str(actual)


@pytest.mark.parametrize("provider_kind", ["ocr", "llm"])
def test_real_job_provider_exceptions_keep_safe_error_and_do_not_pollute_item(client, create_item, provider_kind):
    item = create_item(name="合成异常验证")
    upload = client.post(f"/api/v1/items/{item['id']}/files", headers=idem(),
        data={"kind": "receipt", "expectedRevision": "1"}, files={"file": ("synthetic.png", png_bytes(), "image/png")}).json()["data"]
    c = client.app.state.container

    class BrokenProvider:
        def recognize(self, *args):
            raise RuntimeError("OCR C:/synthetic-private.png synthetic-secret")

        def extract(self, *args):
            raise RuntimeError('LLM invalid JSON {"api_key":"synthetic-secret"}')

    if provider_kind == "ocr":
        c.extraction_service._ocr = BrokenProvider()
    else:
        c.extraction_service._extractor = BrokenProvider()
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
        json={"expectedRevision": 2, "fileIds": [upload["file"]["id"]]})
    assert response.status_code == 202
    polled = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert polled["status"] == "failed" and polled["result"] is None
    assert polled["error"] == {"code": "EXTRACTION_FAILED", "message": "提取失败，请稍后重试"}
    assert client.get(f"/api/v1/items/{item['id']}").json()["data"] == upload["item"]
