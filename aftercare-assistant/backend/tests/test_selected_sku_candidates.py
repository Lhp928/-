"""Selected order attributes without a 型号: label, through real validation."""

from __future__ import annotations

import pytest

from tests.conftest import idem
from tests.support import ASGIClient, png_bytes
from tests.test_model_policy_candidates import Ocr, _field, _part, _provider, _run


_CARPET_ROW = "数量 ×1，繁星【升级防水】，140*200CM【适合小客厅】"
_CARPET_VALUE = "繁星【升级防水】，140*200CM【适合小客厅】"


@pytest.mark.parametrize("row,value", [
    (_CARPET_ROW, _CARPET_VALUE),
    ("数量 x1, 山岚【加厚款】, 80*120CM", "山岚【加厚款】, 80*120CM"),
    ("×2，白色，256GB", "白色，256GB"),
    ("数量：1；深灰【柔软】；40×60厘米", "深灰【柔软】；40×60厘米"),
    ("qty x1, 蓝色, 512GB", "蓝色, 512GB"),
    ("已选：标准版【附支架】，尺寸：20cm", "标准版【附支架】，尺寸：20cm"),
])
@pytest.mark.parametrize("fake", [False, True])
def test_selected_sku_row_maps_generic_attributes_without_a_model_label(row, value, fake):
    result = _run([row], None if fake else {"fields": [_field("product_model", value, row)]})
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["model"]["evidence"]
    assert len(result["fields"]) == 9
    assert not any("补充完整规格" in warning for warning in result["warnings"])


@pytest.mark.parametrize("value", [_CARPET_VALUE, "繁星【升级防水】", "140*200CM"])
def test_truncated_title_does_not_block_a_visible_continuous_selected_attribute(value):
    title = "布迪思地毯客厅新款2024轻奢高级沙发地垫 繁星【..."
    result = _run([title, _CARPET_ROW], {"fields": [_field("product_model", value, value, block=2)]})
    assert result["fields"]["model"] == {"value": value, "evidence": [{"fileId": "f1", "quote": value}]}


@pytest.mark.parametrize("row,value", [
    ("商品名称：地毯繁星【升级防水】 140*200CM", "繁星【升级防水】"),
    ("繁星【升级防水】，140*200CM", "繁星【升级防水】"),
    ("数量 x1, 234.00", "234.00"),
    ("数量 x1, 实付：234.00, 256GB", "256GB"),
    ("数量x1，实付234.00，256GB", "实付234.00"),
    ("数量x1，订单号123456，256GB", "订单号123456"),
    ("数量 x1, ￥234.00, 256GB", "256GB"),
    ("数量 x1, 2026-10-19, 256GB", "256GB"),
    ("数量 x1, 订单编号：12345678, 256GB", "12345678"),
    ("数量 x1, 合成旗舰店【官方】, 256GB", "合成旗舰店【官方】"),
    ("数量 x1, 合成店【官方】, 256GB", "合成店【官方】"),
    ("数量 x1, 电话：13900000000, 256GB", "256GB"),
    ("数量x1，电话：13900000000，规格：256GB", "256GB"),
    ("数量 x1, 客服13900000000, 256GB", "256GB"),
    ("数量 x1, 姓名：合成人, 256GB", "256GB"),
    (_CARPET_ROW, "1"), (_CARPET_ROW, "140"), (_CARPET_ROW, "升级防水"),
    (_CARPET_ROW, "繁星140*200CM"), (_CARPET_ROW, "数量 ×1"),
    ("数量 x1", "1"),
])
def test_unlabelled_sku_rule_does_not_promote_title_price_date_store_private_text_or_quantity(row, value):
    result = _run([row], {"fields": [_field("product_model", value, row)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_detached_quantity_does_not_authorize_an_arbitrary_adjacent_title():
    result = _run(["数量 ×1", "商品名称：繁星【升级防水】，140*200CM"], {"fields": [
        _field("product_model", "繁星【升级防水】", "繁星【升级防水】", block=2)]})
    assert result["fields"]["model"]["value"] is None


def test_selected_sku_still_checks_file_block_and_continuous_quote():
    result = _run([_CARPET_ROW], {"fields": [_field("product_model", "繁星【升级防水】",
        "繁星【升级防水】", file="unrequested-file")]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    result = _run([_CARPET_ROW], {"fields": [_field("product_model", "繁星【升级防水】",
        "繁星【升级防水】", alternatives=[dict(value="繁星【升级防水】",
                                             **_part("繁星【升级防水】", file="forged-file"))])]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("second", ["数量×1，山岚【加厚】，140*200CM", "数量×1，繁星【升级防水】，160*230CM"])
def test_different_selected_style_or_size_across_files_is_conflict_even_if_llm_takes_first(second):
    result = _run({"f1": [_CARPET_ROW], "f2": [second]}, {"fields": [
        _field("product_model", "繁星【升级防水】", "繁星【升级防水】"
    )]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("冲突" in warning for warning in result["warnings"])


@pytest.mark.parametrize("first,second,value", [
    ("数量x1，蓝色，8GB", "数量x1，蓝色，128GB", "蓝色，8GB"),
    ("数量x1，蓝色，20*40CM", "数量x1，蓝色，120*40CM", "蓝色，20*40CM"),
])
def test_selected_capacity_or_dimension_different_numeric_values_are_not_string_extensions(first, second, value):
    result = _run({"f1": [first], "f2": [second]}, {"fields": [_field("product_model", value, value)]})
    assert result["fields"]["model"]["value"] is None
    assert any("冲突" in warning for warning in result["warnings"])


def test_same_sku_different_quantities_do_not_create_conflict():
    result = _run({"f1": [_CARPET_ROW], "f2": [_CARPET_ROW.replace("×1", "×2")]}, {"fields": [
        _field("product_model", _CARPET_VALUE, _CARPET_VALUE)]})
    assert result["fields"]["model"]["value"] == _CARPET_VALUE
    assert not any("冲突" in warning for warning in result["warnings"])


@pytest.mark.parametrize("second", ["数量×1，繁星【升级防水】", "数量×1，140*200CM"])
def test_shorter_or_complementary_selected_attribute_does_not_create_false_conflict(second):
    result = _run({"f1": [_CARPET_ROW], "f2": [second]}, {"fields": [
        _field("product_model", "繁星【升级防水】", "繁星【升级防水】"
    )]})
    assert result["fields"]["model"]["value"] == "繁星【升级防水】"
    assert not any("冲突" in warning for warning in result["warnings"])


def test_unlabelled_sku_support_does_not_make_labelled_x1_and_x12_models_compatible():
    result = _run({"f1": ["型号：X1"], "f2": ["型号：X12"]}, {"fields": [_field("product_model", "X1")]})
    assert result["fields"]["model"]["value"] is None
    assert any("冲突" in warning for warning in result["warnings"])


def test_long_selected_row_keeps_one_complete_visible_attribute_without_truncation():
    first = "晨雾【耐磨款】"
    row = "数量x1，" + first + "，" + "尺寸描述【" + "适用于合成测试区域" * 12 + "】"
    result = _run([row])
    assert result["fields"]["model"]["value"] == first
    assert first in result["fields"]["model"]["evidence"][0]["quote"]


@pytest.mark.parametrize("wrapped", [False, True])
def test_selected_sku_candidate_is_explicitly_confirmed_and_survives_reload(client, create_item, wrapped):
    item = create_item(name="用户原始档案", model="手填旧规格")
    container = client.app.state.container
    file, current = container.upload_service.upload("user_a", item["id"], item["revision"],
                                                   "receipt", "已选规格订单.png", png_bytes())
    lines = (["商品标题已截断...", "数量×1，合成耳罩【", "¥30.00", "黑色】1对"] if wrapped else
             ["商品标题已截断...", _CARPET_ROW])
    expected = "合成耳罩【黑色】1对" if wrapped else _CARPET_VALUE
    quote = lines[1] if wrapped else _CARPET_VALUE
    container.extraction_service._ocr = Ocr(lines)

    def payload(user):
        evidence_id = user["text_blocks"][1]["evidence_id"]
        return {"fields": [_field("product_model", expected, quote, block=2, file=evidence_id)]}

    container.extraction_service._extractor = _provider(payload)
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(),
                           json={"expectedRevision": current.revision, "fileIds": [file.id]})
    assert response.status_code == 202
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    assert job["result"]["fields"]["model"]["value"] == expected
    assert len(job["result"]["fields"]["model"]["evidence"]) == (2 if wrapped else 1)
    before = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert before["model"] == "手填旧规格" and before["revision"] == current.revision
    fields = {key: before[key] for key in ("name", "model", "category", "merchant", "priceInCents",
                                           "purchaseDate", "quote", "duration", "deadline")}
    fields["model"] = expected
    response = client.post(f"/api/v1/items/{item['id']}/confirm", headers=idem(), json={
        "expectedRevision": before["revision"], "fields": fields, "extractionJobId": job["id"],
        "usedSuggestionFields": ["model"]})
    assert response.status_code == 200
    saved = response.json()["data"]
    assert saved["model"] == expected and saved["status"] == "confirmed"
    assert ASGIClient.from_settings(container.settings).get(f"/api/v1/items/{item['id']}").json()["data"] == saved


@pytest.mark.parametrize("line,value", [
    ("数量 ×1，30W超小冰快充", "30W超小冰快充"),
    ("数量：1 颜色：暗紫色 版本：256GB", "暗紫色 256GB"),
    ("数量：1 颜色：洗手机套装", "洗手机套装"),
    ("数量：2 功率：65瓦小型快充", "65瓦小型快充"),
])
def test_inline_attribute_labels_and_power_are_verified_without_guessing(line, value):
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["model"]["evidence"] == [{"fileId": "f1", "quote": line}]


@pytest.mark.parametrize("attribute", ["白,耳机架套餐", "香草*2", "薄荷×3", "256GB"])
def test_immediate_quantity_context_supports_a_short_selected_attribute(attribute):
    result = _run(["×1", attribute], {"fields": [_field("product_model", attribute, attribute, block=2)]})
    candidate = result["fields"]["model"]
    assert candidate["value"] == attribute
    assert candidate["evidence"] == [{"fileId": "f1", "quote": attribute}, {"fileId": "f1", "quote": "×1"}]


@pytest.mark.parametrize("attribute", ["商品名称：合成耳机", "合成旗舰店", "实付234.00", "订单号123456",
    "姓名：合成人，白色", "电话13900000000，白色", "2026-10-19", "234.00", "Apple iPhone 14 Pro Max 256GB",
    "布迪思客厅地毯新品140*200CM"])
def test_quantity_context_does_not_promote_title_store_price_date_or_private_attributes(attribute):
    result = _run(["×1", attribute], {"fields": [_field("product_model", attribute, attribute, block=2)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("separator", [[], ["¥32.30"]])
def test_unclosed_sku_bracket_can_continue_only_with_separately_sourced_tail(separator):
    head, tail, value = "数量 ×1, 合成配件【", "黑色】1对", "合成配件【黑色】1对"
    result = _run([head, *separator, tail], {"fields": [_field("product_model", value, head)]})
    assert result["fields"]["model"] == {"value": value, "evidence": [
        {"fileId": "f1", "quote": head}, {"fileId": "f1", "quote": tail}]}
    assert not any(reference["quote"] == value for reference in result["fields"]["model"]["evidence"])


@pytest.mark.parametrize("middle,tail", [
    (["¥32.30", "¥20.00"], "黑色】1对"),
    (["支持七天退货"], "黑色】1对"),
    (["姓名：合成人"], "黑色】1对"),
    (["商品名称：另一件商品"], "黑色】1对"),
    ([], "电话13900000000】1对"),
    ([], "姓名合成人】1对"),
    ([], "电话01012345678】1对"),
    ([], "价格100.00】1对"),
    ([], "01012345678】1对"),
    ([], "100.00】1对"),
    ([], "订单号123456】1对"),
    ([], "黑色）1对"),
])
def test_wrapped_sku_does_not_cross_unrelated_or_private_blocks_or_mismatched_brackets(middle, tail):
    head = "数量 ×1, 合成配件【"
    result = _run([head, *middle, tail], {"fields": [_field("product_model", "合成配件【黑色】1对", head)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_wrapped_sku_does_not_borrow_a_tail_from_another_image_or_wrong_order():
    head, tail, value = "数量 ×1, 合成配件【", "黑色】1对", "合成配件【黑色】1对"
    result = _run({"f1": [head], "f2": [tail]}, {"fields": [_field("product_model", value, head)]})
    assert result["fields"]["model"]["value"] is None
    result = _run([tail, head], {"fields": [_field("product_model", value, head, block=2)]})
    assert result["fields"]["model"]["value"] is None


@pytest.mark.parametrize("value", ["P2翠湖绿", "P2翠湖绿（4"])
def test_incomplete_variant_suffix_preserves_only_the_complete_visible_code_colour(value):
    line = "数量 ×1，P2翠湖绿（4"
    result = _run([line], {"fields": [_field("product_model", value, "P2翠湖绿（4")]})
    assert result["fields"]["model"]["value"] == "P2翠湖绿"
    assert "4G" not in result["fields"]["model"]["value"]


def test_incomplete_variant_suffix_cannot_be_completed_by_the_model():
    result = _run(["数量 ×1，P2翠湖绿（4"], {"fields": [_field("product_model", "P2翠湖绿（4G）", "P2翠湖绿（4")]})
    assert result["fields"]["model"]["value"] is None


def test_different_visible_power_or_inline_capacity_values_still_conflict():
    for first, second, value in [("数量×1，30W快充", "数量×1，65W快充", "30W快充"),
                                 ("数量：1 颜色：紫色 版本：8GB", "数量：1 颜色：紫色 版本：128GB", "紫色 8GB")]:
        result = _run({"f1": [first], "f2": [second]}, {"fields": [_field("product_model", value, first)]})
        assert result["fields"]["model"]["value"] is None
        assert any("冲突" in warning for warning in result["warnings"])
