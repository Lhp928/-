"""OCR / 结构化提取提供方：复用 buycare 的适配器与 provider 选择规则。

real 模式缺依赖或密钥时明确失败，绝不静默回退 fake。
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings


def build_ocr_provider(settings: Settings):
    from buycare.adapters.ocr.fake import FakeOcrProvider
    from buycare.adapters.ocr.paddle import PaddleOcrProvider

    provider = (settings.ocr_provider or "").strip().lower()
    if provider == "fake":
        return FakeOcrProvider()
    if provider == "deepseek_vision":
        if not _has_deepseek_key(settings):
            raise RuntimeError("ocr_provider=deepseek_vision 需要配置 BUYCARE_DEEPSEEK_API_KEY")
        from buycare.adapters.ocr.deepseek_vision import DeepSeekVisionOcrProvider

        return DeepSeekVisionOcrProvider(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            model=settings.ocr_model,
            timeout=settings.ocr_timeout,
            max_image_bytes=settings.max_image_bytes,
            max_image_pixels=settings.max_image_pixels,
        )
    if provider == "paddle":
        try:
            import paddleocr  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "ocr_provider=paddle 需要安装 paddleocr（pip install -e .[paddle]）"
            ) from exc
        return PaddleOcrProvider()
    raise ValueError(f"未知的 ocr_provider：{settings.ocr_provider!r}")


def build_extraction_provider(settings: Settings):
    from buycare.adapters.llm.fake import FakeExtractionProvider

    provider = (settings.extraction_provider or "").strip().lower()
    if provider == "fake":
        return FakeExtractionProvider()
    if provider == "deepseek":
        if not _has_deepseek_key(settings):
            raise RuntimeError(
                "extraction_provider=deepseek 需要配置 BUYCARE_DEEPSEEK_API_KEY"
            )
        from buycare.adapters.llm.deepseek import DeepSeekExtractionProvider

        return DeepSeekExtractionProvider(_DeepSeekConfig(settings))
    raise ValueError(f"未知的 extraction_provider：{settings.extraction_provider!r}")


class _DeepSeekConfig:
    """把 Settings 适配为 DeepSeekExtractionProvider 需要的配置字段。"""

    def __init__(self, settings: Settings) -> None:
        self.deepseek_api_key = settings.deepseek_api_key
        self.deepseek_model = settings.deepseek_model
        self.deepseek_base_url = settings.deepseek_base_url
        self.deepseek_timeout = settings.deepseek_timeout
        self.deepseek_max_retries = settings.deepseek_max_retries


def providers_configured(settings: Settings) -> bool:
    """启动前判断 AI 提供方是否可用（未配置时提取接口返回 503）。"""
    ocr = (settings.ocr_provider or "").strip().lower()
    if ocr not in {"fake", "paddle", "deepseek_vision"}:
        return False
    if ocr == "deepseek_vision" and not _has_deepseek_key(settings):
        return False
    provider = (settings.extraction_provider or "").strip().lower()
    if provider == "fake":
        return True
    if provider == "deepseek":
        return _has_deepseek_key(settings)
    return False


def _unused(_: Any) -> None:  # pragma: no cover
    return None


def _has_deepseek_key(settings: Settings) -> bool:
    return isinstance(settings.deepseek_api_key, str) and bool(settings.deepseek_api_key.strip())
