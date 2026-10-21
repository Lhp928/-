"""evidence 域模型（契约 4.3）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ImageInfo:
    """图片解码后的真实元信息。"""

    width: int
    height: int
    format: str
    mode: str
    byte_size: int

    def to_primitive(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "format": self.format,
            "mode": self.mode,
            "byte_size": self.byte_size,
        }

    @classmethod
    def from_primitive(cls, data: dict) -> "ImageInfo":
        return cls(
            width=int(data["width"]),
            height=int(data["height"]),
            format=data["format"],
            mode=data["mode"],
            byte_size=int(data["byte_size"]),
        )


@dataclass
class Evidence:
    """图片凭证元数据（原件由受控文件存储保存）。"""

    evidence_id: str
    dossier_id: str
    original_name: str
    storage_key: str  # 系统生成的相对键，如 "2026/10/<uuid>.png"
    sha256: str
    image_info: ImageInfo
    imported_at: datetime

    def to_primitive(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "dossier_id": self.dossier_id,
            "original_name": self.original_name,
            "storage_key": self.storage_key,
            "sha256": self.sha256,
            "image_info": self.image_info.to_primitive(),
            "imported_at": self.imported_at.isoformat(),
        }

    @classmethod
    def from_primitive(cls, data: dict) -> "Evidence":
        return cls(
            evidence_id=data["evidence_id"],
            dossier_id=data["dossier_id"],
            original_name=data["original_name"],
            storage_key=data["storage_key"],
            sha256=data["sha256"],
            image_info=ImageInfo.from_primitive(data["image_info"]),
            imported_at=datetime.fromisoformat(data["imported_at"]),
        )