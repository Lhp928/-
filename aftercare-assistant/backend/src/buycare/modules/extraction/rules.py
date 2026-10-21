"""Pure literal-source rules shared by adapters and extraction validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal


# Explicit variant labels complement selected-SKU rows; titles are not guesses.
MODEL_LABEL_RE = re.compile(
    r"(?:商品型号|产品型号|规格型号|商品规格|型号|规格|配置|SKU|颜色|色号|款式|版本|容量|功率|尺寸|尺码|材质|套餐)\s*[:：]\s*([^;；\n\r]+?)"
    r"(?=\s*(?:(?:商家|商户|店铺|卖家|实付金额|实付|金额|下单日期|订单日期|支付日期|"
    r"收货地址|姓名|手机号|电话|商品型号|产品型号|规格型号|商品规格|型号|规格|配置|SKU|"
    r"颜色|色号|款式|版本|容量|功率|尺寸|尺码|材质|套餐)\s*[:：]|[;；\n\r])|$)",
    re.IGNORECASE,
)

_SELECTED_SKU_RE = re.compile(
    r"^\s*(?:(?:(?:数量|quantity|qty)\s*[:：]?\s*(?:[x×]\s*)?|[x×]\s*)[1-9]\d{0,3}\s*"
    r"(?:[,，;；]\s*|\s+(?=\S)|(?=(?:颜色|版本|款式|尺寸|尺码|容量|功率)\s*[:：]))"
    r"|(?:已选择|已选|所选)\s*[:：]?\s*)(?P<value>[^\r\n]+?)\s*$", re.IGNORECASE,
)
_VARIANT_ATTRIBUTE_RE = re.compile(
    r"【[^【】]{1,40}】|\[[^\[\]]{1,40}\]"
    r"|\d+(?:\.\d+)?\s*[*x×]\s*\d+(?:\.\d+)?\s*(?:cm|mm|m|厘米|毫米)"
    r"|\d+(?:\.\d+)?\s*(?:GB|TB|MB|mL|L|kg|g|cm|mm|英寸|寸|W|瓦)(?=$|[^A-Za-z])"
    r"|(?:颜色|尺码|尺寸|容量|款式|版本|材质|功率)\s*[:：]", re.IGNORECASE,
)
_ATTRIBUTE_LABEL_RE = re.compile(r"(?:颜色|色号|版本|款式|尺寸|尺码|容量|功率|材质|套餐)\s*[:：]\s*")
_NOT_VARIANT_RE = re.compile(
    r"(?:商品名称|商品名|品名|商家|商户|店铺|卖家|订单(?:编号|时间|日期|号)?|下单(?:时间|日期)?|"
    r"支付(?:时间|日期)?|付款(?:时间|日期)?|实付(?:金额)?|金额|合计|单价|价格|收货人|收件人|"
    r"收货地址|手机号(?:码)?|电话|姓名|地址)\s*[:：]"
    r"|旗舰店|专卖店|商店|店铺|官方店|自营店|直营店|有限公司|[¥￥$]|\d\s*元"
    r"|实付|支付金额|付款金额|合计金额|应付金额|订单编号|订单号|订单时间|订单日期|"
    r"下单时间|下单日期|支付时间|付款时间|收货人|收件人|收货地址|手机号|姓名|"
    r"电话(?:号码)?\s*[:：]?\s*(?:\+?\d|\*+)|"
    r"联系方式|价格|单价|总价|合计|金额|商品名称|商品名|品名"
    r"|(?:^|[,，;；])\s*[^,，;；]*店(?:【[^】]*】)?(?=[,，;；]|$)"
    r"|(?<!\d)\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}(?:日)?(?!\d)"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ModelSource:
    role: str
    value: str
    quote: str
    attributes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ModelContext:
    source: ModelSource
    primary_index: int
    supporting_indices: tuple[int, ...] = ()
    wrapped: bool = False


_QUANTITY_ONLY_RE = re.compile(r"^\s*(?:(?:数量|quantity|qty)\s*[:：]?\s*(?:[x×]\s*)?|[x×]\s*)[1-9]\d{0,3}\s*$", re.IGNORECASE)
_PURE_PRICE_RE = re.compile(r"^\s*[¥￥$]\s*\d+(?:\.\d{1,2})?\s*$")
_CODE_COLOUR_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*\d[A-Za-z0-9-]*[\u4e00-\u9fff]{1,15}(?:色|黑|白|红|蓝|灰|绿|粉|紫|棕|金|银|橙|黄|青)$")
_COLOUR_RE = re.compile(r"(?:[\u4e00-\u9fff]{0,6}(?:黑|白|红|蓝|灰|绿|粉|紫|棕|米|银|金|橙|黄|青)(?:色)?|透明(?:色)?|星光色)")
_SHORT_MODEL_CODE_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_/][A-Za-z0-9]+){0,4}")
_COLOUR_VERSION_RE = re.compile(
    r"(?P<colour>[^【】\[\]()（）\r\n]{1,10}?)\s*[-－—/·]\s*"
    r"(?P<version>[A-Za-z0-9\u4e00-\u9fff]{1,16}(?:版|款))"
)
_PRODUCT_TITLE_LABEL_RE = re.compile(r"^\s*(?:商品名称|产品名称|商品标题|商品名|品名)\s*[:：]\s*\S")
_SKU_GROUP_BOUNDARY_RE = re.compile(r"赠品|赠送|附赠|其他商品|另购|退货|价保|保修|物流|运费|收货|售后")


def _is_colour_version(value: str) -> bool:
    """A complete compact choice, not a product title mentioning a colour."""
    match = _COLOUR_VERSION_RE.fullmatch(value)
    return bool(match and _COLOUR_RE.fullmatch(match.group("colour").strip())
                and not _NOT_VARIANT_RE.search(value))


def _is_colour_version_choice(value: str) -> bool:
    if _is_colour_version(value):
        return True
    match = re.fullmatch(r"(.+?)\s*(?:【[^【】\r\n]{1,40}】|\[[^\[\]\r\n]{1,40}\])", value)
    return bool(match and _is_colour_version(match.group(1).strip()))


def visible_model_prefix(value: str) -> str:
    """Drop an unfinished suffix only after a complete visible choice."""
    pairs = {"【": "】", "[": "]", "(": ")", "（": "）"}
    for index, char in enumerate(value):
        if char in pairs and pairs[char] not in value[index + 1:]:
            prefix = value[:index].strip()
            return prefix if (_CODE_COLOUR_RE.fullmatch(prefix) or _is_colour_version(prefix)) else value
    return value


def _has_selected_attribute(value: str) -> bool:
    return bool(_VARIANT_ATTRIBUTE_RE.search(value)
                or _CODE_COLOUR_RE.fullmatch(value)
                or _COLOUR_RE.fullmatch(value)
                or _is_colour_version_choice(value)
                or (len(value) <= 40 and _SHORT_MODEL_CODE_RE.fullmatch(value))
                or re.fullmatch(r"(?:黑|白|红|蓝|灰|绿|粉|紫|棕|米|银|金)(?:色)?\s*[,，;；].{1,40}", value)
                or re.fullmatch(r"[^\W\d_][^,，;；]{1,39}[*×x][1-9]\d{0,2}", value))


def _has_detached_attribute(value: str) -> bool:
    # A nearby quantity must not authorize an arbitrary product title merely
    # because its marketing text mentions a capacity. These are complete,
    # compact choice formats rather than a free-text substring heuristic.
    return bool(
        _ATTRIBUTE_LABEL_RE.match(value)
        or _COLOUR_RE.fullmatch(value)
        or _is_colour_version_choice(value)
        or (len(value) <= 40 and _SHORT_MODEL_CODE_RE.fullmatch(value))
        or re.fullmatch(r"(?:黑|白|红|蓝|灰|绿|粉|紫|棕|米|银|金)(?:色)?\s*[,，;；].{1,40}", value)
        or re.fullmatch(r"[^\W\d_][^\s,，;；]{1,39}[*×x][1-9]\d{0,2}", value)
        or re.fullmatch(r"\d+(?:\.\d+)?\s*(?:GB|TB|MB|W|瓦)", value, re.IGNORECASE)
        or re.fullmatch(r"\d+(?:\.\d+)?\s*[*×x]\s*\d+(?:\.\d+)?\s*(?:cm|mm|m|厘米|毫米)(?:【[^【】]{1,30}】)?", value, re.IGNORECASE)
    )


def _selected_attributes(value: str) -> tuple[tuple[str, str], ...]:
    grouped: dict[str, list[str]] = {}
    # A common capacity/power in the detail must not hide different chosen
    # colours or versions (white wireless 30W vs black wired 30W).
    choice_head = re.split(r"[【\[]", value, maxsplit=1)[0].strip()
    choice = _COLOUR_VERSION_RE.fullmatch(choice_head) if _is_colour_version(choice_head) else None
    if choice:
        grouped["colour"] = [choice.group("colour").strip()]
        grouped["version"] = [choice.group("version")]
    for part in re.split(r"[,，;；]|(?=(?:颜色|色号|版本|款式|尺寸|尺码|容量|功率|材质|套餐)\s*[:：])", value):
        part = part.strip()
        if not part or (choice and part == choice_head):
            continue
        attribute = _ATTRIBUTE_LABEL_RE.sub("", part)
        if re.search(r"\d+(?:\.\d+)?\s*[*x×]\s*\d+|(?:尺寸|尺码)\s*[:：]|\d\s*(?:cm|mm|英寸|寸)\b", part, re.IGNORECASE):
            role = "size"
        elif re.search(r"\d\s*(?:GB|TB|MB|mL|L)\b|容量\s*[:：]", part, re.IGNORECASE):
            role = "capacity"
        elif re.search(r"\d\s*(?:W|瓦)(?=$|[^A-Za-z])|功率\s*[:：]", part, re.IGNORECASE):
            role = "power"
        elif re.match(r"(?:颜色|色号)\s*[:：]", part) or _COLOUR_RE.fullmatch(attribute):
            role = "colour"
        elif re.match(r"材质\s*[:：]", part):
            role = "material"
        elif re.match(r"套餐\s*[:：]", part):
            role = "package"
        elif re.match(r"版本\s*[:：]", part):
            role = "version"
        elif _SHORT_MODEL_CODE_RE.fullmatch(attribute):
            role = "model_code"
        else:
            role = "style"
        grouped.setdefault(role, []).append(attribute)
    return tuple((role, "，".join(parts)) for role, parts in grouped.items())


def find_model_sources(text: str) -> list[ModelSource]:
    """Recognize labelled variants or a self-contained selected-SKU row.

    The quantity/selection marker or explicit attribute label must occur in
    the very same OCR block. Attributes need not contain units or brackets.
    Nearby titles, arbitrary free text, and detached attributes are not evidence.
    """
    sources: list[ModelSource] = []
    selected = _SELECTED_SKU_RE.fullmatch(text)
    # A labelled specification inside a mixed selected row must not bypass
    # that row's rejection and re-expose a telephone/order/price in its quote.
    if selected and _NOT_VARIANT_RE.search(selected.group("value")):
        return []
    for match in MODEL_LABEL_RE.finditer(text):
        label = re.split(r"[:：]", match.group(0), 1)[0].strip().lower()
        value = match.group(1).strip()
        if _NOT_VARIANT_RE.search(value):
            continue
        if _ATTRIBUTE_LABEL_RE.match(match.group(0)):
            sources.append(ModelSource("selected_sku", value, match.group(0), _selected_attributes(match.group(0))))
        else:
            role = "型号" if label in ("商品型号", "产品型号", "规格型号", "型号") else label
            sources.append(ModelSource(role, value, match.group(0)))
    if selected:
        raw_value = selected.group("value").strip()
        value = visible_model_prefix(raw_value)
        # A quantity is not sufficient: the row must actually contain a
        # recognizable variant attribute, not a price, date, store or title.
        if (value and not _NOT_VARIANT_RE.search(value)
            and _has_selected_attribute(value)):
            # Prefer the complete selected row over an embedded attribute
            # label, while retaining each labelled part for source checks.
            sources.insert(0, ModelSource("selected_sku", value, raw_value, _selected_attributes(value)))
    return sources


def find_model_contexts(texts: list[str]) -> list[ModelContext]:
    """Bind narrow selected-row continuations to their actual OCR parts.

    No virtual OCR block or concatenated quotation is created. A standalone
    quantity only qualifies the immediately following short attribute row.
    An open bracket may continue past at most one pure-price block.
    """
    contexts = [ModelContext(source, index) for index, text in enumerate(texts)
                for source in find_model_sources(text)]
    pairs = {"【": "】", "[": "]", "(": ")", "（": "）"}
    for index, text in enumerate(texts):
        # Some order cards place the quantity to the right of the SKU. OCR
        # preserves it as a separate block before OR after that row. Accept
        # a compact colour/version choice in that local card context, even
        # when its optional bracket detail is clipped by the UI.
        raw_attribute = text.strip()
        attribute = visible_model_prefix(raw_attribute)
        if _is_colour_version_choice(attribute) and not _NOT_VARIANT_RE.search(raw_attribute):
            neighbors: list[int] = []
            for direction in (-1, 1):
                adjacent = index + direction
                if 0 <= adjacent < len(texts) and _PURE_PRICE_RE.fullmatch(texts[adjacent]):
                    adjacent += direction
                # A pipe-led continuation belongs to the clipped detail, not
                # to the retained value. It cannot carry unrelated fields.
                if (direction == 1 and attribute != raw_attribute
                    and 0 <= adjacent < len(texts)
                    and re.fullmatch(r"\s*[|｜][^;\r\n]{1,80}", texts[adjacent])
                    and not _NOT_VARIANT_RE.search(texts[adjacent])
                    and not _SKU_GROUP_BOUNDARY_RE.search(texts[adjacent])):
                    adjacent += direction
                if 0 <= adjacent < len(texts) and _QUANTITY_ONLY_RE.fullmatch(texts[adjacent]):
                    neighbors.append(adjacent)
            preceding = index - 1
            if preceding >= 0 and _PURE_PRICE_RE.fullmatch(texts[preceding]):
                preceding -= 1
            has_title = preceding >= 0 and _PRODUCT_TITLE_LABEL_RE.match(texts[preceding])
            if neighbors or has_title:
                source = ModelSource("selected_sku", attribute, raw_attribute, _selected_attributes(attribute))
                # Quantity/title establish the role, not additional field
                # values. Keep evidence on the actual visible SKU block only.
                contexts.append(ModelContext(source, index))
        if _QUANTITY_ONLY_RE.fullmatch(text) and index + 1 < len(texts):
            attribute = texts[index + 1].strip()
            try:
                short = len(attribute.encode("utf-16-le")) // 2 <= 60
            except UnicodeError:
                short = False
            if short and attribute and not _NOT_VARIANT_RE.search(attribute) and _has_detached_attribute(attribute):
                source = ModelSource("selected_sku", attribute, attribute, _selected_attributes(attribute))
                contexts.append(ModelContext(source, index + 1, (index,)))
        selected = _SELECTED_SKU_RE.fullmatch(text)
        if selected is None:
            continue
        head = selected.group("value").strip()
        if not head or head[-1] not in pairs or _NOT_VARIANT_RE.search(head):
            continue
        following = index + 1
        if following < len(texts) and _PURE_PRICE_RE.fullmatch(texts[following]):
            following += 1
        if following >= len(texts):
            continue
        tail = texts[following].strip()
        closing = pairs[head[-1]]
        # The tail must complete exactly this bracket, optionally followed by
        # a visible package count. Never cross a title, policy or private field.
        if (not re.fullmatch(r"[^【】\[\]()（）\r\n]{1,30}" + re.escape(closing) + r"(?:\s*\d{1,3}\s*(?:对|个|件|套|只|包|盒))?", tail)
            or _NOT_VARIANT_RE.search(tail)):
            continue
        content = tail.split(closing, 1)[0].strip()
        if re.fullmatch(r"[\d.,+\-\s]+", content):
            continue
        value = head + tail
        source = ModelSource("selected_sku", value, head, _selected_attributes(value))
        contexts.append(ModelContext(source, index, (following,), wrapped=True))
    return contexts


def selected_attributes_conflict(role: str, left: str, right: str) -> bool:
    """Compare numeric attributes as measurements, not digit substrings."""
    def compact(value: str) -> str:
        return re.sub(r"[\s\ufeff]+", "", value).lower().replace("×", "*")

    left, right = compact(left), compact(right)
    if role == "model_code":
        return left != right
    if role in ("capacity", "size", "power"):
        unit_map = {"厘米": "cm", "毫米": "mm", "瓦": "w"}
        if role in ("capacity", "power"):
            units = "gb|tb|mb|ml|l" if role == "capacity" else "w|瓦"
            pattern = r"(?<![\d.])(\d+(?:\.\d+)?)(" + units + r")(?![A-Za-z])"
            measurements = lambda value: {(Decimal(number), unit_map.get(unit, unit)) for number, unit in re.findall(pattern, value)}
        else:
            pattern = r"(?<![\d.])(\d+(?:\.\d+)?)[*x](\d+(?:\.\d+)?)(cm|mm|m|厘米|毫米)(?![A-Za-z])"
            measurements = lambda value: {(Decimal(first), Decimal(second), unit_map.get(unit, unit))
                                          for first, second, unit in re.findall(pattern, value)}
        left_numbers, right_numbers = measurements(left), measurements(right)
        if left_numbers or right_numbers:
            if not left_numbers or not right_numbers or not (left_numbers <= right_numbers or right_numbers <= left_numbers):
                return True
            left_qualifiers = re.findall(r"【([^】]+)】|\[([^\]]+)\]", left)
            right_qualifiers = re.findall(r"【([^】]+)】|\[([^\]]+)\]", right)
            return bool(left_qualifiers and right_qualifiers and left_qualifiers != right_qualifiers)
        return left != right
    # Style descriptions may be extended by a bracketed detail, but X1 must
    # not become compatible with X12 simply because its digits are a prefix.
    return not (re.search(r"(?<![\d.])" + re.escape(left) + r"(?![\d.])", right)
                or re.search(r"(?<![\d.])" + re.escape(right) + r"(?![\d.])", left))


def preferred_model_value(source: ModelSource) -> str | None:
    """Choose a complete visible value/attribute, never truncate inside it."""
    visible_value = source.value
    parts = [visible_value]
    if source.role == "selected_sku":
        parts.extend(part.strip() for part in re.split(r"[,，;；]", visible_value)
                     if _VARIANT_ATTRIBUTE_RE.search(part))
    for part in parts:
        try:
            if part and len(part.encode("utf-16-le")) // 2 <= 60:
                return part
        except UnicodeError:
            return None
    return None


def model_source_supports_value(source: ModelSource, value: str) -> bool:
    normalized_value = _ATTRIBUTE_LABEL_RE.sub("", value) if source.role == "selected_sku" else value
    normalized = re.sub(r"[\s\ufeff]+", "", normalized_value)
    source_text = _ATTRIBUTE_LABEL_RE.sub("", source.value) if source.role == "selected_sku" else source.value
    if not normalized or normalized not in re.sub(r"[\s\ufeff]+", "", source_text):
        return False
    if source.role != "selected_sku":
        return True
    if _SHORT_MODEL_CODE_RE.fullmatch(normalized_value.strip()):
        return bool(re.search(r"(?<![A-Za-z0-9_/-])" + re.escape(normalized_value.strip())
                              + r"(?![A-Za-z0-9_/-])", source_text))
    # An attribute row cannot substantiate its quantity or a stray digit from
    # a dimension. Accept a complete visible attribute, or an explicit unit/
    # bracketed attribute span, rather than any substring in the row.
    if _has_selected_attribute(value):
        return True
    return (not re.fullmatch(r"[\d.,，]+", normalized)
            and any(normalized == re.sub(r"[\s\ufeff]+", "", part)
                    for part in re.split(r"[,，;；]", source_text)))


def model_quote_supports_value(source: ModelSource, value: str, quote: str) -> bool:
    if source.role == "selected_sku":
        quote = _ATTRIBUTE_LABEL_RE.sub("", quote)
        value = _ATTRIBUTE_LABEL_RE.sub("", value)
        if _SHORT_MODEL_CODE_RE.fullmatch(value.strip()):
            return bool(re.search(r"(?<![A-Za-z0-9_/-])" + re.escape(value.strip())
                                  + r"(?![A-Za-z0-9_/-])", quote))
    return re.sub(r"[\s\ufeff]+", "", value) in re.sub(r"[\s\ufeff]+", "", quote)


def parse_duration_quantity(text: str) -> int | None:
    """Normalize explicit digits or unambiguous common Chinese quantities."""
    if text.isdecimal():
        try:
            value = int(text)
            return value if value > 0 else None
        except ValueError:
            return None
    text = text.replace("两", "二")
    if not re.fullmatch(
        r"[一二三四五六七八九]|[一二三四五六七八九]?十[一二三四五六七八九]?"
        r"|[一二三四五六七八九]百(?:零[一二三四五六七八九]|[一二三四五六七八九]?十[一二三四五六七八九]?)?",
        text,
    ):
        return None
    digits = {char: index for index, char in enumerate("零一二三四五六七八九")}
    total, current = 0, 0
    for char in text:
        if char in digits:
            current = digits[char]
        else:
            total += (current or 1) * {"十": 10, "百": 100}[char]
            current = 0
    return total + current
