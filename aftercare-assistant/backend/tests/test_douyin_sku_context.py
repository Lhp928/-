"""Douyin-style visible SKU fragments: real parser/core/HTTP, synthetic OCR only."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import idem
from tests.support import ASGIClient, png_bytes
from tests.test_model_policy_candidates import Ocr, _field, _provider, _run


_TITLE = "觅声白羊座 Pro 四模无线头..."
_HEAD = "天启白-无线版【53mm强钕磁动圈"
_TAIL = "| 炬芯电竞芯片 | 2000..."
_VISIBLE_SKU = "天启白-无线版"


@pytest.fixture(autouse=True)
def forbid_remote_requests(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Douyin SKU regressions must not call a remote provider")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)


def _assert_original_references(candidate, texts):
    by_file = texts if isinstance(texts, dict) else {"f1": texts}
    assert candidate["evidence"]
    for reference in candidate["evidence"]:
        assert reference["fileId"] in by_file
        assert reference["quote"]
        assert any(reference["quote"] in line for line in by_file[reference["fileId"]])


@pytest.mark.parametrize("lines", [
    [_TITLE, "×1", _HEAD, _TAIL],
    [_TITLE, _HEAD, "×1"],
    [_TITLE, _HEAD, _TAIL, "×1"],
    [_TITLE, _HEAD, "¥195.00", "×1"],
    [_TITLE, "¥539.00", _HEAD, "x1", _TAIL],
])
def test_visible_colour_version_survives_detached_quantity_and_cutoff_technical_line(lines):
    block = lines.index(_HEAD) + 1
    result = _run(lines, {"fields": [
        _field("product_name", _TITLE, _TITLE),
        _field("product_model", _VISIBLE_SKU, _HEAD, block=block),
    ]})
    assert result["fields"]["name"]["value"] == _TITLE
    assert result["fields"]["model"]["value"] == _VISIBLE_SKU
    assert result["fields"]["name"]["value"] != result["fields"]["model"]["value"]
    assert len(result["fields"]) == 9
    _assert_original_references(result["fields"]["model"], lines)
    assert all("2000" not in reference["quote"] for reference in result["fields"]["model"]["evidence"])


def test_independent_product_title_can_contextualize_a_clear_colour_version_without_quantity():
    lines = ["商品标题：" + _TITLE, _HEAD, _TAIL]
    result = _run(lines, {"fields": [
        _field("product_name", _TITLE, lines[0]),
        _field("product_model", _VISIBLE_SKU, _HEAD, block=2),
    ]})
    assert result["fields"]["name"]["value"] == _TITLE
    assert result["fields"]["model"]["value"] == _VISIBLE_SKU
    _assert_original_references(result["fields"]["model"], lines)


@pytest.mark.parametrize("head,value", [
    ("曜石黑-有线版【40mm声学单元", "曜石黑-有线版"),
    ("晨雾蓝-标准版【独立声学腔体", "晨雾蓝-标准版"),
])
def test_sku_context_is_generic_and_does_not_depend_on_the_reported_product_words(head, value):
    lines = ["合成四模头戴耳机...", head, "×1"]
    result = _run(lines, {"fields": [
        _field("product_name", lines[0], lines[0]),
        _field("product_model", value, head, block=2),
    ]})
    assert result["fields"]["model"]["value"] == value
    _assert_original_references(result["fields"]["model"], lines)


@pytest.mark.parametrize("value", [_VISIBLE_SKU, _HEAD])
def test_open_bracket_value_keeps_only_the_complete_visible_prefix(value):
    # The reported real OCR order: title, price, open SKU, detached quantity,
    # then a visibly unfinished technical continuation. No screenshot is kept.
    lines = [_TITLE, "¥539.00", _HEAD, "x1", _TAIL]
    result = _run(lines, {"fields": [_field("product_model", value, _HEAD, block=3)]})
    assert result["fields"]["model"]["value"] == _VISIBLE_SKU
    assert "2000" not in result["fields"]["model"]["value"]
    assert "】" not in result["fields"]["model"]["value"]
    _assert_original_references(result["fields"]["model"], lines)


@pytest.mark.parametrize("title", [
    "Apple iPhone 14 Pro Max 256GB",
    "合成四模无线头戴耳机 53mm强钕磁动圈",
    "合成白羊座 Pro 无线耳机升级版",
])
def test_a_quantity_near_an_ordinary_title_does_not_turn_the_title_into_a_sku(title):
    result = _run([title, "×1"], {"fields": [
        _field("product_name", title, title), _field("product_model", title, title),
    ]})
    assert result["fields"]["name"]["value"] == title
    assert result["fields"]["model"] == {"value": None, "evidence": []}


@pytest.mark.parametrize("change", ["missing_quote", "empty_quote", "wrong_quote", "wrong_file"])
def test_order_context_does_not_replace_the_candidates_own_actual_source_reference(change):
    field = _field("product_model", _VISIBLE_SKU, _HEAD, block=2)
    if change == "missing_quote":
        field.pop("quote")
    elif change == "empty_quote":
        field["quote"] = ""
    elif change == "wrong_quote":
        field["quote"] = "天启白-有线版"
    else:
        field["source_evidence_id"] = "unrequested-file"
    result = _run([_TITLE, _HEAD, _TAIL, "×1"], {"fields": [field]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_an_open_sku_cannot_borrow_a_closing_fragment_from_another_image():
    texts = {"f1": [_TITLE, _HEAD, "×1"], "f2": ["黑色】1对"]}
    result = _run(texts, {"fields": [
        _field("product_model", _HEAD + "黑色】1对", _HEAD, block=2),
    ]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_an_unlabelled_sku_does_not_borrow_quantity_context_from_another_image():
    texts = {"f1": [_TITLE, _HEAD], "f2": ["×1"]}
    result = _run(texts, {"fields": [_field("product_model", _VISIBLE_SKU, _HEAD, block=2)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_a_bare_colour_version_without_a_title_or_quantity_remains_unverified():
    result = _run([_HEAD], {"fields": [_field("product_model", _VISIBLE_SKU, _HEAD)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_a_clear_variant_shape_does_not_authorize_a_private_whole_block_quote():
    private_line = _HEAD + " 电话13900000000"
    lines = [_TITLE, private_line, "×1"]
    result = _run(lines, {"fields": [_field("product_model", _VISIBLE_SKU, private_line, block=2)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert all("13900000000" not in warning for warning in result["warnings"])


@pytest.mark.parametrize("private_tail", ["姓名：合成人】", "电话01012345678】"])
def test_an_open_sku_cannot_join_an_adjacent_private_fragment(private_tail):
    head = "天启白-无线版【"
    lines = [_TITLE, head, private_tail, "×1"]
    result = _run(lines, {"fields": [
        _field("product_model", head + private_tail, head, block=2),
    ]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert not any("01012345678" in warning or "合成人" in warning for warning in result["warnings"])


def test_the_model_cannot_complete_invisible_bracket_text_or_the_cutoff_number():
    lines = [_TITLE, _HEAD, _TAIL, "×1"]
    invented = "天启白-无线版【53mm强钕磁动圈 | 炬芯电竞芯片 | 2000mAh】"
    result = _run(lines, {"fields": [_field("product_model", invented, _HEAD, block=2)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}


def test_different_clear_colour_versions_across_images_are_not_first_candidate_wins():
    other = "曜石黑-无线版【53mm强钕磁动圈"
    texts = {"f1": [_TITLE, _HEAD, "×1"], "f2": [_TITLE, other, "×1"]}
    result = _run(texts, {"fields": [_field("product_model", _VISIBLE_SKU, _HEAD, block=2)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("冲突" in warning for warning in result["warnings"])


def test_a_name_copied_from_only_the_sku_is_not_invented_from_the_visible_title():
    lines = [_TITLE, _HEAD, "×1"]
    result = _run(lines, {"fields": [
        _field("product_name", _VISIBLE_SKU, _HEAD, block=2),
        _field("product_model", _VISIBLE_SKU, _HEAD, block=2),
    ]})
    assert result["fields"]["model"]["value"] == _VISIBLE_SKU
    assert result["fields"]["name"] == {"value": None, "evidence": []}


def test_distinct_title_and_visible_sku_are_only_saved_after_confirmation_and_survive_reload(client, create_item):
    item = create_item(name="人工初始名称", model="人工初始规格")
    container = client.app.state.container
    uploaded, current = container.upload_service.upload(
        "user_a", item["id"], item["revision"], "receipt", "合成抖音订单.png", png_bytes())
    lines = [_TITLE, _HEAD, _TAIL, "×1"]
    container.extraction_service._ocr = Ocr(lines)

    def payload(user):
        file = user["text_blocks"][0]["evidence_id"]
        return {"fields": [
            _field("product_name", _TITLE, _TITLE, file=file),
            _field("product_model", _VISIBLE_SKU, _HEAD, block=2, file=file),
        ]}

    container.extraction_service._extractor = _provider(payload)
    response = client.post(f"/api/v1/items/{item['id']}/extractions", headers=idem(), json={
        "expectedRevision": current.revision, "fileIds": [uploaded.id]})
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/extractions/{response.json()['data']['id']}").json()["data"]
    assert job["status"] == "succeeded"
    candidates = job["result"]["fields"]
    assert candidates["name"]["value"] == _TITLE
    assert candidates["model"]["value"] == _VISIBLE_SKU
    before = client.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert before["name"] == "人工初始名称" and before["model"] == "人工初始规格"
    assert before["revision"] == current.revision
    fields = {key: before[key] for key in ("name", "model", "category", "merchant", "priceInCents",
                                           "purchaseDate", "quote", "duration", "deadline")}
    fields.update(name=candidates["name"]["value"], model=candidates["model"]["value"])
    confirmed = client.post(f"/api/v1/items/{item['id']}/confirm", headers=idem(), json={
        "expectedRevision": before["revision"], "fields": fields, "extractionJobId": job["id"],
        "usedSuggestionFields": ["name", "model"]})
    assert confirmed.status_code == 200, confirmed.text
    reloaded = ASGIClient.from_settings(container.settings)
    saved = reloaded.get(f"/api/v1/items/{item['id']}").json()["data"]
    assert saved["name"] == _TITLE and saved["model"] == _VISIBLE_SKU
    assert saved["status"] == "confirmed" and saved["revision"] == before["revision"] + 1


@pytest.mark.parametrize("lines,value", [
    ([_TITLE, "天启白-无线版【53mm强钕磁动圈】", "×1"], "天启白-无线版【53mm强钕磁动圈】"),
    ([_TITLE, _VISIBLE_SKU, "×1"], _VISIBLE_SKU),
    (["商品标题：" + _TITLE, "¥539.00", _HEAD], _VISIBLE_SKU),
])
def test_complete_plain_or_title_contextualized_choice_keeps_its_actual_visible_value(lines, value):
    block = 3 if lines[0].startswith("商品标题：") else 2
    quote = lines[block - 1]
    result = _run(lines, {"fields": [_field("product_model", value, quote, block=block)]})
    assert result["fields"]["model"]["value"] == value
    _assert_original_references(result["fields"]["model"], lines)


@pytest.mark.parametrize("first,second", [
    ("天启白-无线版【256GB】", "曜石黑-无线版【256GB】"),
    ("天启白-无线版【30W】", "天启白-有线版【30W】"),
])
def test_equal_measurements_do_not_hide_different_complete_colour_or_version_choices(first, second):
    texts = {"f1": [first, "×1"], "f2": [second, "×1"]}
    result = _run(texts, {"fields": [_field("product_model", first, first)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
    assert any("冲突" in warning for warning in result["warnings"])


def test_a_pipe_led_gift_group_is_not_a_technical_continuation_authorizing_another_sku():
    lines = [_HEAD, "| 赠品：合成键盘", "×1"]
    result = _run(lines, {"fields": [_field("product_model", _VISIBLE_SKU, _HEAD)]})
    assert result["fields"]["model"] == {"value": None, "evidence": []}
