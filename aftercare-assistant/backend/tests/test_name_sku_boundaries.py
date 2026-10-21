"""Name versus selected attributes: real parser/core/HTTP mapping, zero network."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import idem
from tests.test_model_policy_candidates import _field, _run


@pytest.fixture(autouse=True)
def forbid_remote_requests(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("name/SKU regressions must not call a remote provider")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)


@pytest.mark.parametrize("label,value", [
    ("颜色", "黑色"), ("色号", "A01"), ("款式", "基础款"), ("版本", "标准版"),
    ("容量", "256GB"), ("功率", "30W"), ("尺寸", "140*200CM"), ("尺码", "XL"),
    ("材质", "纯棉"), ("套餐", "耳机架套餐"),
])
def test_explicit_attribute_role_does_not_require_a_quantity_prefix(label, value):
    line = f"{label}：{value}"
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"] == {"value": value, "evidence": [{"fileId": "f1", "quote": line}]}
    assert len(result["fields"]) == 9


@pytest.mark.parametrize("line,value", [
    ("已选：黑色", "黑色"), ("已选 黑色", "黑色"),
    ("数量 ×1，黑色", "黑色"), ("数量 ×1 黑色", "黑色"),
    ("×1 ABC", "ABC"), ("数量 ×1 ABC", "ABC"),
    ("已选 ABC", "ABC"), ("已选：WH-1000XM5", "WH-1000XM5"),
])
def test_clear_selection_context_accepts_a_colour_or_short_literal_code(line, value):
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["model"]["evidence"] == [{"fileId": "f1", "quote": line}]


def test_ordinary_phone_watch_product_words_are_not_a_contact_field():
    line, value = "数量 ×1，电话手表款【绿色】", "电话手表款【绿色】"
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"] == {"value": value, "evidence": [{"fileId": "f1", "quote": line}]}


@pytest.mark.parametrize("line,value", [
    ("商品名称：合成蓝牙耳机WH-1000XM5", "WH-1000XM5"),
    ("Apple iPhone 14 Pro Max 256GB", "Apple iPhone 14 Pro Max 256GB"),
    ("WH-1000XM5", "WH-1000XM5"), ("ABC", "ABC"), ("黑色", "黑色"), ("30W", "30W"),
])
def test_no_selection_context_does_not_authorize_a_bare_title_code_or_colour(line, value):
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("line,value", [
    ("已选：￥299.00", "299.00"), ("已选：2026-10-20", "2026-10-20"),
    ("数量 ×1，电话13900000000", "电话13900000000"),
    ("数量 ×1，电话01012345678", "电话01012345678"),
    ("数量 ×1，订单号123456，256GB", "256GB"),
])
def test_selection_marker_does_not_make_prices_dates_or_private_fields_a_model(line, value):
    result = _run([line], {"fields": [_field("product_model", value, line)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("field", [
    _field("product_model", "黑色", "白色"),
    _field("product_model", "白色", "颜色：黑色"),
    _field("product_model", "黑色", "颜色：黑色", file="unrequested-file"),
])
def test_attribute_label_does_not_relax_actual_value_quote_or_file_checks(field):
    result = _run(["颜色：黑色"], {"fields": [field]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_equal_block_ids_in_another_file_cannot_substantiate_the_wrong_colour():
    result = _run({"f1": ["颜色：黑色"], "f2": ["颜色：白色"]}, {"fields": [
        _field("product_model", "黑色", "颜色：黑色", file="f2")]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("first,second,value", [
    ("颜色：黑色", "颜色：白色", "黑色"),
    ("已选：ABC", "已选：DEF", "ABC"),
])
def test_same_role_conflict_remains_unknown_even_if_provider_selects_the_first(first, second, value):
    result = _run({"f1": [first], "f2": [second]}, {"fields": [_field("product_model", value, first)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("冲突" in warning for warning in result["warnings"])


@pytest.mark.parametrize("line,value", [("已选：黑色", "黑色"), ("功率：30W", "30W"),
                                         ("数量 ×1，30W超小冰快充", "30W超小冰快充")])
def test_same_name_and_model_from_only_a_sku_source_keeps_model_and_demotes_name(line, value):
    result = _run([line], {"fields": [_field("product_name", value, line), _field("product_model", value, line)]})
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["model"]["evidence"]
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    assert result["warnings"]


def test_a_visible_title_does_not_authorize_a_different_name_copied_from_sku():
    lines, value = ["商品名称：合成USB-C充电器", "数量 ×1，30W超小冰快充"], "30W超小冰快充"
    result = _run(lines, {"fields": [_field("product_name", value, lines[1], block=2),
                                    _field("product_model", value, lines[1], block=2)]})
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    # The backend must not invent a replacement from another block.
    assert result["fields"]["name"]["value"] != "合成USB-C充电器"


def test_equal_values_with_independent_explicit_title_and_model_sources_are_valid():
    lines, value = ["商品名称：X1", "型号：X1"], "X1"
    result = _run(lines, {"fields": [_field("product_name", value, lines[0]),
                                    _field("product_model", value, lines[1], block=2)]})
    assert result["fields"]["name"] == {"value": value, "evidence": [{"fileId": "f1", "quote": lines[0]}]}
    assert result["fields"]["model"] == {"value": value, "evidence": [{"fileId": "f1", "quote": lines[1]}]}


def test_same_block_explicit_name_and_model_can_legitimately_have_equal_values():
    line, value = "商品名称：X1；型号：X1", "X1"
    result = _run([line], {"fields": [_field("product_name", value, line), _field("product_model", value, line)]})
    assert result["fields"]["name"]["value"] == value
    assert result["fields"]["model"]["value"] == value
    assert result["fields"]["name"]["evidence"] and result["fields"]["model"]["evidence"]


def test_shared_words_are_not_the_same_as_duplicate_name_and_model_values():
    lines = ["商品名称：合成30W USB-C充电器", "功率：30W"]
    result = _run(lines, {"fields": [_field("product_name", "合成30W USB-C充电器", lines[0]),
                                    _field("product_model", "30W", lines[1], block=2)]})
    assert result["fields"]["name"]["value"] == "合成30W USB-C充电器"
    assert result["fields"]["model"]["value"] == "30W"


def test_invalid_model_does_not_remove_a_supported_equal_product_name():
    line, value = "商品名称：WH-1000XM5", "WH-1000XM5"
    result = _run([line], {"fields": [_field("product_name", value, line), _field("product_model", value, line)]})
    assert result["fields"]["name"]["value"] == value
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_explicit_manual_equal_name_and_model_are_saved_without_ai_cleanup(client, create_item):
    item = create_item(name="人工初始名称", model="")
    fields = {name: item[name] for name in ("name", "model", "category", "merchant", "priceInCents",
                                           "purchaseDate", "quote", "duration", "deadline")}
    fields["name"] = fields["model"] = "黑色"
    response = client.post(f"/api/v1/items/{item['id']}/confirm", headers=idem(), json={
        "expectedRevision": item["revision"], "fields": fields, "usedSuggestionFields": []})
    assert response.status_code == 200, response.text
    saved = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert saved["name"] == saved["model"] == "黑色"
    assert saved["status"] == "confirmed" and saved["revision"] == item["revision"] + 1


@pytest.mark.parametrize("phone", ["13900000000", "01012345678"])
def test_valid_attribute_value_cannot_expose_an_unrelated_contact_in_its_quote(phone):
    line = f"颜色：黑色 电话：{phone}"
    result = _run([line], {"fields": [_field("product_model", "黑色", line)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert all(phone not in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote", ["颜色：黑色", "黑色"])
def test_a_clean_literal_attribute_quote_is_still_usable_in_a_mixed_ocr_block(quote):
    line = "颜色：黑色 电话：13900000000"
    result = _run([line], {"fields": [_field("product_model", "黑色", quote)]})
    assert result["fields"]["model"] == {"value": "黑色", "evidence": [{"fileId": "f1", "quote": quote}]}
    assert not any("13900000000" in reference["quote"] for reference in result["fields"]["model"]["evidence"])


def test_colour_and_material_in_one_selected_row_are_complementary_attributes():
    line = "数量 ×1 颜色：黑色 材质：纯棉"
    result = _run([line], {"fields": [_field("product_model", "黑色 纯棉", line)]})
    assert result["fields"]["model"] == {"value": "黑色 纯棉", "evidence": [{"fileId": "f1", "quote": line}]}
    assert not any("冲突" in warning for warning in result["warnings"])


def test_separately_labelled_colour_and_material_do_not_conflict_or_forge_references():
    lines = ["颜色：黑色", "材质：纯棉"]
    result = _run(lines, {"fields": [_field("product_model", "黑色", lines[0])]})
    assert result["fields"]["model"] == {"value": "黑色", "evidence": [{"fileId": "f1", "quote": lines[0]}]}
    assert not any("冲突" in warning for warning in result["warnings"])


def test_distinct_complete_ascii_codes_do_not_become_compatible_by_prefix():
    result = _run({"f1": ["已选：ABC"], "f2": ["已选：ABCD"]}, {"fields": [
        _field("product_model", "ABC", "已选：ABC")]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("冲突" in warning for warning in result["warnings"])


@pytest.mark.parametrize("quote", ["已选：ABCD", "ABC"])
def test_a_literal_substring_is_not_a_complete_different_ascii_model_code(quote):
    result = _run(["已选：ABCD"], {"fields": [_field("product_model", "ABC", quote)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_matching_complete_ascii_codes_can_still_share_only_their_actual_references():
    result = _run({"f1": ["已选：ABC"], "f2": ["已选：ABC"]}, {"fields": [
        _field("product_model", "ABC", "已选：ABC")]})
    assert result["fields"]["model"]["value"] == "ABC"
    assert result["fields"]["model"]["evidence"] == [
        {"fileId": "f1", "quote": "已选：ABC"}, {"fileId": "f2", "quote": "ABC"}]
