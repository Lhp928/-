"""PaddleOCR 适配器：import 时不加载模型，首次 recognize 才懒加载（仅 CPU）。

未安装 paddleocr 时，本模块 import 不得报错；只有真正调用 recognize 时才抛出
清晰的运行时错误。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from buycare.modules.extraction.domain import OcrResult, TextBlock

_DEFAULT_COORD_VERSION = "paddle-ppocr-v1"


class PaddleOcrProvider:
    """基于 PaddleOCR 的 OcrProvider（CPU）。"""

    def __init__(
        self,
        lang: str = "ch",
        coord_version: str = _DEFAULT_COORD_VERSION,
    ) -> None:
        self._lang = lang
        self._coord_version = coord_version
        self._engine: Any | None = None  # 懒加载，import 时绝不初始化模型

    # ------------------------------------------------------------------ public
    def recognize(self, image_path: Path, evidence_id: str) -> OcrResult:
        engine = self._ensure_engine()
        image_width, image_height = self._read_image_size(image_path)
        raw = engine.ocr(str(image_path))
        blocks = self._map_blocks(raw, evidence_id, image_width, image_height)
        return OcrResult(evidence_id=evidence_id, blocks=blocks)

    # ----------------------------------------------------------------- private
    def _ensure_engine(self) -> Any:
        if self._engine is not None:
            return self._engine

        try:
            from paddleocr import PaddleOCR  # type: ignore import-not-found
        except ImportError as exc:  # pragma: no cover - 取决于是否安装可选依赖
            raise RuntimeError(
                "未安装 paddleocr，无法使用 PaddleOcrProvider；"
                "请安装可选依赖 paddle（pip install -e .[paddle]）。"
            ) from exc

        self._engine = self._build_engine(PaddleOCR)
        return self._engine

    def _build_engine(self, paddle_ocr_cls: Any) -> Any:
        """构造仅 CPU 的 PaddleOCR 引擎，兼容不同版本的参数名。"""
        try:
            return paddle_ocr_cls(use_angle_cls=True, lang=self._lang, use_gpu=False)
        except (TypeError, ValueError):
            # 新版本使用 device 参数表达 CPU。
            return paddle_ocr_cls(use_angle_cls=True, lang=self._lang, device="cpu")

    @staticmethod
    def _read_image_size(image_path: Path) -> tuple[int, int]:
        from PIL import Image

        with Image.open(image_path) as image:
            return int(image.width), int(image.height)

    def _map_blocks(
        self,
        raw: Any,
        evidence_id: str,
        image_width: int,
        image_height: int,
    ) -> list[TextBlock]:
        """把 PaddleOCR 的多版本返回结构映射为 TextBlock 列表。"""
        blocks: list[TextBlock] = []
        for page in raw if raw is not None else []:
            for line in self._iter_lines(page):
                parsed = self._parse_line(line)
                if parsed is None:
                    continue
                text, score, box = parsed
                blocks.append(
                    TextBlock(
                        evidence_id=evidence_id,
                        text_block_id=f"{evidence_id}-b{len(blocks) + 1}",
                        text=text,
                        box=box,
                        score=float(score),
                        image_width=image_width,
                        image_height=image_height,
                        coord_version=self._coord_version,
                    )
                )
        return blocks

    @staticmethod
    def _iter_lines(page: Any) -> list[Any]:
        if page is None:
            return []
        if isinstance(page, dict):
            # rec_polys is filtered alongside rec_texts/rec_scores. dt_polys
            # includes all detected boxes and is only a legacy fallback.
            texts = page.get("rec_texts")
            scores = page.get("rec_scores")
            polys = page.get("rec_polys")
            if polys is None:
                polys = page.get("dt_polys")
            if texts is None:
                texts = []
            if scores is None:
                scores = []
            if polys is None:
                polys = []
            # NumPy arrays must not pass through boolean `or`/`if` checks.
            return list(zip(polys, zip(texts, scores)))
        if isinstance(page, (list, tuple)):
            return list(page)
        return []

    @staticmethod
    def _parse_line(line: Any) -> tuple[str, float, tuple[float, float, float, float]] | None:
        if not isinstance(line, (list, tuple)) or len(line) < 2:
            return None
        box_points, text_info = line[0], line[1]
        if not isinstance(text_info, (list, tuple)) or len(text_info) < 2:
            return None
        text, score = text_info[0], text_info[1]
        box = PaddleOcrProvider._box_to_rect(box_points)
        if box is None:
            return None
        return str(text), float(score), box

    @staticmethod
    def _box_to_rect(box_points: Any) -> tuple[float, float, float, float] | None:
        try:
            xs = [float(point[0]) for point in box_points]
            ys = [float(point[1]) for point in box_points]
        except (TypeError, ValueError, IndexError):
            return None
        if not xs or not ys:
            return None
        return min(xs), min(ys), max(xs), max(ys)
