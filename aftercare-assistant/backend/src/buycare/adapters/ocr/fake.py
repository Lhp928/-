"""确定性假 OCR 适配器：不访问外部服务，用于测试与端到端演示。

默认返回一组对应“一张合成购物凭证”的文本块（商品名、商家、金额、下单日期、
支付日期、保修期限等整行），使 OCR -> 提取 -> 核对链路可完整跑通。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from buycare.modules.extraction.domain import OcrResult, TextBlock

#: 默认合成凭证的文本行（标签与 llm/fake 的抽取规则保持一致）。
_DEFAULT_LINES: tuple[str, ...] = (
    "商品名称：智能手表X1运动版",
    "商家：星辰数码旗舰店",
    "实付金额：￥1299.00",
    "下单日期：2026-10-01",
    "支付日期：2026-10-01",
    "整机保修期：12个月",
)

_DEFAULT_IMAGE_WIDTH = 800
_DEFAULT_IMAGE_HEIGHT = 1200
_DEFAULT_COORD_VERSION = "ocr-fake-1"


class FakeOcrProvider:
    """确定性的 OcrProvider 实现。"""

    def __init__(
        self,
        blocks: list[TextBlock] | None = None,
        image_width: int = _DEFAULT_IMAGE_WIDTH,
        image_height: int = _DEFAULT_IMAGE_HEIGHT,
        coord_version: str = _DEFAULT_COORD_VERSION,
    ) -> None:
        self._image_width = image_width
        self._image_height = image_height
        self._coord_version = coord_version
        self._blocks: list[TextBlock] = (
            blocks if blocks is not None else self._default_blocks()
        )

    def _default_blocks(self) -> list[TextBlock]:
        blocks: list[TextBlock] = []
        for index, text in enumerate(_DEFAULT_LINES):
            top = 60.0 * (index + 1)
            blocks.append(
                TextBlock(
                    evidence_id="",  # 占位，recognize 时按入参回填
                    text_block_id=f"b{index + 1}",
                    text=text,
                    box=(40.0, top, 600.0, top + 40.0),
                    score=0.99,  # 固定定位分数，不代表真实性
                    image_width=self._image_width,
                    image_height=self._image_height,
                    coord_version=self._coord_version,
                )
            )
        return blocks

    def recognize(self, image_path: Path, evidence_id: str) -> OcrResult:
        """返回注入/默认文本块，并把 evidence_id 回填为本次入参。"""
        _ = image_path  # 确定性实现忽略图片内容
        blocks = [replace(block, evidence_id=evidence_id) for block in self._blocks]
        return OcrResult(evidence_id=evidence_id, blocks=blocks)