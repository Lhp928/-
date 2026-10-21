"""extraction 模块单元测试：引用核验 / 伪造来源 / 缺失 / 冲突 / 语义校验。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path


from buycare.modules.extraction.domain import (
    FIELD_AMOUNT,
    FIELD_MERCHANT,
    FIELD_MERCHANT_COMMITMENT,
    FIELD_ORDER_DATE,
    FIELD_PRODUCT_NAME,
    FIELD_WARRANTY_DURATION_VALUE,
    CandidateField,
    CandidateStatus,
    CandidateValue,
    ExtractionResult,
    OcrResult,
    TextBlock,
)

from buycare.modules.extraction.service import ExtractionService

_IMAGE = Path("synthetic.png")


class StaticOcr:
    """返回固定文本块的 OcrProvider stub。"""

    def __init__(self, blocks: list[TextBlock]) -> None:
        self._blocks = blocks

    def recognize(self, image_path: Path, evidence_id: str) -> OcrResult:
        blocks = [replace(b, evidence_id=evidence_id) for b in self._blocks]
        return OcrResult(evidence_id=evidence_id, blocks=blocks)


class StaticExtractor:
    """返回预设 ExtractionResult 的 ExtractionProvider stub。"""

    def __init__(self, result: ExtractionResult) -> None:
        self._result = result

    def extract(self, dossier_id: str, ocr_results: list[OcrResult]) -> ExtractionResult:
        return self._result


def _block(evidence_id: str, block_id: str, text: str, index: int = 1) -> TextBlock:
    top = 60.0 * index
    return TextBlock(
        evidence_id=evidence_id,
        text_block_id=block_id,
        text=text,
        box=(40.0, top, 600.0, top + 40.0),
        score=0.98,
        image_width=800,
        image_height=1200,
        coord_version="test-1",
    )


def _result(fields: list[CandidateField], verified: bool = True) -> ExtractionResult:
    return ExtractionResult(
        dossier_id="d1",
        evidence_ids=["ev1"],
        fields=fields,
        verified=verified,
        notes=[],
    )


def _run(fields: list[CandidateField], blocks: list[TextBlock], verified: bool = True):
    ocr = StaticOcr(blocks)
    service = ExtractionService(ocr, StaticExtractor(_result(fields, verified)))
    return service.run("d1", [("ev1", _IMAGE)])


# --------------------------------------------------------------------------
# 正确来源
# --------------------------------------------------------------------------
def test_valid_source_is_verified_true_and_kept_pending():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.PENDING,
            value="1299.00",
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="1299.00",
        )
    ]
    result = _run(fields, blocks)

    assert result.verified is True
    field = result.get_field(FIELD_AMOUNT)
    assert field is not None
    assert field.status is CandidateStatus.PENDING
    assert field.value == "1299.00"
    assert field.reason is None


def test_quote_with_whitespace_difference_still_verified():
    # block.text 含空格，quote 去空白后仍是子串 -> 通过。
    blocks = [_block("ev1", "b1", "商品名称：智能 手表 X1")]
    fields = [
        CandidateField(
            name=FIELD_PRODUCT_NAME,
            status=CandidateStatus.PENDING,
            value="智能 手表 X1",
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="智能手表X1",
        )
    ]
    result = _run(fields, blocks)
    assert result.verified is True
    assert result.get_field(FIELD_PRODUCT_NAME).status is CandidateStatus.PENDING


# --------------------------------------------------------------------------
# 伪造来源 / quote 不符
# --------------------------------------------------------------------------
def test_forged_block_id_is_demoted_to_missing():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.PENDING,
            value="1299.00",
            source_evidence_id="ev1",
            source_block_id="not-exist",
            quote="1299.00",
        )
    ]
    result = _run(fields, blocks)

    assert result.verified is False
    field = result.get_field(FIELD_AMOUNT)
    assert field.status is CandidateStatus.MISSING
    assert field.value is None
    assert field.source_block_id is None
    assert field.reason == "来源引用无法核验"


def test_quote_mismatch_is_demoted_to_missing():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.PENDING,
            value="1299.00",
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="9999.00",  # 不属于原文
        )
    ]
    result = _run(fields, blocks)

    assert result.verified is False
    field = result.get_field(FIELD_AMOUNT)
    assert field.status is CandidateStatus.MISSING
    assert field.reason == "来源引用无法核验"


def test_evidence_id_mismatch_is_demoted():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.PENDING,
            value="1299.00",
            source_evidence_id="ev-other",
            source_block_id="b1",
            quote="1299.00",
        )
    ]
    result = _run(fields, blocks)
    assert result.verified is False
    assert result.get_field(FIELD_AMOUNT).status is CandidateStatus.MISSING


# --------------------------------------------------------------------------
# 缺失
# --------------------------------------------------------------------------
def test_missing_field_keeps_missing_with_reason():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [CandidateField(name=FIELD_MERCHANT, status=CandidateStatus.MISSING)]
    result = _run(fields, blocks)

    # 缺失本身不影响整体可信性，但必须说明原因。
    assert result.verified is True
    field = result.get_field(FIELD_MERCHANT)
    assert field.status is CandidateStatus.MISSING
    assert field.value is None
    assert field.reason is not None


# --------------------------------------------------------------------------
# 冲突
# --------------------------------------------------------------------------
def test_conflict_with_two_valid_alternatives_is_kept():
    blocks = [
        _block("ev1", "b1", "实付金额：￥1299.00", 1),
        _block("ev1", "b2", "实付金额：￥1099.00", 2),
    ]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.CONFLICT,
            alternatives=[
                CandidateValue("1299.00", "ev1", "b1", "1299.00"),
                CandidateValue("1099.00", "ev1", "b2", "1099.00"),
            ],
        )
    ]
    result = _run(fields, blocks)

    assert result.verified is True
    field = result.get_field(FIELD_AMOUNT)
    assert field.status is CandidateStatus.CONFLICT
    assert len(field.alternatives) == 2


def test_conflict_with_insufficient_alternatives_is_demoted():
    blocks = [_block("ev1", "b1", "实付金额：￥1299.00")]
    fields = [
        CandidateField(
            name=FIELD_AMOUNT,
            status=CandidateStatus.CONFLICT,
            alternatives=[CandidateValue("1299.00", "ev1", "b1", "1299.00")],
        )
    ]
    result = _run(fields, blocks)

    assert result.verified is False
    assert result.get_field(FIELD_AMOUNT).status is CandidateStatus.MISSING


# --------------------------------------------------------------------------
# 语义校验（结构层）
# --------------------------------------------------------------------------
def test_negative_or_invalid_amount_is_rejected():
    blocks = [_block("ev1", "b1", "实付金额：￥0.00")]
    for bad_amount in ("-5", "abc", None):
        fields = [
            CandidateField(
                name=FIELD_AMOUNT,
                status=CandidateStatus.PENDING,
                value=bad_amount,
                source_evidence_id="ev1",
                source_block_id="b1",
                quote="0.00",
            )
        ]
        result = _run(fields, blocks)
        assert result.verified is False
        assert result.get_field(FIELD_AMOUNT).status is CandidateStatus.MISSING


def test_invalid_date_is_rejected():
    blocks = [_block("ev1", "b1", "下单日期：2026-13-40")]
    fields = [
        CandidateField(
            name=FIELD_ORDER_DATE,
            status=CandidateStatus.PENDING,
            value="2026-13-40",
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="2026-13-40",
        )
    ]
    result = _run(fields, blocks)
    assert result.verified is False
    assert result.get_field(FIELD_ORDER_DATE).status is CandidateStatus.MISSING


def test_non_positive_duration_is_rejected():
    blocks = [_block("ev1", "b1", "整机保修期：0个月")]
    fields = [
        CandidateField(
            name=FIELD_WARRANTY_DURATION_VALUE,
            status=CandidateStatus.PENDING,
            value=0,
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="0个月",
        )
    ]
    result = _run(fields, blocks)
    assert result.verified is False
    assert result.get_field(FIELD_WARRANTY_DURATION_VALUE).status is CandidateStatus.MISSING


def test_unknown_field_name_is_rejected():
    blocks = [_block("ev1", "b1", "随便一行")]
    fields = [
        CandidateField(
            name="not_a_real_field",
            status=CandidateStatus.PENDING,
            value="x",
            source_evidence_id="ev1",
            source_block_id="b1",
            quote="随便一行",
        )
    ]
    result = _run(fields, blocks)
    assert result.verified is False
    assert result.get_field("not_a_real_field").status is CandidateStatus.MISSING


# --------------------------------------------------------------------------
# 端到端：fake ocr + fake extractor
# --------------------------------------------------------------------------
def test_end_to_end_fake_providers_verified_true():
    from buycare.adapters.llm.fake import FakeExtractionProvider
    from buycare.adapters.ocr.fake import FakeOcrProvider

    service = ExtractionService(FakeOcrProvider(), FakeExtractionProvider())
    result = service.run("d1", [("ev1", _IMAGE)])

    assert result.verified is True
    assert result.get_field(FIELD_PRODUCT_NAME).status is CandidateStatus.PENDING
    assert result.get_field(FIELD_AMOUNT).status is CandidateStatus.PENDING
    assert result.get_field(FIELD_AMOUNT).value == "1299.00"
    assert result.get_field(FIELD_ORDER_DATE).value == "2026-10-01"

    # 凭证未写“商家承诺”，不得凭空生成（用户要求 != 商家承诺）。
    commitment = result.get_field(FIELD_MERCHANT_COMMITMENT)
    assert commitment.status is CandidateStatus.MISSING
    assert commitment.value is None


def test_merchant_commitment_not_inferred_from_user_request():
    from buycare.modules.extraction.domain import FIELD_COMMITMENT_CONDITIONS

    blocks = [_block("ev1", "b1", "备注：客户要求延长保修至三年")]
    fields = [
        CandidateField(name=FIELD_MERCHANT_COMMITMENT, status=CandidateStatus.MISSING),
        CandidateField(name=FIELD_COMMITMENT_CONDITIONS, status=CandidateStatus.MISSING),
    ]
    result = _run(fields, blocks)
    assert result.get_field(FIELD_MERCHANT_COMMITMENT).status is CandidateStatus.MISSING
    assert result.get_field(FIELD_COMMITMENT_CONDITIONS).status is CandidateStatus.MISSING
