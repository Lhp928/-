"""上传响应信封（file + item）。"""

from __future__ import annotations

from .base import RequestModel, ResponseModel
from .item import EvidenceFileOut, ItemOut
from .validators import RevisionField


class UploadData(ResponseModel):
    file: EvidenceFileOut
    item: ItemOut


class DeleteEvidenceRequest(RequestModel):
    expected_revision: RevisionField


class DeleteEvidenceData(ResponseModel):
    deleted_file_id: str
    item: ItemOut
