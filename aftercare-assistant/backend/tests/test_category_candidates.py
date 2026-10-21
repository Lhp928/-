"""Category inference stays separate from OCR facts and requires source review."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from app.integrations.extraction_pipeline import run_extraction
from app.schemas.item import Category
from buycare.adapters.llm.fake import FakeExtractionProvider
from buycare.adapters.ocr.deepseek_vision import DeepSeekVisionOcrProvider
from buycare.modules.extraction.domain import (
    ALL_FIELD_NAMES, OCR_CATEGORY_NAMES, CandidateValue, ExtractionResult,
    OcrResult, TextBlock,
)


def _block(evidence_id, text, block_id="b1"):
    return TextBlock(evidence_id, block_id, text, (0, 0, 100, 100), 0, 100, 100, "synthetic")


class Ocr:
    def __init__(self, categories, *, quotes=None, products=None, mutation=None):
        self.categories = categories
        self.quotes = quotes or {}
        self.products = products or {}
        self.mutation = mutation

    def recognize(self, path, evidence_id):
        product = self.products.get(evidence_id, "合成手机X1")
        blocks = [_block(evidence_id, "商品名称：" + product),
                  _block(evidence_id, "实付金额：0.00", "amount"),
                  _block(evidence_id, "商家：合成商店", "merchant")]
        category = self.categories.get(evidence_id)
        hint = CandidateValue(category, evidence_id, "b1", self.quotes.get(evidence_id, product)) if category is not None else None
        result = OcrResult(evidence_id, blocks, hint)
        return self.mutation(result) if self.mutation else result


def _run(ocr, *, count=1, extractor=None):
    return run_extraction("category-item", [(f"file-{index}", Path("synthetic.png")) for index in range(count)],
                          ocr, extractor or FakeExtractionProvider())


def test_metadata_primitive_roundtrip_and_legacy_records():
    hint = CandidateValue("数码", "file-0", "b1", "合成手机X1")
    ocr = OcrResult("file-0", [_block("file-0", "合成手机X1")], hint)
    assert OcrResult.from_primitive(json.loads(json.dumps(ocr.to_primitive()))) == ocr
    extraction = ExtractionResult("item", ["file-0"], [], True, category_hints=[hint])
    assert ExtractionResult.from_primitive(json.loads(json.dumps(extraction.to_primitive()))) == extraction
    legacy_ocr = {"evidence_id": "file-0", "blocks": []}
    assert OcrResult.from_primitive(legacy_ocr).category_hint is None
    assert OcrResult.from_primitive(legacy_ocr).to_primitive() == legacy_ocr
    legacy = {"dossier_id": "item", "evidence_ids": [], "fields": [], "verified": True, "notes": []}
    assert ExtractionResult.from_primitive(legacy).category_hints == []
    assert ExtractionResult.from_primitive(legacy).to_primitive() == legacy
    assert tuple(category.value for category in Category) == OCR_CATEGORY_NAMES
    assert len(ALL_FIELD_NAMES) == 14 and "category" not in ALL_FIELD_NAMES


@pytest.mark.parametrize("category", ["数码", "家电", "家居", "其他"])
def test_verified_category_maps_to_existing_nine_field_contract(category):
    result = _run(Ocr({"file-0": category}))
    assert result["fields"]["category"] == {"value": category, "evidence": [{"fileId": "file-0", "quote": "合成手机X1"}]}
    assert result["fields"]["priceInCents"]["value"] == 0
    assert result["fields"]["name"]["value"] == "合成手机X1"
    assert len(result["fields"]) == 9
    assert any("推断" in warning and "人工核对" in warning for warning in result["warnings"])


def test_same_category_across_images_merges_sources_with_identical_block_ids():
    result = _run(Ocr({"file-0": "数码", "file-1": "数码"}), count=2)
    assert result["fields"]["category"] == {"value": "数码", "evidence": [
        {"fileId": "file-0", "quote": "合成手机X1"}, {"fileId": "file-1", "quote": "合成手机X1"},
    ]}


def test_different_explicit_categories_are_unknown_without_losing_facts():
    result = _run(Ocr({"file-0": "数码", "file-1": "家电"}), count=2)
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert any("分类" in warning and "冲突" in warning for warning in result["warnings"])
    assert result["fields"]["name"]["value"] == "合成手机X1"
    assert result["fields"]["priceInCents"]["value"] == 0


@pytest.mark.parametrize("category", [None, "未分类", "食品", 123])
def test_unknown_or_invalid_category_does_not_replace_other_candidates(category):
    result = _run(Ocr({"file-0": category}))
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert result["fields"]["name"]["value"] == "合成手机X1"
    assert result["fields"]["priceInCents"]["value"] == 0


@pytest.mark.parametrize("quote,block_id", [("0.00", "amount"), ("合成商店", "merchant"),
                                         ("编造商品名称", "b1"), (" \ufeff ", "b1")])
def test_amount_merchant_and_unrelated_quotes_cannot_substantiate_category(quote, block_id):
    def mutate(result):
        return replace(result, category_hint=replace(result.category_hint, quote=quote, source_block_id=block_id))
    result = _run(Ocr({"file-0": "数码"}, mutation=mutate))
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert result["fields"]["name"]["value"] == "合成手机X1"


def test_a_file_hint_cannot_borrow_another_files_real_block():
    def mutate(result):
        if result.evidence_id == "file-0":
            return replace(result, category_hint=replace(result.category_hint, source_evidence_id="file-1"))
        return replace(result, category_hint=None)
    result = _run(Ocr({"file-0": "数码"}, mutation=mutate), count=2)
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert result["fields"]["name"]["value"] == "合成手机X1"


def test_ocr_result_must_match_requested_file_identity_for_category():
    def mutate(result):
        blocks = [replace(block, evidence_id="different-file") for block in result.blocks]
        return replace(result, evidence_id="different-file", blocks=blocks,
                       category_hint=replace(result.category_hint, source_evidence_id="different-file"))
    result = _run(Ocr({"file-0": "数码"}, mutation=mutate))
    assert result["fields"]["category"] == {"value": None, "evidence": []}


def test_duplicate_block_ids_within_a_file_cannot_substantiate_category():
    def mutate(result):
        return replace(result, blocks=[*result.blocks, result.blocks[0]])
    result = _run(Ocr({"file-0": "数码"}, mutation=mutate))
    assert result["fields"]["category"] == {"value": None, "evidence": []}


def test_text_extractor_cannot_inject_category_metadata():
    class InjectingExtractor(FakeExtractionProvider):
        def extract(self, dossier_id, results):
            result = super().extract(dossier_id, results)
            result.category_hints = [CandidateValue("数码", "file-0", "b1", "合成手机X1")]
            return result
    result = _run(Ocr({}), extractor=InjectingExtractor())
    assert result["fields"]["category"] == {"value": None, "evidence": []}


def test_conflicting_product_names_make_category_unknown():
    alternatives = [CandidateValue("合成手机X1", "file-0", "b1", "合成手机X1"),
                    CandidateValue("合成冰箱X1", "file-1", "b1", "合成冰箱X1")]
    result = _run(Ocr({"file-0": "数码", "file-1": "家电"},
                      products={"file-1": "合成冰箱X1"}), count=2,
                  extractor=FakeExtractionProvider(conflicts={"product_name": alternatives}))
    assert result["fields"]["name"] == {"value": None, "evidence": []}
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert result["fields"]["priceInCents"]["value"] == 0


def _vision_with_synthetic_response(monkeypatch, lines):
    provider = DeepSeekVisionOcrProvider(api_key="synthetic-category-source-key", base_url="https://api.deepseek.com")
    # Execute the actual vision parser, local block assignment and core source
    # verification; only image I/O and the remote response are synthetic.
    monkeypatch.setattr(provider, "_read_image", lambda _: (b"synthetic-image", "image/png", 32, 32))
    content = json.dumps({"lines": lines, "category": {"value": "数码", "quote": "耳机"}})
    response = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": content}}]})
    monkeypatch.setattr(provider, "_call", lambda _: response)
    return provider


@pytest.mark.parametrize("merchant_conflict", [False, True])
def test_category_product_word_inside_merchant_only_block_is_not_product_evidence(monkeypatch, merchant_conflict):
    lines = ["商家：耳机专卖店"]
    extractor = FakeExtractionProvider()
    if merchant_conflict:
        lines.append("商家：耳机官方店")
        extractor = FakeExtractionProvider(conflicts={"merchant": [
            CandidateValue("耳机专卖店", "file-0", "file-0-b1", "耳机专卖店"),
            CandidateValue("耳机官方店", "file-0", "file-0-b2", "耳机官方店"),
        ]})
    lines.extend(["商品名称：耳机", "实付金额：0.00"])
    provider = _vision_with_synthetic_response(monkeypatch, lines)
    result = _run(provider, extractor=extractor)
    assert result["fields"]["name"]["value"] == "耳机"
    assert result["fields"]["priceInCents"]["value"] == 0
    assert result["fields"]["category"] == {"value": None, "evidence": []}
    assert any("分类" in warning and "商品名称依据" in warning for warning in result["warnings"])


def test_same_block_can_contain_both_merchant_and_real_product_evidence(monkeypatch):
    provider = _vision_with_synthetic_response(monkeypatch, ["商家：耳机专卖店；商品名称：耳机", "实付金额：0.00"])
    result = _run(provider)
    assert result["fields"]["name"]["value"] == "耳机"
    assert result["fields"]["category"] == {"value": "数码", "evidence": [{"fileId": "file-0", "quote": "耳机"}]}
