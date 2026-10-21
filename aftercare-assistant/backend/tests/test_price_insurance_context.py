"""A price-insurance description must retain its exact adjacent heading."""

from pathlib import Path

import pytest

from buycare.modules.extraction.service import ExtractionService
from tests.test_model_policy_candidates import Ocr, _part, _policy, _provider, _run


@pytest.mark.parametrize("label", ["保价险", "价保险", "价保保险"])
def test_exact_adjacent_insurance_heading_is_a_separate_real_reference(label):
    description = "商品降价赔付差额"
    result = _run([label, description], {"fields": [], "policies": [
        _policy([_part(description, 2)], kind="price_protection")]})
    assert result["fields"]["quote"] == {"value": label + "\n" + description, "evidence": [
        {"fileId": "f1", "quote": label}, {"fileId": "f1", "quote": description}]}


@pytest.mark.parametrize("before", ["七天价保", "商品降价怎么办？", "客服", "尚未购买保价险", "保价险（详情）"])
def test_only_an_exact_insurance_label_is_added(before):
    description = "商品降价赔付差额"
    result = _run([before, description], {"fields": [], "policies": [
        _policy([_part(description, 2)], kind="price_protection")]})
    assert result["fields"]["quote"] == {"value": description, "evidence": [{"fileId": "f1", "quote": description}]}


def test_insurance_label_does_not_cross_an_unrelated_block_or_image():
    description = "商品降价赔付差额"
    result = _run(["保价险", "其他服务", description], {"fields": [], "policies": [
        _policy([_part(description, 3)], kind="price_protection")]})
    assert result["fields"]["quote"]["value"] == description
    result = _run({"f1": ["保价险"], "f2": [description]}, {"fields": [], "policies": [
        _policy([_part(description, file="f2")], kind="price_protection")]})
    assert result["fields"]["quote"] == {"value": description, "evidence": [{"fileId": "f2", "quote": description}]}


def test_existing_insurance_heading_and_condition_positions_are_preserved_without_duplicates():
    label, description, condition = "保价险", "商品降价赔付差额", "以保险条款和承保范围为准"
    payload = {"fields": [], "policies": [_policy([_part(label), _part(description, 2)],
                                                    [_part(condition, 3)], kind="price_protection")]}
    result = ExtractionService(Ocr([label, description, condition]), _provider(payload)).run("d1", [("f1", Path("unused.png"))])
    policy = result.policy_candidates[0]
    assert [part.quote for part in policy.statements] == [label, description]
    assert [part.quote for part in policy.conditions] == [condition]
    mapped = _run([label, description, condition], payload)
    assert mapped["fields"]["quote"]["value"] == "\n".join([label, description, condition])
    assert len(mapped["fields"]["quote"]["evidence"]) == 3


def test_added_heading_does_not_move_or_merge_separately_sourced_conditions():
    label, description, condition = "保价险", "商品降价赔付差额", "以保险条款和承保范围为准"
    payload = {"fields": [], "policies": [_policy([_part(description, 2)], [_part(condition, 3)], kind="price_protection")]}
    result = ExtractionService(Ocr([label, description, condition]), _provider(payload)).run("d1", [("f1", Path("unused.png"))])
    policy = result.policy_candidates[0]
    assert [part.quote for part in policy.statements] == [label, description]
    assert [part.quote for part in policy.conditions] == [condition]


def test_non_price_policy_does_not_borrow_an_insurance_heading():
    result = _run(["保价险", "支持七天退货"], {"fields": [], "policies": [
        _policy([_part("支持七天退货", 2)], kind="return")]})
    assert result["fields"]["quote"]["value"] == "支持七天退货"
