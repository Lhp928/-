"""extraction 模块对外端口（Protocol），由 adapters 实现并在 bootstrap 注入。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .domain import ExtractionResult, OcrResult


class OcrProvider(Protocol):
    """把一张图片识别为文本块。"""

    def recognize(self, image_path: Path, evidence_id: str) -> OcrResult:
        """识别 image_path，并把结果归属到 evidence_id。"""
        ...


class ExtractionProvider(Protocol):
    """把一组 OCR 结果结构化为候选字段。"""

    def extract(self, dossier_id: str, ocr_results: list[OcrResult]) -> ExtractionResult:
        ...