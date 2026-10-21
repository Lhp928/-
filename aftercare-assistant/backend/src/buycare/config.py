"""应用配置（对应契约 4.1）。

职责边界：
- 本模块是唯一读取 ``.env`` / 环境变量的地方；
- 业务模块与 adapters 的业务逻辑不直接读 ``.env``；
- 绝不打印 / 记录密钥（``deepseek_api_key`` 的 ``repr`` 已被屏蔽）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# 环境变量统一前缀
_ENV_PREFIX = "BUYCARE_"

# 默认值（可通过环境变量覆盖）
_DEFAULT_ROOT_DIR = "./var"
_DEFAULT_OCR_PROVIDER = "deepseek_vision"
_DEFAULT_EXTRACTION_PROVIDER = "deepseek"
_DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"
_DEFAULT_OCR_MODEL = "deepseek-flash"
_DEFAULT_OCR_TIMEOUT = 30.0
_DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
_DEFAULT_DEEPSEEK_TIMEOUT = 30.0
_DEFAULT_DEEPSEEK_MAX_RETRIES = 2
_DEFAULT_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MiB
_DEFAULT_MAX_IMAGE_PIXELS = 40_000_000


def _env_name(name: str) -> str:
    return f"{_ENV_PREFIX}{name}"


def _get_raw(name: str) -> str | None:
    """读取带前缀的环境变量原始字符串。"""
    return os.environ.get(_env_name(name))


def _get_int(name: str, default: int) -> int:
    raw = _get_raw(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(name: str, default: float) -> float:
    raw = _get_raw(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _load_env_file(env_file: Path | None) -> None:
    """仅当 ``.env`` 文件存在时加载；已存在的环境变量优先（不覆盖）。"""
    if env_file is None:
        candidate = Path(".env")
        if candidate.is_file():
            load_dotenv(candidate, override=False)
        return
    if env_file.is_file():
        load_dotenv(env_file, override=False)


@dataclass(frozen=True)
class AppConfig:
    """应用级不可变配置，保留核心协议并补充云端 OCR 设置。"""

    root_dir: Path  # 默认 ./var
    evidence_dir: Path  # 受控图片目录（所有图片路径必须在其内）
    dossiers_file: Path  # 档案 JSON
    review_dir: Path  # 待核对 / 确认 JSON 目录
    deadline_results_file: Path  # 期限结果 JSON
    ocr_provider: str  # "deepseek_vision" | "fake" | "paddle"
    extraction_provider: str  # "fake" | "deepseek"
    deepseek_api_key: str | None = field(default=None, repr=False)  # 永远不出现在 repr 中
    deepseek_model: str = _DEFAULT_DEEPSEEK_MODEL
    deepseek_base_url: str = _DEFAULT_DEEPSEEK_BASE_URL
    deepseek_timeout: float = _DEFAULT_DEEPSEEK_TIMEOUT
    deepseek_max_retries: int = _DEFAULT_DEEPSEEK_MAX_RETRIES
    ocr_model: str = _DEFAULT_OCR_MODEL
    ocr_timeout: float = _DEFAULT_OCR_TIMEOUT
    max_image_bytes: int = _DEFAULT_MAX_IMAGE_BYTES
    max_image_pixels: int = _DEFAULT_MAX_IMAGE_PIXELS

    @staticmethod
    def from_env(env_file: Path | None = None) -> "AppConfig":
        """从 ``.env``（若存在）与环境变量构建配置。

        :param env_file: 显式指定的 ``.env`` 路径；``None`` 时使用当前目录下的 ``.env``。
        """
        _load_env_file(env_file)

        root_dir = Path(_get_raw("ROOT_DIR") or _DEFAULT_ROOT_DIR)
        api_key = _get_raw("DEEPSEEK_API_KEY")
        if api_key is not None:
            api_key = api_key.strip() or None

        return AppConfig(
            root_dir=root_dir,
            evidence_dir=root_dir / "evidence",
            dossiers_file=root_dir / "dossiers.json",
            review_dir=root_dir / "review",
            deadline_results_file=root_dir / "deadline_results.json",
            ocr_provider=_get_raw("OCR_PROVIDER") or _DEFAULT_OCR_PROVIDER,
            extraction_provider=_get_raw("EXTRACTION_PROVIDER") or _DEFAULT_EXTRACTION_PROVIDER,
            deepseek_api_key=api_key,
            deepseek_model=_get_raw("DEEPSEEK_MODEL") or _DEFAULT_DEEPSEEK_MODEL,
            deepseek_base_url=_get_raw("DEEPSEEK_BASE_URL") or _DEFAULT_DEEPSEEK_BASE_URL,
            deepseek_timeout=_get_float("DEEPSEEK_TIMEOUT", _DEFAULT_DEEPSEEK_TIMEOUT),
            deepseek_max_retries=_get_int("DEEPSEEK_MAX_RETRIES", _DEFAULT_DEEPSEEK_MAX_RETRIES),
            ocr_model=(_get_raw("OCR_MODEL") or _DEFAULT_OCR_MODEL).strip(),
            ocr_timeout=_get_float("OCR_TIMEOUT", _DEFAULT_OCR_TIMEOUT),
            max_image_bytes=_get_int("MAX_IMAGE_BYTES", _DEFAULT_MAX_IMAGE_BYTES),
            max_image_pixels=_get_int("MAX_IMAGE_PIXELS", _DEFAULT_MAX_IMAGE_PIXELS),
        )
