"""应用配置（唯一读取环境变量的地方）。

字段沿用现有 ``buycare`` 的 ``BUYCARE_`` 前缀与默认值，并补充 HTTP/SQLite
相关配置。绝不打印密钥。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

_ENV_PREFIX = "BUYCARE_"

_DEFAULT_ROOT_DIR = "./var"
_DEFAULT_OCR_PROVIDER = "deepseek_vision"
_DEFAULT_OCR_MODEL = "deepseek-flash"
_DEFAULT_OCR_TIMEOUT = 30.0
_DEFAULT_EXTRACTION_PROVIDER = "deepseek"
_DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"
_DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
_DEFAULT_DEEPSEEK_TIMEOUT = 30.0
_DEFAULT_DEEPSEEK_MAX_RETRIES = 2
_DEFAULT_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_DEFAULT_MAX_IMAGE_PIXELS = 40_000_000
_DEFAULT_MAX_ITEMS = 500
_DEFAULT_IDEMPOTENCY_TTL = 24 * 60 * 60
_DEFAULT_EXPORT_TTL = 24 * 60 * 60
_DEFAULT_DEV_USER_ID = "user_dev"
_API_PREFIX = "/api/v1"
_SESSION_COOKIE_NAME = "aftercare_session"


def _env(name: str) -> str | None:
    return os.environ.get(f"{_ENV_PREFIX}{name}")


def _get_int(name: str, default: int, read=None) -> int:
    raw = (read or _env)(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(name: str, default: float, read=None) -> float:
    raw = (read or _env)(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _get_bool(name: str, default: bool, read=None) -> bool:
    raw = (read or _env)(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """运行期不可变配置。"""

    root_dir: Path
    db_path: Path
    evidence_dir: Path
    exports_dir: Path
    ocr_provider: str = _DEFAULT_OCR_PROVIDER
    extraction_provider: str = _DEFAULT_EXTRACTION_PROVIDER
    deepseek_api_key: str | None = field(default=None, repr=False)
    deepseek_model: str = _DEFAULT_DEEPSEEK_MODEL
    deepseek_base_url: str = _DEFAULT_DEEPSEEK_BASE_URL
    deepseek_timeout: float = _DEFAULT_DEEPSEEK_TIMEOUT
    deepseek_max_retries: int = _DEFAULT_DEEPSEEK_MAX_RETRIES
    max_image_bytes: int = _DEFAULT_MAX_IMAGE_BYTES
    max_image_pixels: int = _DEFAULT_MAX_IMAGE_PIXELS
    api_prefix: str = _API_PREFIX
    session_cookie_name: str = _SESSION_COOKIE_NAME
    session_secret: str | None = field(default=None, repr=False)
    dev_user_id: str | None = None
    frontend_origin: str | None = None
    enforce_origin: bool = False
    max_items_per_user: int = _DEFAULT_MAX_ITEMS
    idempotency_ttl_seconds: int = _DEFAULT_IDEMPOTENCY_TTL
    export_ttl_seconds: int = _DEFAULT_EXPORT_TTL
    ocr_model: str = _DEFAULT_OCR_MODEL
    ocr_timeout: float = _DEFAULT_OCR_TIMEOUT
    credential_file: Path | None = field(default=None, repr=False)
    credential_managed_externally: bool = field(default=False, repr=False)

    @staticmethod
    def from_env(env_file: Path | None = None) -> "Settings":
        """从 ``.env``（若存在）与环境变量构建配置。"""
        candidate = Path(env_file if env_file is not None else ".env").resolve()
        # A local merge preserves OS precedence without leaking a file credential
        # into os.environ, where a deleted value would otherwise survive reloads.
        values = dotenv_values(candidate, encoding="utf-8-sig") if candidate.is_file() else {}
        literal_key = (dotenv_values(candidate, encoding="utf-8-sig", interpolate=False).get("BUYCARE_DEEPSEEK_API_KEY")
                       if candidate.is_file() else None)
        external_key = _env("DEEPSEEK_API_KEY") is not None

        def read(name: str) -> str | None:
            external = _env(name)
            if external is not None:
                return external
            # Credentials are opaque. Dotenv interpolation would silently alter
            # a valid visible-ASCII key containing a literal ${...} after restart.
            return literal_key if name == "DEEPSEEK_API_KEY" else values.get(f"{_ENV_PREFIX}{name}")

        root_dir = Path(read("ROOT_DIR") or _DEFAULT_ROOT_DIR)
        api_key = read("DEEPSEEK_API_KEY")
        if api_key is not None:
            api_key = api_key.strip() or None
        db_path = Path(read("DB_PATH") or (root_dir / "aftercare.sqlite3"))
        dev_user = read("DEV_USER_ID")
        if dev_user is None:
            dev_user = _DEFAULT_DEV_USER_ID
        dev_user = dev_user.strip() or None

        return Settings(
            root_dir=root_dir,
            db_path=db_path,
            evidence_dir=Path(read("EVIDENCE_DIR") or (root_dir / "evidence")),
            exports_dir=Path(read("EXPORTS_DIR") or (root_dir / "exports")),
            ocr_provider=read("OCR_PROVIDER") or _DEFAULT_OCR_PROVIDER,
            extraction_provider=read("EXTRACTION_PROVIDER") or _DEFAULT_EXTRACTION_PROVIDER,
            ocr_model=read("OCR_MODEL") or _DEFAULT_OCR_MODEL,
            ocr_timeout=_get_float("OCR_TIMEOUT", _DEFAULT_OCR_TIMEOUT, read),
            deepseek_api_key=api_key,
            deepseek_model=read("DEEPSEEK_MODEL") or _DEFAULT_DEEPSEEK_MODEL,
            deepseek_base_url=read("DEEPSEEK_BASE_URL") or _DEFAULT_DEEPSEEK_BASE_URL,
            deepseek_timeout=_get_float("DEEPSEEK_TIMEOUT", _DEFAULT_DEEPSEEK_TIMEOUT, read),
            deepseek_max_retries=_get_int("DEEPSEEK_MAX_RETRIES", _DEFAULT_DEEPSEEK_MAX_RETRIES, read),
            max_image_bytes=_get_int("MAX_IMAGE_BYTES", _DEFAULT_MAX_IMAGE_BYTES, read),
            max_image_pixels=_get_int("MAX_IMAGE_PIXELS", _DEFAULT_MAX_IMAGE_PIXELS, read),
            session_secret=(read("SESSION_SECRET") or "").strip() or None,
            dev_user_id=dev_user,
            frontend_origin=(read("FRONTEND_ORIGIN") or None),
            enforce_origin=_get_bool("ENFORCE_ORIGIN", False, read),
            max_items_per_user=_get_int("MAX_ITEMS_PER_USER", _DEFAULT_MAX_ITEMS, read),
            idempotency_ttl_seconds=_get_int("IDEMPOTENCY_TTL_SECONDS", _DEFAULT_IDEMPOTENCY_TTL, read),
            export_ttl_seconds=_get_int("EXPORT_TTL_SECONDS", _DEFAULT_EXPORT_TTL, read),
            credential_file=candidate,
            credential_managed_externally=external_key,
        )
