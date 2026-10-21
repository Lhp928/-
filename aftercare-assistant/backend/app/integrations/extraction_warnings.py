"""API 提示白名单：内部校验原因和提供方备注永不直接返回浏览器。"""

from __future__ import annotations

import re
from typing import Any

_FIELDS = {
    "product_name": "name", "product_model": "model", "merchant": "merchant",
    "amount": "priceInCents", "order_date": "purchaseDate", "payment_date": "purchaseDate",
    "delivery_date": "purchaseDate", "stated_expiry_date": "deadline",
    "warranty_duration_value": "duration", "warranty_duration_unit": "duration",
    "warranty_start_date": "duration", "warranty_start_basis": "duration",
    "merchant_commitment": "quote", "commitment_conditions": "quote",
}
_LABELS = {
    "name": "商品名称", "model": "规格", "category": "商品分类", "merchant": "商家",
    "priceInCents": "实付金额", "purchaseDate": "购买日期", "quote": "售后承诺",
    "duration": "保修时长", "deadline": "截止日期",
}
_ORDER = tuple(_LABELS)
_GENERAL = "部分信息暂未识别清楚，请对照原图核对或重新识别"
_MODEL_MISSING = "未提取到规格，请手动填写"
_FIELD_NOTE = re.compile(r"\A字段 ([A-Za-z_][A-Za-z0-9_]*) 未通过核验")
_TEXT_INVALID = re.compile(r"\A字段 (name|model|merchant) 的候选值不合法，已置为未知\Z")
_DATE_INVALID = re.compile(r"\A字段 (purchaseDate|deadline) 的日期候选非法，已置为未知\Z")
_NO_EVIDENCE = re.compile(r"\A字段 ([A-Za-z_][A-Za-z0-9_]*) 缺少原文依据，已置为未知\Z")

# Keys are exact local messages, never substrings which could echo arbitrary
# provider text. Values are fixed (API field, priority, user-facing message).
_KNOWN: dict[str, tuple[str, int, str]] = {
    "金额候选无法解析，已置为未知": ("priceInCents", 2, "未能确认实付金额，请对照原图手动填写"),
    "金额候选不是有限数，已置为未知": ("priceInCents", 2, "未能确认实付金额，请对照原图手动填写"),
    "金额候选超出允许范围，已置为未知": ("priceInCents", 2, "实付金额超出可填写范围，请核对原图后手动填写"),
    "实付款原文缺失、遮挡或与候选不一致，金额已置为未知；不会用单价或到手价代替":
        ("priceInCents", 2, "实付款未显示清楚或与识别金额不一致，请对照原图手动填写；不要使用单价或到手价代替"),
    "金额候选含无法表示的分以下小数，已置为未知":
        ("priceInCents", 2, "实付金额的小数位不清楚，请核对原图后按元、角、分填写"),
    "购买日期候选晚于今天，已置为未知": ("purchaseDate", 2, "购买日期晚于今天，请核对原图后手动填写"),
    "到期日期缺少原文明示日期，已置为未知，不根据退货或价保期限推算":
        ("deadline", 2, "未找到原文明示日期，请对照原图填写截止日期；不能仅按退货或价保天数推算"),
    "赠品保障服务不能直接作为主商品保修时长，已置为未知":
        ("duration", 2, "赠品保障服务不能代替主商品保修，请核对原图后手动填写保修时长"),
    "保修时长缺少明确保修原文，退货/价保时长不能代替保修时长":
        ("duration", 2, "未找到明确保修说明，请手动填写保修时长；退货或价保天数不能代替保修"),
    "保修时长与明确保修原文不一致，已置为未知":
        ("duration", 2, "保修时长与原图不一致，请对照保修说明手动填写"),
    "时长候选不合法，已置为未知": ("duration", 2, "未能确认保修时长，请对照原图手动填写"),
    "型号/规格存在冲突，已置为未知，请人工核对":
        ("model", 3, "型号/规格信息存在冲突，请对照原图核对后手动填写"),
    "承诺或适用条件缺失、无效或存在冲突，已置为未知，请核对完整原文":
        ("quote", 2, "售后承诺或适用条件不完整，请对照原图逐项核对后手动填写"),
    "承诺或适用条件存在冲突，已置为未知，请人工核对":
        ("quote", 3, "售后承诺或适用条件存在冲突，请对照原图逐项核对后手动填写"),
    "承诺条件无法完整核验，已置为未知":
        ("quote", 2, "售后承诺的适用条件未能确认，请对照完整原图手动填写"),
    "未返回完整政策分组，请对照原图核对其他退货、价保及适用条件":
        ("quote", 1, "请对照原图补充其他退货、价保承诺及适用条件"),
    "承诺原文过长或缺少完整依据，已置为未知，未截断适用条件":
        ("quote", 2, "售后承诺未完整识别，请对照原图手动整理；系统未截断适用条件"),
    "完整承诺与适用条件超过500字长度限制，已置为未知，请人工整理；未截断原文":
        ("quote", 2, "售后承诺内容较长，请对照原图手动整理；系统未截断适用条件"),
    "不同凭证的商品分类提示存在冲突，分类已置为未知，请手动选择":
        ("category", 3, "不同凭证的商品分类存在冲突，请核对商品后手动选择"),
    "商品分类根据商品描述推断，仅为可编辑建议，请人工核对":
        ("category", 1, "商品分类根据商品描述推断，仅为可编辑建议，请人工核对"),
    "分类提示与本次凭证不一致，已置为未知":
        ("category", 2, "未能根据本次凭证确认商品分类，请对照原图手动选择"),
    "分类提示缺少可核对的商品名称依据，已置为未知":
        ("category", 2, "分类缺少可核对的商品名称依据，请对照原图手动选择"),
    "型号括号内容未完整显示，仅保留完整可见部分，请人工核对":
        ("model", 1, "规格显示不完整，请对照原图核对已识别内容并手动补充"),
    "型号与规格分散在不同原文标签中，请对照原图补充完整规格":
        ("model", 1, "规格信息分散在原图不同位置，请对照原图补充完整规格"),
    "商品名称误用了规格信息，缺少独立商品名称依据，请手动填写":
        ("name", 2, "未提取到商品名称，请对照原图手动填写"),
    "政策原文混有无关个人信息，无法安全分离完整条款，已置为未知":
        ("quote", 2, "售后承诺混有不需要的个人信息，请对照原图仅填写相关条款和适用条件"),
    "政策或适用条件来源无法完整核验，已置为未知":
        ("quote", 2, "售后承诺或适用条件未完整识别，请对照原图手动填写"),
}


def _missing(field: str) -> str:
    if field == "model":
        return _MODEL_MISSING
    if field == "category":
        return "未能确认商品分类，请对照原图手动选择"
    return f"未能确认{_LABELS[field]}，请对照原图手动填写"


def user_facing_warnings(
    notes: list[Any], mapped_warnings: list[str], by_name: dict[str, Any],
    fields: dict[str, Any], policies: list[Any] | None = None,
) -> list[str]:
    """只格式化本次提示/冲突；普通空值不凭空生成九条失败提示。"""
    chosen: dict[str, tuple[int, str]] = {}
    general = False

    def emit(field: str, priority: int, message: str) -> None:
        # A failed model always uses the exact user-approved missing wording.
        if field == "model" and fields["model"]["value"] is None and priority < 3:
            message = _MODEL_MISSING
        if field not in chosen or priority > chosen[field][0]:
            chosen[field] = (priority, message)

    for raw in [*notes, *mapped_warnings]:
        if not isinstance(raw, str):
            general = True
            continue
        known = _KNOWN.get(raw)
        if known is not None:
            emit(*known)
            continue
        match = _FIELD_NOTE.match(raw)
        if match is not None:
            field = _FIELDS.get(match.group(1))
            if field is not None:
                if raw.partition("：")[2] == "来源引用无法核验" and field != "model":
                    emit(field, 2, f"{_LABELS[field]}缺少原文依据，请对照原图手动填写")
                else:
                    emit(field, 1, _missing(field))
                continue
        match = _TEXT_INVALID.fullmatch(raw) or _DATE_INVALID.fullmatch(raw)
        if match is not None:
            emit(match.group(1), 2, _missing(match.group(1)))
            continue
        match = _NO_EVIDENCE.fullmatch(raw)
        if match is not None and match.group(1) in _LABELS:
            field = match.group(1)
            emit(field, 2, f"{_LABELS[field]}缺少原文依据，请对照原图手动填写")
            continue
        # Unknown notes can contain OCR, credentials, paths or model reasoning.
        # Never interpolate, truncate or partially redact them into the output.
        general = True

    for internal, candidate in by_name.items():
        field = _FIELDS.get(internal)
        if (field is not None and fields[field]["value"] is None
            and getattr(getattr(candidate, "status", None), "value", None) == "CONFLICT"):
            label = "型号/规格" if field == "model" else _LABELS[field]
            emit(field, 3, f"{label}信息存在冲突，请对照原图核对后手动填写")
    if any(getattr(getattr(policy, "status", None), "value", None) == "CONFLICT" for policy in (policies or [])):
        emit("quote", 3, "售后承诺或适用条件存在冲突，请对照原图逐项核对后手动填写")

    result = [chosen[field][1] for field in _ORDER if field in chosen]
    if general:
        result.append(_GENERAL)
    return list(dict.fromkeys(result))
