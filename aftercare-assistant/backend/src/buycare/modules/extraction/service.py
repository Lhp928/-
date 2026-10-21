"""extraction 服务：编排 OCR -> 结构化提取 -> 三层校验。

设计约束：
- 不 import adapters，不 import 第三方 SDK，不做文件 IO（依赖注入 ocr / extractor）。
- OCR 的 score 仅作定位参考，绝不作为真实性/置信度依据。
- 找不到 -> MISSING + reason；有冲突 -> 保留 CONFLICT + alternatives；绝不猜测补全。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .domain import (
    ALL_FIELD_NAMES,
    DATE_FIELD_NAMES,
    FIELD_AMOUNT,
    FIELD_PRODUCT_NAME,
    FIELD_PRODUCT_MODEL,
    FIELD_WARRANTY_DURATION_VALUE,
    OCR_CATEGORY_NAMES,
    POLICY_KINDS,
    CandidateField,
    CandidateStatus,
    CandidateValue,
    ExtractionResult,
    OcrResult,
    PolicyCandidate,
    TextBlock,
)
from .ports import ExtractionProvider, OcrProvider
from .rules import (
    ModelSource, find_model_contexts, find_model_sources, model_quote_supports_value,
    model_source_supports_value, preferred_model_value, selected_attributes_conflict,
    visible_model_prefix,
)

#: 仅允许出现在金额文本中的装饰符号（¥/￥/$/元/逗号），用于语义解析。
_AMOUNT_CLEAN_RE = re.compile(r"[,\s¥￥$元]")
#: 日期解析支持的分隔符/格式。
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d")
_POLICY_PRIVATE_LABEL_RE = re.compile(
    r"(?:姓名|手机号(?:码)?|联系电话|电话号码|电话|收货人|收件人|收货地址|地址|其他订单)\s*[:：]"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)
_PRODUCT_NAME_LABEL_RE = re.compile(
    r"(?:商品名称|产品名称|商品标题|商品名|品名|商品)\s*[:：]\s*([^;；\r\n]+?)"
    r"(?=\s*(?:(?:商品型号|产品型号|规格型号|商品规格|型号|规格|配置|SKU|颜色|色号|"
    r"版本|款式|尺寸|尺码|容量|功率|材质|套餐)\s*[:：]|[;；\r\n])|$)", re.IGNORECASE,
)


@dataclass(frozen=True)
class _BoundModelContext:
    source: ModelSource
    block: TextBlock
    supporting_blocks: tuple[TextBlock, ...] = ()
    wrapped: bool = False


def normalize_whitespace(text: str) -> str:
    """去掉所有空白字符，用于引用核验时的归一化比较。"""
    # JavaScript trim treats U+FEFF (BOM) as whitespace; Python \s does not.
    return re.sub(r"[\s\ufeff]+", "", text or "")


def _parse_date(value: object) -> date | None:
    """尝试把候选值解析为 date；失败返回 None（绝不猜测）。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_amount(value: object) -> Decimal | None:
    """尝试把候选值解析为 Decimal；失败返回 None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, (int, float)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    if not isinstance(value, str):
        return None
    cleaned = _AMOUNT_CLEAN_RE.sub("", value)
    if not cleaned:
        return None
    try:
        d = Decimal(cleaned)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _parse_positive_int(value: object) -> int | None:
    """尝试把候选值解析为正整数；失败返回 None。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 and value.is_integer() else None
    if isinstance(value, str):
        text = value.strip()
        if not text.isdigit():
            return None
        number = int(text)
        return number if number > 0 else None
    return None


class ExtractionService:
    """OCR + 结构化提取 + 校验（结构 / 来源引用 / 业务）。"""

    def __init__(self, ocr: OcrProvider, extractor: ExtractionProvider) -> None:
        self._ocr = ocr
        self._extractor = extractor

    # ------------------------------------------------------------------ public
    def run(self, dossier_id: str, items: list[tuple[str, Path]]) -> ExtractionResult:
        """对每张 (evidence_id, image_path) 做 OCR，汇总后提取并校验。"""
        ocr_results: list[OcrResult] = []
        category_notes: list[str] = []
        seen: set[str] = set()
        for evidence_id, image_path in items:
            if evidence_id in seen:
                continue
            seen.add(evidence_id)
            recognized = self._ocr.recognize(image_path, evidence_id)
            if recognized.evidence_id != evidence_id and recognized.category_hint is not None:
                recognized = replace(recognized, category_hint=None)
                category_notes.append("分类提示与本次凭证不一致，已置为未知")
            ocr_results.append(recognized)
        result = self._extractor.extract(dossier_id, ocr_results)
        result = self._verify(result, ocr_results)
        result.notes.extend(category_notes)
        return result

    # ----------------------------------------------------------------- private
    def _verify(
        self, result: ExtractionResult, ocr_results: list[OcrResult]
    ) -> ExtractionResult:
        """三层校验：结构校验 -> 来源引用核验 -> 业务校验。"""
        blocks: dict[tuple[str, str], TextBlock | None] = {}
        for ocr_result in ocr_results:
            for block in ocr_result.blocks:
                if block.evidence_id != ocr_result.evidence_id:
                    continue
                key = (block.evidence_id, block.text_block_id)
                # IDs need only be unique within an evidence file. A duplicate
                # within that file is ambiguous and cannot substantiate a field.
                blocks[key] = None if key in blocks else block

        all_ok = True
        verified_fields: list[CandidateField] = []
        notes = list(result.notes)
        contexts = self._model_contexts(ocr_results, blocks)

        for candidate in result.fields:
            if candidate.name == FIELD_PRODUCT_MODEL and isinstance(candidate.value, str):
                visible = visible_model_prefix(candidate.value)
                block = blocks.get((candidate.source_evidence_id, candidate.source_block_id))
                if visible != candidate.value and self._model_source_is_valid(visible, candidate.quote, block, contexts):
                    candidate = replace(candidate, value=visible)
                    notes.append("型号括号内容未完整显示，仅保留完整可见部分，请人工核对")
            checked, ok = self._verify_field(candidate, blocks, contexts)
            if not ok:
                all_ok = False
                notes.append(f"字段 {candidate.name} 未通过核验：{checked.reason}")
            verified_fields.append(checked)

        for index, candidate in enumerate(verified_fields):
            if candidate.name == FIELD_PRODUCT_MODEL and candidate.status is CandidateStatus.PENDING:
                verified_fields[index] = self._model_conflicts(candidate, blocks, notes, contexts)

        model = next((candidate for candidate in verified_fields
                      if candidate.name == FIELD_PRODUCT_MODEL and candidate.status is CandidateStatus.PENDING), None)
        for index, candidate in enumerate(verified_fields):
            if (model is None or candidate.name != FIELD_PRODUCT_NAME
                or candidate.status is not CandidateStatus.PENDING
                or normalize_whitespace(candidate.value) != normalize_whitespace(model.value)):
                continue
            key = (candidate.source_evidence_id, candidate.source_block_id)
            block = blocks.get(key)
            # A genuine title and a selected variant may share a name. Reject
            # only a name copied from a specification source without its own
            # title evidence; never invent a replacement or edit saved fields.
            has_title = block is not None and any(
                normalize_whitespace(match.group(1)) == normalize_whitespace(candidate.value)
                for match in _PRODUCT_NAME_LABEL_RE.finditer(block.text))
            copied_variant = any(model_source_supports_value(context.source, candidate.value)
                                 for context in contexts.get(key, []))
            if copied_variant and not has_title:
                reason = "商品名称误用了规格信息，缺少独立商品名称依据，请手动填写"
                verified_fields[index] = self._demote(candidate, reason)
                notes.append(reason)
                all_ok = False

        result.fields = verified_fields
        # 提供方若已标记为不可信则保持 False；否则由本次核验决定。
        result.verified = bool(result.verified) and all_ok
        result.notes = notes
        # Never trust category metadata supplied by the text extractor. Only
        # this run's OCR metadata can contribute a separately verified hint.
        result.category_hints = self._category_hints(ocr_results, verified_fields, blocks, notes)
        if result.policy_candidates is not None:
            result.policy_candidates = self._verify_policies(result.policy_candidates, blocks, notes, ocr_results)
        else:
            # Legacy facts lack grouped policies. Preserve the whole verified
            # block, rather than a short quotation which can omit a condition.
            for candidate in verified_fields:
                if candidate.name in ("merchant_commitment", "commitment_conditions") and candidate.status is CandidateStatus.PENDING:
                    block = blocks.get((candidate.source_evidence_id, candidate.source_block_id))
                    if block is not None:
                        if _POLICY_PRIVATE_LABEL_RE.search(block.text):
                            reason = "政策原文混有无关个人信息，无法安全分离完整条款，已置为未知"
                            result.policy_candidates = [PolicyCandidate("other", CandidateStatus.MISSING, reason=reason)]
                            notes.append(reason)
                        else:
                            candidate.quote = block.text
        return result

    @staticmethod
    def _model_contexts(ocr_results: list[OcrResult], blocks: dict[tuple[str, str], TextBlock | None]
                        ) -> dict[tuple[str, str], list[_BoundModelContext]]:
        contexts: dict[tuple[str, str], list[_BoundModelContext]] = {}
        for ocr in ocr_results:
            ordered = [block if blocks.get((ocr.evidence_id, block.text_block_id)) is block else None
                       for block in ocr.blocks]
            for context in find_model_contexts([block.text if block is not None else "" for block in ordered]):
                primary = ordered[context.primary_index]
                supporting = tuple(ordered[index] for index in context.supporting_indices)
                if primary is None or any(block is None for block in supporting):
                    continue
                key = (primary.evidence_id, primary.text_block_id)
                contexts.setdefault(key, []).append(_BoundModelContext(
                    context.source, primary, supporting, context.wrapped))
        return contexts

    def _verify_policies(self, policies: list[PolicyCandidate],
                         blocks: dict[tuple[str, str], TextBlock | None], notes: list[str],
                         ocr_results: list[OcrResult]) -> list[PolicyCandidate]:
        checked: list[PolicyCandidate] = []
        seen: set[str] = set()
        preceding: dict[tuple[str, str], TextBlock] = {}
        for ocr in ocr_results:
            for previous, current in zip(ocr.blocks, ocr.blocks[1:]):
                previous_key = (previous.evidence_id, previous.text_block_id)
                current_key = (current.evidence_id, current.text_block_id)
                if (previous.evidence_id == current.evidence_id == ocr.evidence_id
                    and blocks.get(previous_key) is previous and blocks.get(current_key) is current):
                    preceding[current_key] = previous
        for policy in policies:
            parts = policy.statements + policy.conditions
            valid = (policy.kind in POLICY_KINDS and policy.kind not in seen
                     and len(parts) <= 24 and bool(policy.statements)
                     and policy.status in (CandidateStatus.PENDING, CandidateStatus.CONFLICT))
            seen.add(policy.kind)
            expanded: list[CandidateValue] = []
            for part in parts:
                if not self._source_is_valid(part.source_evidence_id, part.source_block_id, part.quote, blocks):
                    valid = False
                    break
                block = blocks[(part.source_evidence_id, part.source_block_id)]
                assert block is not None
                if _POLICY_PRIVATE_LABEL_RE.search(block.text):
                    valid = False
                    break
                # A model may quote a substring, but the displayed promise must
                # retain every condition/negation from its original OCR block.
                expanded.append(CandidateValue(block.text, block.evidence_id, block.text_block_id, block.text))
            if valid:
                split = len(policy.statements)
                statements, conditions = expanded[:split], expanded[split:]
                if policy.kind == "price_protection":
                    contextual: list[CandidateValue] = []
                    existing = [normalize_whitespace(part.quote or "") for part in expanded]
                    for part in statements:
                        label = preceding.get((part.source_evidence_id, part.source_block_id))
                        label_text = normalize_whitespace(label.text) if label is not None else ""
                        # These exact insurance headings qualify the immediately
                        # following description. Preserve each real block as a
                        # separate quote; never infer unconditional price cover.
                        if (label is not None and label_text in {"保价险", "价保险", "价保保险"}
                            and not any(label_text in quote for quote in existing)):
                            contextual.append(CandidateValue(label.text, label.evidence_id, label.text_block_id, label.text))
                            existing.append(label_text)
                        contextual.append(part)
                    statements = contextual
                checked.append(replace(policy, statements=statements, conditions=conditions))
            else:
                reason = "政策或适用条件来源无法完整核验，已置为未知"
                checked.append(PolicyCandidate(policy.kind, CandidateStatus.MISSING, reason=reason))
                notes.append(reason)
        return checked

    def _model_conflicts(self, candidate: CandidateField,
                         blocks: dict[tuple[str, str], TextBlock | None], notes: list[str],
                         contexts: dict[tuple[str, str], list[_BoundModelContext]]) -> CandidateField:
        found: list[CandidateValue] = []
        supports: list[CandidateValue] = []
        roles: dict[str, set[str]] = {}
        source_values: list[str] = []
        for choices in contexts.values():
            for context in choices:
                source, block = context.source, context.block
                value = preferred_model_value(source)
                if self._model_source_is_valid(value, source.quote, block, contexts):
                    found.append(CandidateValue(value, block.evidence_id, block.text_block_id, source.quote))
                    source_values.append(normalize_whitespace(source.value))
                    if source.role == "selected_sku":
                        for role, attribute in source.attributes:
                            roles.setdefault(f"selected_{role}", set()).add(normalize_whitespace(attribute))
                    else:
                        roles.setdefault(source.role, set()).add(normalize_whitespace(source.value))
                if self._model_source_is_valid(candidate.value, source.quote, block, contexts):
                    supports.extend(CandidateValue(candidate.value, supporting.evidence_id,
                        supporting.text_block_id, supporting.text) for supporting in context.supporting_blocks)
        # A model and its capacity/colour are complementary, not conflicting.
        # Compare explicit values only within the same labelled role.
        if any((any(selected_attributes_conflict(role.removeprefix("selected_"), left, right)
                    for left in values for right in values)
                if role.startswith("selected_") else len(values) > 1)
               for role, values in roles.items()):
            return replace(candidate, status=CandidateStatus.CONFLICT, value=None,
                           source_evidence_id=None, source_block_id=None, quote=None,
                           reason="凭证中有不同型号/规格，请人工核对", alternatives=found)
        # Retain all independently verified references for the same model.
        if (len(roles) > 1 and len(source_values) > 1
            and any(value not in normalize_whitespace(candidate.value) for value in source_values)):
            notes.append("型号与规格分散在不同原文标签中，请对照原图补充完整规格")
        same = [CandidateValue(candidate.value, part.source_evidence_id, part.source_block_id, part.quote)
                for part in found if (part.source_evidence_id, part.source_block_id) != (candidate.source_evidence_id, candidate.source_block_id)
                and self._model_source_is_valid(candidate.value, part.quote,
                    blocks.get((part.source_evidence_id, part.source_block_id)), contexts)]
        same.extend(support for support in supports if support not in same)
        if same:
            return replace(candidate, alternatives=same)
        return candidate

    @staticmethod
    def _model_source_is_valid(value: object, quote: str | None, block: TextBlock | None,
                              contexts: dict[tuple[str, str], list[_BoundModelContext]] | None = None) -> bool:
        if not isinstance(value, str) or not isinstance(quote, str) or block is None:
            return False
        if (_POLICY_PRIVATE_LABEL_RE.search(quote)
            or re.search(r"电话(?:号码)?\s*[:：]?\s*(?:\+?\d|\*+)", quote)):
            return False
        normalized = normalize_whitespace(value)
        try:
            valid = bool(normalized) and len(value.encode("utf-16-le")) // 2 <= 60
        except UnicodeError:
            return False
        choices = (contexts.get((block.evidence_id, block.text_block_id), []) if contexts is not None else
                   [_BoundModelContext(source, block) for source in find_model_sources(block.text)])
        return valid and any(model_source_supports_value(context.source, value) and (
            (normalized == normalize_whitespace(context.source.value)
             and normalize_whitespace(context.source.quote) in normalize_whitespace(quote))
            if context.wrapped else model_quote_supports_value(context.source, value, quote)) for context in choices)

    def _category_hints(
        self, ocr_results: list[OcrResult], fields: list[CandidateField],
        blocks: dict[tuple[str, str], TextBlock | None], notes: list[str],
    ) -> list[CandidateValue]:
        products = [field for field in fields if field.name == FIELD_PRODUCT_NAME]
        product = next((field for field in products if field.status is CandidateStatus.PENDING), None)
        product_text = normalize_whitespace(product.value) if product and isinstance(product.value, str) else ""
        ambiguous_product = any(field.status is CandidateStatus.CONFLICT for field in products)
        merchants = {normalize_whitespace(field.value) for field in fields
                     if field.name == "merchant" and field.status is CandidateStatus.PENDING
                     and isinstance(field.value, str)}
        product_sources = {(field.source_evidence_id, field.source_block_id) for field in products
                           if field.status is CandidateStatus.PENDING}
        merchant_sources: set[tuple[str | None, str | None]] = set()
        for field in fields:
            if field.name != "merchant":
                continue
            if field.status is CandidateStatus.PENDING:
                merchant_sources.add((field.source_evidence_id, field.source_block_id))
            elif field.status is CandidateStatus.CONFLICT:
                merchant_sources.update((alternative.source_evidence_id, alternative.source_block_id)
                                        for alternative in field.alternatives)
        hints: list[CandidateValue] = []
        for ocr in ocr_results:
            hint = ocr.category_hint
            if hint is None:
                continue
            if isinstance(hint, CandidateValue) and hint.value in (None, "未分类"):
                continue
            valid = (
                isinstance(hint, CandidateValue) and isinstance(hint.value, str)
                and hint.value in OCR_CATEGORY_NAMES and hint.value != "未分类"
                and hint.source_evidence_id == ocr.evidence_id
                and isinstance(hint.source_evidence_id, str) and isinstance(hint.source_block_id, str)
                and isinstance(hint.quote, str)
                and self._source_is_valid(hint.source_evidence_id, hint.source_block_id, hint.quote, blocks)
            )
            if valid:
                quote_text = normalize_whitespace(hint.quote)
                try:
                    valid = len(hint.quote.encode("utf-16-le")) // 2 <= 500
                except UnicodeError:
                    valid = False
                # This conservative relationship only ties the inference to a
                # verified product description. It cannot prove that the
                # inferred category is semantically correct; human review is required.
                valid = (valid and bool(product_text) and not ambiguous_product
                         and (product_text in quote_text or quote_text in product_text)
                         and quote_text not in merchants
                         # A product word inside a shop name is insufficient.
                         # Preserve real product quotations when a single OCR
                         # block contains both the merchant and the product.
                         and ((hint.source_evidence_id, hint.source_block_id) not in merchant_sources
                              or (hint.source_evidence_id, hint.source_block_id) in product_sources)
                         and _parse_amount(quote_text) is None and _parse_date(quote_text) is None)
            if valid:
                hints.append(hint)
            else:
                notes.append("分类提示缺少可核对的商品名称依据，已置为未知")
        return hints

    def _verify_field(
        self, candidate: CandidateField, blocks: dict[tuple[str, str], TextBlock | None],
        contexts: dict[tuple[str, str], list[_BoundModelContext]] | None = None,
    ) -> tuple[CandidateField, bool]:
        # (1) 结构校验：字段名必须合法。
        if candidate.name not in ALL_FIELD_NAMES:
            return self._demote(candidate, f"未知字段名：{candidate.name}"), False

        # (3) 业务校验：缺失字段保持 MISSING 并带 reason。
        if candidate.status is CandidateStatus.MISSING:
            return replace(
                candidate,
                value=None,
                source_evidence_id=None,
                source_block_id=None,
                quote=None,
                reason=candidate.reason or "未在凭证中找到该信息",
            ), True

        # (3) 业务校验：冲突字段必须保留 CONFLICT 且 alternatives >= 2。
        if candidate.status is CandidateStatus.CONFLICT:
            alternatives = list(candidate.alternatives or [])
            if len(alternatives) < 2:
                return self._demote(candidate, "冲突候选不足两个，无法保留冲突"), False
            for alternative in alternatives:
                if not self._value_is_valid(candidate.name, alternative.value):
                    return self._demote(candidate, "冲突候选值类型不符合字段语义"), False
                if not self._source_is_valid(
                    alternative.source_evidence_id,
                    alternative.source_block_id,
                    alternative.quote,
                    blocks,
                ):
                    return self._demote(candidate, "来源引用无法核验"), False
                if candidate.name == FIELD_PRODUCT_MODEL and not self._model_source_is_valid(
                    alternative.value, alternative.quote,
                    blocks.get((alternative.source_evidence_id, alternative.source_block_id)), contexts):
                    return self._demote(candidate, "型号/规格缺少明确原文依据"), False
            return replace(candidate, value=None), True

        # PENDING：先做语义校验，再做来源引用核验。
        if not self._value_is_valid(candidate.name, candidate.value):
            return self._demote(candidate, "字段值类型不符合语义"), False
        if not self._source_is_valid(
            candidate.source_evidence_id,
            candidate.source_block_id,
            candidate.quote,
            blocks,
        ):
            return self._demote(candidate, "来源引用无法核验"), False
        if candidate.name == FIELD_PRODUCT_MODEL:
            values = [CandidateValue(candidate.value, candidate.source_evidence_id, candidate.source_block_id, candidate.quote), *candidate.alternatives]
            for value in values:
                if (normalize_whitespace(str(value.value)) != normalize_whitespace(str(candidate.value))
                    or not self._source_is_valid(value.source_evidence_id, value.source_block_id, value.quote, blocks)
                    or not self._model_source_is_valid(value.value, value.quote, blocks.get((value.source_evidence_id, value.source_block_id)), contexts)):
                    return self._demote(candidate, "型号/规格缺少明确原文依据"), False
        return candidate, True

    @staticmethod
    def _demote(candidate: CandidateField, reason: str) -> CandidateField:
        """降级为 MISSING：清空取值与来源，并写明原因。"""
        return replace(
            candidate,
            status=CandidateStatus.MISSING,
            value=None,
            source_evidence_id=None,
            source_block_id=None,
            quote=None,
            reason=reason,
            alternatives=[],
        )

    def _source_is_valid(
        self,
        evidence_id: str | None,
        block_id: str | None,
        quote: str | None,
        blocks: dict[tuple[str, str], TextBlock | None],
    ) -> bool:
        """来源引用核验：block 必须存在，evidence 匹配，quote 必须是 block.text 的子串。"""
        if not evidence_id or not block_id or not isinstance(quote, str):
            return False
        normalized_quote = normalize_whitespace(quote)
        if not normalized_quote:
            return False
        block = blocks.get((evidence_id, block_id))
        if block is None:
            return False
        return normalized_quote in normalize_whitespace(block.text)

    @staticmethod
    def _value_is_valid(name: str, value: object) -> bool:
        """字段值语义校验（amount>=0、日期可解析、duration 为正整数、其余非空文本）。"""
        if value is None:
            return False
        if name == FIELD_AMOUNT:
            amount = _parse_amount(value)
            return amount is not None and amount >= 0
        if name == FIELD_WARRANTY_DURATION_VALUE:
            return _parse_positive_int(value) is not None
        if name in DATE_FIELD_NAMES:
            return _parse_date(value) is not None
        # 其余为文本类字段：必须是非空字符串。
        return isinstance(value, str) and bool(normalize_whitespace(value))
