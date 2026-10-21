"""确定性假结构化提取适配器：基于 OCR 文本块用简单规则（正则）抽取候选。

不访问外部服务；输出带来源（evidence_id / block_id / quote）的候选，
并可通过构造参数注入冲突场景，便于测试“缺失 / 冲突 / 引用核验”。
"""

from __future__ import annotations

import re
from datetime import datetime

from buycare.modules.extraction.domain import (
    ALL_FIELD_NAMES,
    DATE_FIELD_NAMES,
    FIELD_AMOUNT,
    FIELD_COMMITMENT_CONDITIONS,
    FIELD_DELIVERY_DATE,
    FIELD_MERCHANT,
    FIELD_MERCHANT_COMMITMENT,
    FIELD_ORDER_DATE,
    FIELD_PAYMENT_DATE,
    FIELD_PRODUCT_NAME,
    FIELD_PRODUCT_MODEL,
    FIELD_STATED_EXPIRY_DATE,
    FIELD_WARRANTY_DURATION_UNIT,
    FIELD_WARRANTY_DURATION_VALUE,
    FIELD_WARRANTY_START_BASIS,
    FIELD_WARRANTY_START_DATE,
    CandidateField,
    CandidateStatus,
    CandidateValue,
    ExtractionResult,
    PolicyCandidate,
    TextBlock,
)
from buycare.modules.extraction.rules import find_model_sources, parse_duration_quantity, preferred_model_value

#: 标签 -> 正则（捕获组 1 为取值子串，保证是 block.text 的子串）。
_LABEL_RULES: dict[str, str] = {
    FIELD_PRODUCT_NAME: r"(?:商品名称|商品名|品名|商品)\s*[：:]\s*(.+)",
    FIELD_MERCHANT: r"(?:商家|商户|店铺|卖家)\s*[：:]\s*(.+)",
    FIELD_ORDER_DATE: r"(?:下单日期|下单时间|订单日期)\s*[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
    FIELD_PAYMENT_DATE: r"(?:支付日期|支付时间|付款日期|付款时间)\s*[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
    FIELD_DELIVERY_DATE: r"(?:签收日期|收货日期|签收时间|收货时间)\s*[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
    FIELD_STATED_EXPIRY_DATE: r"(?:到期日期|有效期至|保修到期)\s*[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
    FIELD_WARRANTY_START_DATE: r"(?:保修起始|保修开始|质保起始)\s*[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
    FIELD_WARRANTY_START_BASIS: r"(?:保修起算|起算方式)\s*[：:]\s*(.+)",
    FIELD_MERCHANT_COMMITMENT: r"(?:商家承诺|承诺)\s*[：:]\s*(.+)",
    FIELD_COMMITMENT_CONDITIONS: r"(?:承诺条件|条件)\s*[：:]\s*(.+)",
}

_AMOUNT_RE = r"(?:实付金额|实付|合计金额|合计|支付金额|交易金额|金额)\s*[：:]?\s*([¥￥$]?\s*[0-9][0-9,]*\.?[0-9]*)"
_WARRANTY_RE = r"(?:整机)?(?:保修|质保)期?\s*[：:]?\s*([0-9一二两三四五六七八九十百零]+)\s*(个月|月|年|天|日)"
_AMOUNT_CLEAN_RE = re.compile(r"[,\s¥￥$]")
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")
_UNIT_MAP = {"个月": "month", "月": "month", "年": "year", "天": "day", "日": "day"}


def _normalize_date(text: str) -> str | None:
    stripped = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(stripped, fmt).date().isoformat()
        except ValueError:
            continue
    return None


class FakeExtractionProvider:
    """确定性的 ExtractionProvider 实现。"""

    def __init__(self, conflicts: dict[str, list[CandidateValue]] | None = None) -> None:
        #: 注入冲突场景：字段名 -> 至少两个候选来源。
        self._conflicts = conflicts or {}

    def extract(self, dossier_id: str, ocr_results: list) -> ExtractionResult:
        blocks: list[TextBlock] = [block for result in ocr_results for block in result.blocks]
        values = self._extract_values(blocks)

        fields: list[CandidateField] = []
        for name in ALL_FIELD_NAMES:
            if name in self._conflicts:
                fields.append(
                    CandidateField(
                        name=name,
                        status=CandidateStatus.CONFLICT,
                        value=None,
                        reason="检测到多个来源，需人工判断",
                        alternatives=list(self._conflicts[name]),
                    )
                )
                continue

            found = values.get(name)
            if found is None:
                fields.append(
                    CandidateField(
                        name=name,
                        status=CandidateStatus.MISSING,
                        value=None,
                        reason="未在凭证中找到该字段信息",
                    )
                )
                continue

            value, block, quote = found
            fields.append(
                CandidateField(
                    name=name,
                    status=CandidateStatus.PENDING,
                    value=value,
                    source_evidence_id=block.evidence_id,
                    source_block_id=block.text_block_id,
                    quote=quote,
                    reason=None,
                )
            )

        return ExtractionResult(
            dossier_id=dossier_id,
            evidence_ids=[result.evidence_id for result in ocr_results],
            fields=fields,
            verified=True,
            notes=[],
            policy_candidates=self._policies(blocks),
        )

    # ----------------------------------------------------------------- private
    def _extract_values(
        self, blocks: list[TextBlock]
    ) -> dict[str, tuple[object, TextBlock, str]]:
        values: dict[str, tuple[object, TextBlock, str]] = {}

        models = self._model_sources(blocks)
        if models:
            source = models[0]
            block = next(block for block in blocks if (block.evidence_id, block.text_block_id) ==
                         (source.source_evidence_id, source.source_block_id))
            values[FIELD_PRODUCT_MODEL] = (source.value, block, source.quote)

        for name, pattern in _LABEL_RULES.items():
            found = self._first_match(pattern, blocks)
            if found is None:
                continue
            match, block = found
            raw = match.group(1).strip()
            if name in DATE_FIELD_NAMES:
                normalized = _normalize_date(raw)
                if normalized is None:
                    continue
                values[name] = (normalized, block, match.group(0) if name == FIELD_STATED_EXPIRY_DATE else raw)
            else:
                values[name] = (raw, block, raw)

        amount_match = self._first_match(_AMOUNT_RE, blocks)
        if amount_match is not None:
            match, block = amount_match
            raw = match.group(1).strip()
            values[FIELD_AMOUNT] = (_AMOUNT_CLEAN_RE.sub("", raw), block, raw)

        warranty_match = self._first_match(_WARRANTY_RE, blocks)
        if warranty_match is not None:
            match, block = warranty_match
            quote = match.group(0)
            quantity = parse_duration_quantity(match.group(1))
            if quantity is not None:
                values[FIELD_WARRANTY_DURATION_VALUE] = (quantity, block, quote)
                values[FIELD_WARRANTY_DURATION_UNIT] = (_UNIT_MAP[match.group(2)], block, quote)

        return values

    @staticmethod
    def _model_sources(blocks: list[TextBlock]) -> list[CandidateValue]:
        return [CandidateValue(value, block.evidence_id, block.text_block_id, source.quote)
                for block in blocks for source in find_model_sources(block.text)
                if (value := preferred_model_value(source)) is not None]

    @staticmethod
    def _policies(blocks: list[TextBlock]) -> list[PolicyCandidate]:
        groups: dict[str, PolicyCandidate] = {}
        last_kind: dict[str, str] = {}
        for block in blocks:
            text = block.text
            # The fake recognizes explicit policy statements only; questions
            # and customer requests are not seller promises or legal defaults.
            if re.search(r"客户要求|用户要求|请求|咨询|能否|可否|我想|希望|申请|[？?]|吗", text):
                continue
            kind = "return" if "退货" in text else "price_protection" if "价保" in text else "other"
            condition = re.search(r"(?:退货条件|价保条件|承诺条件|适用条件|条件)\s*[:：]", text)
            statement = re.search(r"商家承诺\s*[:：]|承诺\s*[:：]|(?:退货|价保)政策\s*[:：]|(?:不支持|支持|可享|享受).*(?:退货|价保)|[0-9一二三四五六七八九十百两]+\s*(?:天|日).*(?:退货|价保)", text)
            if condition:
                if kind == "other":
                    kind = last_kind.get(block.evidence_id, "other")
                group = groups.setdefault(kind, PolicyCandidate(kind, CandidateStatus.PENDING))
                group.conditions.append(CandidateValue(text, block.evidence_id, block.text_block_id, text))
            elif statement:
                group = groups.setdefault(kind, PolicyCandidate(kind, CandidateStatus.PENDING))
                group.statements.append(CandidateValue(text, block.evidence_id, block.text_block_id, text))
                last_kind[block.evidence_id] = kind
        return list(groups.values())

    @staticmethod
    def _first_match(pattern: str, blocks: list[TextBlock]):
        for block in blocks:
            match = re.search(pattern, block.text)
            if match is not None:
                return match, block
        return None
