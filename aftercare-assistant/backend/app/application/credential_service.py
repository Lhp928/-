"""Instance-local credential lifecycle for the single-user loopback UI."""

from __future__ import annotations

from dataclasses import replace
import threading

from app.core import errors
from app.core.config import Settings
from app.integrations.credential_store import CredentialStore
from app.integrations.providers import build_extraction_provider, build_ocr_provider


class CredentialService:
    def __init__(self, settings: Settings, extraction_service):
        self._settings = replace(settings, deepseek_api_key=None)
        self._extraction = extraction_service
        self._lock = threading.RLock()

    def configured(self) -> bool:
        with self._lock:
            return self._extraction.credential_configured()

    def set(self, key: str | None) -> bool:
        with self._lock:
            if self._settings.credential_managed_externally:
                raise errors.ApiError(code="KEY_MANAGED_EXTERNALLY", http_status=409,
                                      message="密钥由系统环境变量管理，请先移除该环境变量并重启，再通过此处设置或删除。")
            if self._settings.credential_file is None:
                raise errors.ApiError(code="KEY_STORAGE_UNAVAILABLE", http_status=409,
                                      message="当前启动方式没有可管理的本地配置文件。")
            current = replace(self._settings, deepseek_api_key=key)
            if key is None:
                ocr, extractor = None, None
            else:
                ocr = _try_provider(lambda: build_ocr_provider(current))
                extractor = _try_provider(lambda: build_extraction_provider(current))
            try:
                CredentialStore(self._settings.credential_file).write(key)
            except Exception:
                raise errors.internal_error("密钥配置未能保存，请检查本地配置文件权限后重试。") from None
            self._extraction.update_credentials(current, ocr, extractor)
            return key is not None


def _try_provider(factory):
    try:
        return factory()
    except Exception:
        # Presence is distinct from provider/network availability. Saving does
        # not make a paid request and never silently substitutes fake providers.
        return None
