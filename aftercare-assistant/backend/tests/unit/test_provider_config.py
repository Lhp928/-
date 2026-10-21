"""Cloud OCR defaults and explicit fake/local compatibility, without remote calls."""

from __future__ import annotations

import os
from pathlib import Path
import tomllib

import pytest

from buycare.bootstrap import _build_ocr_provider
from buycare.config import AppConfig
from buycare.demo import _resolve_config


def _clean_env(monkeypatch):
    for key in tuple(os.environ):
        if key.startswith("BUYCARE_"):
            monkeypatch.delenv(key)


def test_unconfigured_defaults_are_cloud_and_refuse_fake_fallback(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    config = AppConfig.from_env(tmp_path / "absent.env")
    assert config.ocr_provider == "deepseek_vision"
    assert config.extraction_provider == "deepseek"
    assert config.ocr_model == "deepseek-flash"
    assert config.deepseek_model == "deepseek-flash"
    with pytest.raises(RuntimeError, match="BUYCARE_DEEPSEEK_API_KEY"):
        _build_ocr_provider(config)


def test_env_ocr_configuration_and_key_are_forwarded_without_network(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("BUYCARE_DEEPSEEK_API_KEY", " synthetic-secret ")
    monkeypatch.setenv("BUYCARE_OCR_MODEL", "deepseek-flash")
    monkeypatch.setenv("BUYCARE_OCR_TIMEOUT", "12.5")
    monkeypatch.setenv("BUYCARE_MAX_IMAGE_BYTES", "1024")
    monkeypatch.setenv("BUYCARE_MAX_IMAGE_PIXELS", "100000")
    config = AppConfig.from_env(tmp_path / "absent.env")
    captured = {}

    def constructor(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("buycare.bootstrap.DeepSeekVisionOcrProvider", constructor)
    _build_ocr_provider(config)
    assert captured == {
        "api_key": "synthetic-secret", "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash", "timeout": 12.5,
        "max_image_bytes": 1024, "max_image_pixels": 100000,
    }
    assert "synthetic-secret" not in repr(config)


def test_explicit_fake_mode_still_works_without_credentials(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("BUYCARE_OCR_PROVIDER", "fake")
    monkeypatch.setenv("BUYCARE_EXTRACTION_PROVIDER", "fake")
    config = AppConfig.from_env(tmp_path / "absent.env")
    assert type(_build_ocr_provider(config)).__name__ == "FakeOcrProvider"


def test_cli_real_mode_selects_cloud_instead_of_local_models(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    # The standalone backend directory may contain the user's real API key.
    # This CLI configuration test only reads its isolated working directory.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BUYCARE_OCR_PROVIDER", "paddle")
    monkeypatch.setenv("BUYCARE_EXTRACTION_PROVIDER", "fake")
    config = _resolve_config("real")
    assert config.ocr_provider == "deepseek_vision"
    assert config.extraction_provider == "deepseek"
    assert _resolve_config("fake").ocr_provider == "fake"


def test_recommended_ocr_extra_does_not_pull_local_models():
    project = Path(__file__).resolve().parents[2]
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    extras = settings["project"]["optional-dependencies"]
    assert not any("paddle" in dependency for dependency in extras["ocr"])
    assert set(extras["paddle"]) == {"paddleocr", "paddlepaddle"}
