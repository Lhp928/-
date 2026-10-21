"""图片真实类型校验（JPEG / PNG / WebP）与受控文件存储。"""

from __future__ import annotations

import hashlib
import shutil
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.core.errors import file_too_large, unsupported_file_type

_ALLOWED = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
_EXTENSION = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
_MAX_BYTES = 10 * 1024 * 1024


class ImageMeta:
    __slots__ = ("mime_type", "extension", "size_bytes", "sha256", "width", "height")

    def __init__(
        self, mime_type: str, extension: str, size_bytes: int, sha256: str, width: int, height: int
    ) -> None:
        self.mime_type = mime_type
        self.extension = extension
        self.size_bytes = size_bytes
        self.sha256 = sha256
        self.width = width
        self.height = height


def inspect_image(data: bytes, max_bytes: int = _MAX_BYTES, max_pixels: int = 40_000_000) -> ImageMeta:
    """按字节内容校验真实类型（不能只看扩展名），并返回元信息与 sha256。"""
    size = len(data)
    if size == 0:
        raise unsupported_file_type("空文件不是有效图片")
    if size > max_bytes:
        raise file_too_large(f"文件超过大小限制（>{max_bytes} 字节）")
    sha256 = hashlib.sha256(data).hexdigest()

    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(BytesIO(data)) as image:
            fmt = (image.format or "").upper()
            if fmt not in _ALLOWED:
                raise unsupported_file_type(
                    f"不支持的图片格式：{fmt or '未知'}（仅允许 JPEG/PNG/WebP）"
                )
            width, height = image.size
            if width <= 0 or height <= 0:
                raise unsupported_file_type("图片尺寸非法")
            if width * height > max_pixels:
                raise unsupported_file_type("图片像素数超限")
            image.load()
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise unsupported_file_type("无法识别的图片内容") from exc
    except OSError as exc:
        raise unsupported_file_type(f"图片解码失败：{exc}") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous

    return ImageMeta(_ALLOWED[fmt], _EXTENSION[fmt], size, sha256, width, height)


class EvidenceFileStorage:
    """受控目录内的凭证原文件存储（防目录穿越）。"""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _resolve(self, storage_key: str) -> Path:
        key_path = Path(storage_key)
        if not storage_key or key_path.is_absolute() or key_path.drive:
            raise ValueError(f"storage_key 必须是非空相对路径：{storage_key!r}")
        base = self._base_dir.resolve()
        target = (base / key_path).resolve()
        if target == base or not target.is_relative_to(base):
            raise ValueError("storage_key 越界（目录穿越被拒绝）")
        return target

    def save(self, data: bytes, storage_key: str) -> None:
        target = self._resolve(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as handle:
            handle.write(data)

    def read(self, storage_key: str) -> bytes:
        target = self._resolve(storage_key)
        if not target.is_file():
            raise FileNotFoundError(storage_key)
        return target.read_bytes()

    def path(self, storage_key: str) -> Path:
        return self._resolve(storage_key)

    def delete(self, storage_key: str) -> None:
        try:
            self._resolve(storage_key).unlink(missing_ok=True)
        except ValueError:
            pass


def copy_tree(source: Path, target: Path) -> None:
    shutil.copyfile(source, target)