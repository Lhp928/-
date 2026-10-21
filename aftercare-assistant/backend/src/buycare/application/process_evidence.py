"""用例：导入凭证 -> OCR + 提取 -> 生成待核对 JSON（契约 4.7）。

编排职责（不实现识别/计算规则、不做直接文件 IO——落盘经由注入的 ``json_store``）：
1. 取档案（不存在则 ``DossierNotFound``）；
2. 逐张 ``evidence.import_image`` 并 ``dossiers.attach_evidence`` 回挂；
3. ``extraction.run`` 对每张 (evidence_id, image_path) 做 OCR + 结构化提取 + 校验；
4. ``review.build_draft`` 生成待核对草稿；
5. 用 ``json_store`` 把 ``draft.to_primitive()`` 写入 ``review_dir/<draft_id>.json``。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..modules.dossiers.service import DossierService
from ..modules.evidence.service import EvidenceService
from ..modules.extraction.domain import CandidateField
from ..modules.extraction.service import ExtractionService
from ..modules.review.service import ReviewService
from .ports import JsonStorePort


@dataclass(frozen=True)
class ProcessEvidenceRequest:
    """处理凭证请求。"""

    dossier_id: str
    image_paths: list[Path]


@dataclass(frozen=True)
class ProcessEvidenceResult:
    """处理凭证结果：新增凭证 id、草稿定位与候选字段摘要。"""

    dossier_id: str
    evidence_ids: list[str]
    draft_id: str
    draft_path: Path
    candidates: list[CandidateField]


class ProcessEvidenceUseCase:
    """把「证据导入 + 提取 + 生成待核对草稿」编排为一个用例。"""

    def __init__(
        self,
        dossiers: DossierService,
        evidence: EvidenceService,
        extraction: ExtractionService,
        review: ReviewService,
        json_store: JsonStorePort,
        review_dir: Path,
    ) -> None:
        self._dossiers = dossiers
        self._evidence = evidence
        self._extraction = extraction
        self._review = review
        self._json_store = json_store
        self._review_dir = Path(review_dir)

    def run(self, req: ProcessEvidenceRequest) -> ProcessEvidenceResult:
        if not req.image_paths:
            raise ValueError("至少需要提供一张凭证图片")

        # 档案不存在会抛 DossierNotFound（编排层不吞异常）。
        dossier = self._dossiers.get(req.dossier_id)

        evidence_ids: list[str] = []
        items: list[tuple[str, Path]] = []
        for image_path in req.image_paths:
            source_path = Path(image_path)
            evidence = self._evidence.import_image(dossier.dossier_id, source_path)
            self._dossiers.attach_evidence(dossier.dossier_id, evidence.evidence_id)
            evidence_ids.append(evidence.evidence_id)
            items.append((evidence.evidence_id, source_path))

        extraction_result = self._extraction.run(dossier.dossier_id, items)

        # base_version 取档案当前的已确认版本；该值与 review 仓库 current_version 同源
        # （档案版本在确认时被推进为 ConfirmationRecord.new_version），从而与 submit 的
        # 版本校验口径一致。注：ReviewService 未暴露 current_version 方法。
        base_version = dossier.version.version
        draft = self._review.build_draft(dossier.dossier_id, extraction_result, base_version)

        draft_path = self._review_dir / f"{draft.draft_id}.json"
        self._json_store.write(draft_path, draft.to_primitive())

        return ProcessEvidenceResult(
            dossier_id=dossier.dossier_id,
            evidence_ids=evidence_ids,
            draft_id=draft.draft_id,
            draft_path=draft_path,
            candidates=list(extraction_result.fields),
        )