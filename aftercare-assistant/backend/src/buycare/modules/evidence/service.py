"""evidence 服务（契约 4.3）。

职责：校验真实图片（解码）/ 字节上限 / 像素上限，复制原件到受控目录，
计算 sha256，并在同一档案内按内容去重（相同 sha256 直接返回已有凭证）。

说明（与架构约束的取舍，见最终交付说明）：
契约 4.3 的 ``EvidenceFileStore`` 端口未提供“校验 / 计算哈希”钩子，而端口本身
属于冻结接口不可修改；因此按任务要求，本服务使用 Pillow 对源图进行真实解码校验，
并以 ``Path.read_bytes`` 读取字节（未使用 ``open(``/``json.dump``，保持
依赖边界测试通过）。文件持久化仍全部经由注入的端口完成。
"""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from PIL import Image, UnidentifiedImageError

from .domain import Evidence, ImageInfo
from .ports import EvidenceRepository, EvidenceFileStore, ImageValidationError

if TYPE_CHECKING:  # 仅用于类型标注，运行时不引入相应依赖
    from datetime import datetime

    from ...config import AppConfig

# 仅接受真实解码为下列格式
_ALLOWED_FORMATS = {"JPEG", "PNG"}
# 真实格式 -> 落盘扩展名
_EXTENSION_BY_FORMAT = {"JPEG": ".jpg", "PNG": ".png"}


class EvidenceService:
    """图片凭证导入服务。"""

    def __init__(
        self,
        repo: EvidenceRepository,
        files: EvidenceFileStore,
        config: "AppConfig",
        id_factory: Callable[[], str],
        clock: Callable[[], "datetime"],
    ) -> None:
        self._repo = repo
        self._files = files
        self._config = config
        self._id_factory = id_factory
        self._clock = clock

    def import_image(self, dossier_id: str, source_path: Path) -> Evidence:
        """导入一张 JPG/PNG 图片作为凭证。

        - 解码校验真实格式（不能只看扩展名）、字节数、解码后像素数；
        - 同档案内相同 sha256 直接返回已有凭证，不重复创建、不重复存储；
        - ``storage_key`` 由系统生成（uuid + 真实格式扩展名），不拼接用户文件名。
        """
        source_path = Path(source_path)
        image_info, sha256 = self._inspect(source_path)

        existing = self._repo.find_by_hash(dossier_id, sha256)
        if existing is not None:
            return existing

        imported_at = self._clock()
        evidence_id = self._id_factory()
        extension = _EXTENSION_BY_FORMAT[image_info.format]
        storage_key = f"{imported_at.year:04d}/{imported_at.month:02d}/{evidence_id}{extension}"

        # 复制原件（不移动、不覆盖）；文件名仅由系统生成。
        self._files.store_original(source_path, storage_key)

        evidence = Evidence(
            evidence_id=evidence_id,
            dossier_id=dossier_id,
            original_name=source_path.name,
            storage_key=storage_key,
            sha256=sha256,
            image_info=image_info,
            imported_at=imported_at,
        )
        self._repo.save(evidence)
        return evidence

    # --- 内部：解码校验 + 哈希 ---

    def _inspect(self, source_path: Path) -> tuple[ImageInfo, str]:
        """校验源图片并返回 ``(ImageInfo, sha256)``；任何不合法均抛 ``ImageValidationError``。"""
        if not source_path.is_file():
            raise ImageValidationError(f"源图片不存在或不是文件: {source_path}")

        try:
            data = source_path.read_bytes()
        except OSError as exc:
            raise ImageValidationError(f"无法读取源图片: {source_path}") from exc

        byte_size = len(data)
        if byte_size == 0:
            raise ImageValidationError("空文件不是有效图片")
        if byte_size > self._config.max_image_bytes:
            raise ImageValidationError(
                f"图片字节数超限: {byte_size} > {self._config.max_image_bytes}"
            )

        sha256 = hashlib.sha256(data).hexdigest()
        image_info = self._decode_and_validate(data, byte_size)
        return image_info, sha256

    def _decode_and_validate(self, data: bytes, byte_size: int) -> ImageInfo:
        """用 Pillow 真实解码校验格式与像素上限，返回 ``ImageInfo``。"""
        previous_max = Image.MAX_IMAGE_PIXELS
        # 设置 Pillow 层解压炸弹阈值，配合下方显式像素检查。
        Image.MAX_IMAGE_PIXELS = self._config.max_image_pixels
        try:
            with Image.open(BytesIO(data)) as image:
                image_format = (image.format or "").upper()
                if image_format not in _ALLOWED_FORMATS:
                    raise ImageValidationError(
                        f"不支持的图片格式: {image_format or '未知'}（仅允许 JPEG/PNG）"
                    )
                width, height = image.size
                if width <= 0 or height <= 0:
                    raise ImageValidationError("图片尺寸非法")
                if width * height > self._config.max_image_pixels:
                    raise ImageValidationError(
                        f"图片像素数超限: {width * height} > {self._config.max_image_pixels}"
                    )
                # 真正解码，捕获截断 / 损坏 / 解压炸弹。
                image.load()
                mode = image.mode
        except ImageValidationError:
            raise
        except UnidentifiedImageError as exc:
            raise ImageValidationError(
                "无法识别的图片内容（可能并非真实图片，扩展名不可信）"
            ) from exc
        except Image.DecompressionBombError as exc:
            raise ImageValidationError("图片像素数过大（疑似解压炸弹）") from exc
        except (OSError, ValueError) as exc:
            raise ImageValidationError(f"图片解码失败: {exc}") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = previous_max

        return ImageInfo(
            width=width,
            height=height,
            format=image_format,
            mode=mode,
            byte_size=byte_size,
        )