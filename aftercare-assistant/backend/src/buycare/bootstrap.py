"""唯一组装点（契约 4.9）：把 adapters 注入 modules / application。

职责边界：
- 本模块是**唯一**创建具体适配器（存储 / OCR / LLM）的地方；
- 按 ``AppConfig.ocr_provider`` / ``extraction_provider`` 选择 fake / real；
- real 模式缺依赖或缺 Key **必须明确失败**，绝不静默回退 fake。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .adapters.llm.deepseek import DeepSeekExtractionProvider
from .adapters.llm.fake import FakeExtractionProvider
from .adapters.ocr.fake import FakeOcrProvider
from .adapters.ocr.deepseek_vision import DeepSeekVisionOcrProvider
from .adapters.ocr.paddle import PaddleOcrProvider
from .adapters.storage import (
    AtomicJsonStore,
    LocalDeadlineResultStore,
    LocalDossierRepository,
    LocalEvidenceFileStore,
    LocalEvidenceRepository,
    LocalReviewRepository,
)
from .application.confirm_and_calculate import ConfirmAndCalculateUseCase
from .application.process_evidence import ProcessEvidenceUseCase
from .config import AppConfig
from .modules.deadlines.service import DeadlineService
from .modules.dossiers.service import DossierService
from .modules.evidence.service import EvidenceService
from .modules.extraction.service import ExtractionService
from .modules.review.service import ReviewService

#: 凭证元数据文件名（契约未单列配置字段，固定落在受控目录内）。
_EVIDENCE_METADATA_NAME = "evidence.json"


@dataclass
class AppContainer:
    """已完成组装的运行期容器。"""

    config: AppConfig
    dossiers: DossierService
    evidence: EvidenceService
    extraction: ExtractionService
    review: ReviewService
    deadlines: DeadlineService
    process_evidence: ProcessEvidenceUseCase
    confirm_and_calculate: ConfirmAndCalculateUseCase


def build_app(config: AppConfig) -> AppContainer:
    """按配置构建完整应用（唯一组装点）。"""
    store = AtomicJsonStore()
    id_factory = lambda: uuid.uuid4().hex  # noqa: E731 - 简单注入用工厂
    clock = datetime.now

    # --- 存储适配器 ---
    dossier_repo = LocalDossierRepository(store, Path(config.dossiers_file))
    evidence_repo = LocalEvidenceRepository(
        store, Path(config.evidence_dir) / _EVIDENCE_METADATA_NAME
    )
    evidence_files = LocalEvidenceFileStore(Path(config.evidence_dir))
    review_repo = LocalReviewRepository(store, Path(config.review_dir))
    deadline_store = LocalDeadlineResultStore(store, Path(config.deadline_results_file))

    # --- OCR / 提取适配器（real 缺依赖/Key 明确失败）---
    ocr = _build_ocr_provider(config)
    extractor = _build_extraction_provider(config)

    # --- 五个业务服务 ---
    dossiers = DossierService(dossier_repo, id_factory, clock)
    evidence = EvidenceService(evidence_repo, evidence_files, config, id_factory, clock)
    extraction = ExtractionService(ocr, extractor)
    review = ReviewService(review_repo, id_factory, clock)
    deadlines = DeadlineService()

    # --- 两个用例 ---
    process_evidence = ProcessEvidenceUseCase(
        dossiers=dossiers,
        evidence=evidence,
        extraction=extraction,
        review=review,
        json_store=store,
        review_dir=Path(config.review_dir),
    )
    confirm_and_calculate = ConfirmAndCalculateUseCase(
        dossiers=dossiers,
        review=review,
        deadlines=deadlines,
        json_store=store,
        deadline_results_file=Path(config.deadline_results_file),
        deadline_store=deadline_store,
    )

    return AppContainer(
        config=config,
        dossiers=dossiers,
        evidence=evidence,
        extraction=extraction,
        review=review,
        deadlines=deadlines,
        process_evidence=process_evidence,
        confirm_and_calculate=confirm_and_calculate,
    )


# --------------------------------------------------------------------------- providers
def _build_ocr_provider(config: AppConfig):
    """按 ``ocr_provider`` 选择 OCR 适配器；real 缺依赖明确失败。"""
    provider = (config.ocr_provider or "").strip().lower()
    if provider == "fake":
        return FakeOcrProvider()
    if provider == "deepseek_vision":
        if not config.deepseek_api_key:
            raise RuntimeError("云端 OCR 未配置，请在服务端设置 BUYCARE_DEEPSEEK_API_KEY")
        return DeepSeekVisionOcrProvider(
            api_key=config.deepseek_api_key,
            base_url=config.deepseek_base_url,
            model=config.ocr_model,
            timeout=config.ocr_timeout,
            max_image_bytes=config.max_image_bytes,
            max_image_pixels=config.max_image_pixels,
        )
    if provider == "paddle":
        _ensure_paddleocr_installed()
        return PaddleOcrProvider()
    raise ValueError(f"未知的 ocr_provider：{config.ocr_provider!r}（可选：deepseek_vision、fake、paddle）")


def _build_extraction_provider(config: AppConfig):
    """按 ``extraction_provider`` 选择提取适配器；real 缺 Key 明确失败。"""
    provider = (config.extraction_provider or "").strip().lower()
    if provider == "fake":
        return FakeExtractionProvider()
    if provider == "deepseek":
        if not config.deepseek_api_key:
            raise RuntimeError(
                "extraction_provider=deepseek 需要配置 BUYCARE_DEEPSEEK_API_KEY；"
                "当前为空，已明确失败（禁止静默回退 fake）。"
            )
        return DeepSeekExtractionProvider(config)
    raise ValueError(
        f"未知的 extraction_provider：{config.extraction_provider!r}（可选：fake、deepseek）"
    )


def _ensure_paddleocr_installed() -> None:
    """确认 paddleocr 可用；未安装则抛出清晰异常（禁止静默回退 fake）。"""
    try:
        import paddleocr  # noqa: F401  # type: ignore import-not-found
    except ImportError as exc:
        raise RuntimeError(
            "ocr_provider=paddle 需要安装 paddleocr；当前未安装，已明确失败"
            "（禁止静默回退 fake）。请执行：pip install -e .[paddle]"
        ) from exc
