"""AI 提取管线：复用 buycare 的 OCR + 结构化提取 + 三层校验，再映射为契约九字段。

契约字段：name/model/category/merchant/priceInCents/purchaseDate/quote/duration/deadline。
每个字段为 ``{value, evidence}``；有值时 evidence 至少一条 ``{fileId, quote}``（原文，
非模型解释）。AI 结果只生成候选，绝不写入 Item。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
import re

from app.core.clock import shanghai_today
from app.integrations.extraction_warnings import user_facing_warnings
from app.schemas.extraction import EXTRACTION_FIELD_NAMES
from app.schemas.validators import trim_text, utf16_len
from buycare.modules.extraction.rules import parse_duration_quantity

_UNIT_CN = {"month": "个月", "year": "年", "day": "天"}
_DATE_FIELDS = ("order_date", "payment_date", "delivery_date")
_PRICE_NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?"
_PRICE_TOKEN_RE = re.compile(r"(?<![\d.])" + _PRICE_NUMBER + r"(?![\d.])")
_PRICE_LITERAL_RE = re.compile(r"\s*[¥￥$]?\s*(" + _PRICE_NUMBER + r")\s*元?\s*")
_PAID_LABEL_RE = re.compile(r"实际(?:支付|付款)(?:金额)?|实付(?:金额|款)?|支付金额|付款金额|支付总额|已付款")
_TOTAL_LABEL_RE = re.compile(r"合计(?:金额)?|总计|订单(?:总价|总额|金额)|总金额")
_NON_TOTAL_PRICE_RE = re.compile(r"到手|单价|商品(?:金额|总价|价格)|共减|优惠|折扣|运费|税额|订单(?:号|编号)|数量|[x×]\s*\d", re.IGNORECASE)
_DISCOUNT_LINE_RE = re.compile(
    r"\s*(?:共减|优惠(?:券|金额)?|折扣|已优惠|立减)\s*[:：]?\s*[−-]?\s*[¥￥$]?\s*"
    + _PRICE_NUMBER + r"\s*元?\s*"
)
_MASKED_PRICE_RE = re.compile(r"\*|＊|[●■□?？…]|\.{2,}|遮挡|打码|马赛克")


class _OcrCollector:
    """Keep this invocation's original OCR context without altering providers."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self.results: list[Any] = []

    def recognize(self, image_path: Path, evidence_id: str) -> Any:
        result = self._provider.recognize(image_path, evidence_id)
        self.results.append(result)
        return result


def _price_literal(text: str) -> Decimal | None:
    match = _PRICE_LITERAL_RE.fullmatch(trim_text(text))
    if match is None:
        return None
    try:
        value = Decimal(match.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _labelled_prices(text: str, labels: re.Pattern[str]) -> list[Decimal]:
    values: list[Decimal] = []
    for match in labels.finditer(text):
        if labels is _TOTAL_LABEL_RE and re.search(
            r"(?:商品(?:金额)?|优惠(?:金额)?|折扣|减免|税额|运费)\s*$", text[:match.start()]
        ):
            # "优惠合计" is a discount, while "价税合计" remains a valid
            # inclusive receipt total. Do not turn a labelled component into payment.
            continue
        # The amount must immediately follow its own label; a later unit
        # price, order number or another monetary field cannot fill the gap.
        tail = re.sub(r"^[\s:：]+", "", text[match.end():])
        number = re.match(r"[¥￥$]?\s*(" + _PRICE_NUMBER + r")(?![\d.])", tail)
        if number is not None:
            try:
                value = Decimal(number.group(1).replace(",", ""))
            except InvalidOperation:
                continue
            if value.is_finite():
                values.append(value)
    return values


def _price_has_source(amount: Decimal, bfield: Any, ocr_results: list[Any]) -> bool:
    quote = str(getattr(bfield, "quote", "") or "")
    quoted = _price_literal(quote)
    if quoted is None:
        quoted_values = []
        for match in _PRICE_TOKEN_RE.finditer(quote):
            try:
                quoted_values.append(Decimal(match.group().replace(",", "")))
            except InvalidOperation:
                continue
        if amount not in quoted_values:
            return False
    elif quoted != amount:
        return False

    file_id = getattr(bfield, "source_evidence_id", None)
    block_id = getattr(bfield, "source_block_id", None)
    blocks = [block for result in ocr_results if result.evidence_id == file_id
              for block in result.blocks if block.evidence_id == file_id]
    source = next((block for block in blocks if block.text_block_id == block_id), None)
    if source is None:
        return False
    if _MASKED_PRICE_RE.search(quote) or _MASKED_PRICE_RE.search(source.text):
        return False

    paid: dict[str, list[Decimal]] = {}
    totals: dict[str, list[Decimal]] = {}
    has_paid_label = False
    for index, block in enumerate(blocks):
        text = trim_text(block.text)
        if _PAID_LABEL_RE.search(text):
            has_paid_label = True
            amounts = _labelled_prices(text, _PAID_LABEL_RE)
            if amounts and not _MASKED_PRICE_RE.search(text):
                paid[block.text_block_id] = amounts
            elif _PAID_LABEL_RE.fullmatch(text.rstrip(":： ")):
                # DeepSeek supplies full-image boxes. Use only reading order:
                # a label-only row may bind the next amount, optionally after
                # one explicit discount-only row, never arbitrary intervening text.
                following = index + 1
                if following < len(blocks) and _DISCOUNT_LINE_RE.fullmatch(blocks[following].text):
                    following += 1
                if following < len(blocks):
                    next_block = blocks[following]
                    next_text = trim_text(next_block.text)
                    value = _price_literal(next_text)
                    values = [value] if value is not None else _labelled_prices(next_text, _TOTAL_LABEL_RE)
                    if values and not _MASKED_PRICE_RE.search(next_text):
                        paid[next_block.text_block_id] = values
        total_values = _labelled_prices(text, _TOTAL_LABEL_RE)
        if total_values:
            totals[block.text_block_id] = total_values

    # A visible actual-payment section outranks product prices and advertising
    # "到手" offers. If it is masked or unreadable, leave the amount unknown.
    selected = paid if has_paid_label else totals
    if selected:
        distinct = {value for values in selected.values() for value in values}
        return len(distinct) == 1 and amount in selected.get(block_id, [])
    if has_paid_label or _NON_TOTAL_PRICE_RE.search(source.text):
        return False
    # Preserve standalone amount-only receipts/providers, while a currency
    # number inside an arbitrary title or identifier cannot act as a receipt.
    return _price_literal(source.text) == amount or bool(_labelled_prices(source.text, _PAID_LABEL_RE))


def _candidate(value: Any, evidence: list[dict[str, str]]) -> dict[str, Any]:
    if value is None:
        return {"value": None, "evidence": []}
    return {"value": value, "evidence": evidence}


def _evidence_of(bfield: Any) -> list[dict[str, str]]:
    if bfield is None:
        return []
    quote = getattr(bfield, "quote", None)
    file_id = getattr(bfield, "source_evidence_id", None)
    if isinstance(quote, str) and isinstance(file_id, str) and file_id:
        quote = trim_text(quote)
        try:
            valid = bool(quote) and utf16_len(quote) <= 500
        except UnicodeEncodeError:
            valid = False
        if valid:
            return [{"fileId": file_id, "quote": quote}]
    return []


def _first(by_name: dict[str, Any], names: tuple[str, ...]):
    for name in names:
        field = by_name.get(name)
        if field is not None and getattr(field, "value", None) is not None:
            return field
    return None


def _map_text(bfield: Any, limit: int, label: str, warnings: list[str]) -> dict[str, Any]:
    if bfield is None or getattr(bfield, "value", None) is None:
        return _candidate(None, [])
    value = trim_text(bfield.value) if isinstance(bfield.value, str) else ""
    try:
        valid = bool(value) and utf16_len(value) <= limit
    except UnicodeEncodeError:
        valid = False
    if not valid:
        warnings.append(f"字段 {label} 的候选值不合法，已置为未知")
        return _candidate(None, [])
    return _candidate(value, _evidence_of(bfield))


def _map_price(bfield: Any, warnings: list[str], ocr_results: list[Any]) -> dict[str, Any]:
    if bfield is None or getattr(bfield, "value", None) is None:
        return _candidate(None, [])
    try:
        amount = Decimal(str(bfield.value))
    except (InvalidOperation, ValueError):
        warnings.append("金额候选无法解析，已置为未知")
        return _candidate(None, [])
    if not amount.is_finite():
        warnings.append("金额候选不是有限数，已置为未知")
        return _candidate(None, [])
    if amount < 0 or amount > Decimal("999999.99"):
        warnings.append("金额候选超出允许范围，已置为未知")
        return _candidate(None, [])
    if not _price_has_source(amount, bfield, ocr_results):
        warnings.append("实付款原文缺失、遮挡或与候选不一致，金额已置为未知；不会用单价或到手价代替")
        return _candidate(None, [])
    if amount.is_zero():
        return _candidate(0, _evidence_of(bfield))

    # Decimal arithmetic rounds in the active global context. Work directly
    # with the coefficient/exponent so fractional cents cannot round to zero
    # or become an apparently valid cent amount, even for extreme exponents.
    _, digits, exponent = amount.as_tuple()
    shift = exponent + 2
    if shift < 0:
        fractional_digits = -shift
        if fractional_digits > len(digits) or any(digits[-fractional_digits:]):
            warnings.append("金额候选含无法表示的分以下小数，已置为未知")
            return _candidate(None, [])
        digits = digits[:-fractional_digits]
        shift = 0
    value = 0
    for digit in digits:
        value = value * 10 + digit
    if shift:
        value *= 10 ** shift
    return _candidate(value, _evidence_of(bfield))


def _map_date(bfield: Any, warnings: list[str], label: str) -> dict[str, Any]:
    if bfield is None or getattr(bfield, "value", None) is None:
        return _candidate(None, [])
    try:
        parsed = date.fromisoformat(str(bfield.value))
    except ValueError:
        warnings.append(f"字段 {label} 的日期候选非法，已置为未知")
        return _candidate(None, [])
    if label == "purchaseDate" and parsed > shanghai_today():
        warnings.append("购买日期候选晚于今天，已置为未知")
        return _candidate(None, [])
    if label == "deadline":
        # A relative return/price-protection period is not an explicit expiry
        # date, even when a purchase date happens to be present elsewhere.
        dates = re.findall(r"(?:保修)?(?:到期|截止)(?:日期|时间)?\s*[:：]?\s*(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?:日)?(?!\d)"
                           r"|有效期至\s*[:：]?\s*(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?:日)?(?!\d)", str(bfield.quote or ""))
        dates = [parts[:3] if parts[0] else parts[3:] for parts in dates]
        if not any((int(year), int(month), int(day)) == (parsed.year, parsed.month, parsed.day)
                   for year, month, day in dates):
            warnings.append("到期日期缺少原文明示日期，已置为未知，不根据退货或价保期限推算")
            return _candidate(None, [])
    return _candidate(parsed.isoformat(), _evidence_of(bfield))


def _map_duration(by_name: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    value_field = by_name.get("warranty_duration_value")
    unit_field = by_name.get("warranty_duration_unit")
    if value_field is None or getattr(value_field, "value", None) is None:
        return _candidate(None, [])
    try:
        quantity = int(str(value_field.value))
    except ValueError:
        return _candidate(None, [])
    if quantity <= 0:
        return _candidate(None, [])
    quote = str(getattr(value_field, "quote", "") or "")
    if re.search(r"赠品|赠送", quote) and re.search(r"Apple\s*Care\s*\+|AC\s*\+", quote, re.IGNORECASE):
        warnings.append("赠品保障服务不能直接作为主商品保修时长，已置为未知")
        return _candidate(None, [])
    if not re.search(r"保修|质保", quote):
        warnings.append("保修时长缺少明确保修原文，退货/价保时长不能代替保修时长")
        return _candidate(None, [])
    unit_raw = trim_text(str(getattr(unit_field, "value", "") or "")).lower() if unit_field else ""
    units = {"个月": "month", "月": "month", "年": "year", "天": "day", "日": "day"}
    stated = re.findall(r"(?:保修|质保)(?:期限|时长|期)?\s*[:：为]?\s*([0-9一二两三四五六七八九十百零]+)\s*(个月|月|年|天|日)", quote)
    stated.extend(re.findall(r"([0-9一二两三四五六七八九十百零]+)\s*(个月|月|年|天|日)\s*(?:全)?(?:保修|质保)", quote))
    if unit_raw not in _UNIT_CN or not any(parse_duration_quantity(number) == quantity and units[unit] == unit_raw for number, unit in stated):
        warnings.append("保修时长与明确保修原文不一致，已置为未知")
        return _candidate(None, [])
    unit_cn = _UNIT_CN.get(unit_raw, unit_raw)
    text = trim_text(f"{quantity}{unit_cn}")
    try:
        valid = bool(text) and utf16_len(text) <= 120
    except UnicodeEncodeError:
        valid = False
    if not valid:
        warnings.append("时长候选不合法，已置为未知")
        return _candidate(None, [])
    return _candidate(text, _evidence_of(value_field))


def _map_model(bfield: Any, warnings: list[str]) -> dict[str, Any]:
    if getattr(getattr(bfield, "status", None), "value", None) == "CONFLICT":
        warnings.append("型号/规格存在冲突，已置为未知，请人工核对")
        return _candidate(None, [])
    candidate = _map_text(bfield, 60, "model", warnings)
    if candidate["value"] is not None:
        for source in getattr(bfield, "alternatives", []):
            for reference in _evidence_of(source):
                if reference not in candidate["evidence"]:
                    candidate["evidence"].append(reference)
    return candidate


def _map_policies(result: Any, by_name: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    parts: list[Any] = []
    policies = getattr(result, "policy_candidates", None)
    if policies is not None:
        # Explicitly empty/invalid/conflicting policy metadata must never be
        # resurrected by the old single-commitment fields.
        if any(getattr(policy.status, "value", None) != "PENDING" for policy in policies):
            warnings.append("承诺或适用条件缺失、无效或存在冲突，已置为未知，请核对完整原文")
            return _candidate(None, [])
        for policy in policies:
            parts.extend(policy.statements)
            parts.extend(policy.conditions)
    else:
        commitment = by_name.get("merchant_commitment")
        conditions = by_name.get("commitment_conditions")
        if any(getattr(getattr(field, "status", None), "value", None) == "CONFLICT"
               for field in (commitment, conditions)):
            warnings.append("承诺或适用条件存在冲突，已置为未知，请人工核对")
            return _candidate(None, [])
        if getattr(commitment, "value", None) is None:
            return _candidate(None, [])
        if getattr(conditions, "reason", None) in ("来源引用无法核验", "字段值类型不符合语义"):
            warnings.append("承诺条件无法完整核验，已置为未知")
            return _candidate(None, [])
        parts.append(commitment)
        warnings.append("未返回完整政策分组，请对照原图核对其他退货、价保及适用条件")
        if getattr(conditions, "value", None) is not None:
            parts.append(conditions)
    texts: list[str] = []
    evidence: list[dict[str, str]] = []
    for part in parts:
        references = _evidence_of(part)
        if not references:
            warnings.append("承诺原文过长或缺少完整依据，已置为未知，未截断适用条件")
            return _candidate(None, [])
        text = references[0]["quote"]
        if text not in texts:
            texts.append(text)
        for reference in references:
            if reference not in evidence:
                evidence.append(reference)
    if not texts:
        return _candidate(None, [])
    value = "\n".join(texts)
    try:
        valid = utf16_len(value) <= 500
    except UnicodeError:
        valid = False
    if not valid:
        warnings.append("完整承诺与适用条件超过500字长度限制，已置为未知，请人工整理；未截断原文")
        return _candidate(None, [])
    return _candidate(value, evidence)


def _map_category(hints: list[Any], warnings: list[str]) -> dict[str, Any]:
    from buycare.modules.extraction.domain import OCR_CATEGORY_NAMES

    categories: dict[str, list[dict[str, str]]] = {}
    for hint in hints:
        value = getattr(hint, "value", None)
        if not isinstance(value, str) or value == "未分类" or value not in OCR_CATEGORY_NAMES:
            continue
        evidence = _evidence_of(hint)
        if not evidence:
            continue
        references = categories.setdefault(value, [])
        for reference in evidence:
            if reference not in references:
                references.append(reference)
    if len(categories) > 1:
        warnings.append("不同凭证的商品分类提示存在冲突，分类已置为未知，请手动选择")
        return _candidate(None, [])
    if not categories:
        return _candidate(None, [])
    value, evidence = next(iter(categories.items()))
    warnings.append("商品分类根据商品描述推断，仅为可编辑建议，请人工核对")
    return _candidate(value, evidence)


def run_extraction(
    item_id: str,
    files: list[tuple[str, Path]],
    ocr_provider: Any,
    extraction_provider: Any,
) -> dict[str, Any]:
    """执行 OCR -> 结构化提取 -> 映射，返回契约 ExtractionResult 结构。"""
    from buycare.modules.extraction.service import ExtractionService

    collected_ocr = _OcrCollector(ocr_provider)
    service = ExtractionService(collected_ocr, extraction_provider)
    result = service.run(item_id, files)
    by_name = {field.name: field for field in result.fields}

    warnings: list[str] = []
    fields: dict[str, Any] = {
        "name": _map_text(by_name.get("product_name"), 60, "name", warnings),
        "model": _map_model(by_name.get("product_model"), warnings),
        "category": _map_category(result.category_hints, warnings),
        "merchant": _map_text(by_name.get("merchant"), 60, "merchant", warnings),
        "priceInCents": _map_price(by_name.get("amount"), warnings, collected_ocr.results),
        "purchaseDate": _map_date(_first(by_name, _DATE_FIELDS), warnings, "purchaseDate"),
        "quote": _map_policies(result, by_name, warnings),
        "duration": _map_duration(by_name, warnings),
        "deadline": _map_date(by_name.get("stated_expiry_date"), warnings, "deadline"),
    }
    for name in EXTRACTION_FIELD_NAMES:
        fields.setdefault(name, _candidate(None, []))
        candidate = fields[name]
        if candidate["value"] is not None and not candidate["evidence"]:
            candidate["value"] = None
            warnings.append(f"字段 {name} 缺少原文依据，已置为未知")
    return {"fields": fields, "warnings": user_facing_warnings(
        list(result.notes), warnings, by_name, fields, getattr(result, "policy_candidates", None),
    )}
