"""evidence 模块单元测试：真实格式校验、大小/像素上限、内容去重、原件不被覆盖、越界路径拒绝。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from buycare.adapters.storage.evidence_files import LocalEvidenceFileStore
from buycare.adapters.storage.evidence_repo import LocalEvidenceRepository
from buycare.adapters.storage.json_store import AtomicJsonStore
from buycare.config import AppConfig
from buycare.modules.evidence import EvidenceService, ImageValidationError

_NOW = datetime(2026, 10, 9, 12, 0, 0)


def _make_config(tmp_path, **overrides) -> AppConfig:
    values = dict(
        root_dir=tmp_path,
        evidence_dir=tmp_path / "evidence",
        dossiers_file=tmp_path / "dossiers.json",
        review_dir=tmp_path / "review",
        deadline_results_file=tmp_path / "deadline_results.json",
        ocr_provider="fake",
        extraction_provider="fake",
        deepseek_api_key=None,
        deepseek_model="deepseek-chat",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_timeout=30.0,
        deepseek_max_retries=2,
        max_image_bytes=10_000_000,
        max_image_pixels=40_000_000,
    )
    values.update(overrides)
    return AppConfig(**values)


def _make_service(tmp_path, **overrides):
    config = _make_config(tmp_path, **overrides)
    store = AtomicJsonStore()
    repo = LocalEvidenceRepository(store, config.evidence_dir / "evidence.json")
    files = LocalEvidenceFileStore(config.evidence_dir)

    counter = {"n": 0}

    def id_factory() -> str:
        counter["n"] += 1
        return f"ev{counter['n']}"

    def clock() -> datetime:
        return _NOW

    service = EvidenceService(repo, files, config, id_factory, clock)
    return service, repo, files, config


def _write_png(path: Path, size=(30, 30), color=(255, 0, 0)) -> Path:
    Image.new("RGB", size, color).save(path, format="PNG")
    return path


def _write_jpg(path: Path, size=(30, 30), color=(0, 128, 255)) -> Path:
    Image.new("RGB", size, color).save(path, format="JPEG")
    return path


def test_rejects_non_image_file(tmp_path):
    service, repo, _files, _cfg = _make_service(tmp_path)
    note = tmp_path / "note.txt"
    note.write_text("这只是一段文本", encoding="utf-8")

    with pytest.raises(ImageValidationError):
        service.import_image("d1", note)

    assert repo.list_by_dossier("d1") == []


def test_rejects_spoofed_extension(tmp_path):
    service, repo, _files, _cfg = _make_service(tmp_path)
    fake = tmp_path / "totally_a_photo.png"
    fake.write_text("这不是 PNG，只是改了扩展名", encoding="utf-8")

    with pytest.raises(ImageValidationError):
        service.import_image("d1", fake)

    assert repo.list_by_dossier("d1") == []


def test_rejects_oversize_bytes(tmp_path):
    service, _repo, _files, _cfg = _make_service(tmp_path, max_image_bytes=16)
    img = _write_png(tmp_path / "big.png", size=(60, 60))

    with pytest.raises(ImageValidationError):
        service.import_image("d1", img)


def test_rejects_too_many_pixels(tmp_path):
    service, _repo, _files, _cfg = _make_service(tmp_path, max_image_pixels=100)
    img = _write_png(tmp_path / "wide.png", size=(50, 50))  # 2500 px > 100

    with pytest.raises(ImageValidationError):
        service.import_image("d1", img)


def test_duplicate_content_returns_same_evidence_and_adds_no_file(tmp_path):
    service, repo, _files, cfg = _make_service(tmp_path)
    img = _write_png(tmp_path / "a.png")

    first = service.import_image("d1", img)
    second = service.import_image("d1", img)

    assert first.evidence_id == second.evidence_id
    assert first.sha256 == second.sha256
    assert len(repo.list_by_dossier("d1")) == 1
    # 受控目录内只落一份原件
    assert len(list(cfg.evidence_dir.rglob("*.png"))) == 1

    # 不同路径、相同内容 -> 仍然去重
    copy = tmp_path / "b_copy.png"
    copy.write_bytes(img.read_bytes())
    third = service.import_image("d1", copy)
    assert third.evidence_id == first.evidence_id
    assert len(list(cfg.evidence_dir.rglob("*.png"))) == 1


def test_different_content_creates_distinct_evidence(tmp_path):
    service, repo, _files, _cfg = _make_service(tmp_path)
    a = _write_png(tmp_path / "a.png", color=(255, 0, 0))
    b = _write_png(tmp_path / "b.png", color=(0, 255, 0))

    e1 = service.import_image("d1", a)
    e2 = service.import_image("d1", b)

    assert e1.evidence_id != e2.evidence_id
    assert e1.sha256 != e2.sha256
    assert len(repo.list_by_dossier("d1")) == 2


def test_storage_key_is_system_generated_relative(tmp_path):
    service, _repo, _files, _cfg = _make_service(tmp_path)
    img = _write_png(tmp_path / "用户原名.png")

    evidence = service.import_image("d1", img)

    assert not Path(evidence.storage_key).is_absolute()
    assert evidence.storage_key.startswith("2026/10/")
    assert evidence.storage_key.endswith(".png")
    # 不拼接用户文件名
    assert "用户原名" not in evidence.storage_key
    assert evidence.original_name == "用户原名.png"
    assert evidence.image_info.format == "PNG"


def test_jpeg_is_supported_with_real_format(tmp_path):
    service, _repo, _files, _cfg = _make_service(tmp_path)
    img = _write_jpg(tmp_path / "photo.jpg")

    evidence = service.import_image("d1", img)

    assert evidence.image_info.format == "JPEG"
    assert evidence.storage_key.endswith(".jpg")


def test_store_original_never_overwrites_existing(tmp_path):
    files = LocalEvidenceFileStore(tmp_path / "evidence")
    src = _write_png(tmp_path / "a.png")
    files.store_original(src, "2026/10/fixed.png")

    target = files.resolve_read("2026/10/fixed.png")
    original_bytes = target.read_bytes()

    other = _write_png(tmp_path / "b.png", color=(0, 0, 255))
    with pytest.raises(FileExistsError):
        files.store_original(other, "2026/10/fixed.png")

    # 已存在原件未被覆盖、内容不变
    assert target.read_bytes() == original_bytes


def test_processing_copy_does_not_change_original(tmp_path):
    files = LocalEvidenceFileStore(tmp_path / "evidence")
    src = _write_png(tmp_path / "a.png")
    files.store_original(src, "2026/10/pic.png")

    original = files.resolve_read("2026/10/pic.png")
    before = original.read_bytes()

    processing = files.make_processing_copy("2026/10/pic.png")

    assert processing.is_file()
    assert processing != original
    assert original.read_bytes() == before


@pytest.mark.parametrize(
    "bad_key",
    [
        "../escape.png",
        "2026/10/../../../escape.png",
        "..",
        "C:/Windows/System32/evil.png",
        "",
    ],
)
def test_out_of_bounds_storage_key_rejected(tmp_path, bad_key):
    files = LocalEvidenceFileStore(tmp_path / "evidence")
    src = _write_png(tmp_path / "a.png")

    with pytest.raises(ValueError):
        files.resolve_read(bad_key)
    with pytest.raises(ValueError):
        files.exists(bad_key)
    with pytest.raises(ValueError):
        files.store_original(src, bad_key)