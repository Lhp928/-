"""Actual JSON adapters recover a frozen confirmation after each write boundary."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import timedelta
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from buycare.adapters.storage.json_store import AtomicJsonStore
from buycare.adapters.storage.deadline_store import LocalDeadlineResultStore
from buycare.application.process_evidence import ProcessEvidenceRequest
from buycare.bootstrap import build_app
from buycare.config import AppConfig
from buycare.modules.review.service import VersionConflictError
from tests.fixtures import write_png


def _config(root: Path) -> AppConfig:
    return AppConfig(
        root_dir=root, evidence_dir=root / "evidence", dossiers_file=root / "dossiers.json",
        review_dir=root / "review", deadline_results_file=root / "deadline_results.json",
        ocr_provider="fake", extraction_provider="fake",
    )


def _prepare(app, root: Path, dossier_id: str | None = None):
    if dossier_id is None:
        dossier_id = app.dossiers.create("original name").dossier_id
    image = write_png(root / "receipt.png")
    processed = app.process_evidence.run(ProcessEvidenceRequest(dossier_id, [image]))
    store = AtomicJsonStore()
    draft = store.read(processed.draft_path)
    for item in draft["items"]:
        if item["name"] in ("product_name", "merchant", "amount", "warranty_duration_value", "warranty_duration_unit"):
            item["selected"] = True
        if item["name"] == "warranty_start_date":
            item.update(value="2026-10-01", selected=True)
    store.write(processed.draft_path, draft)
    return dossier_id, processed.draft_path, draft


def _assert_consistent(config: AppConfig, dossier_id: str, version: int = 1):
    store = AtomicJsonStore()
    records = store.read(config.review_dir / "confirmations.json")["confirmations"][dossier_id]
    deadlines = store.read(config.deadline_results_file)["deadline_results"][dossier_id]
    dossier = build_app(config).dossiers.get(dossier_id)
    assert len(records) == version
    assert len(deadlines) == version
    assert records[-1]["new_version"] == deadlines[-1]["confirmation_version"] == dossier.version.version == version
    assert dossier.deadline_result_ref == f"deadline_results.json#{dossier_id}#{version}"
    assert dossier.product_name == "智能手表X1运动版"
    assert deadlines[-1]["due_date"] == "2027-10-01"
    return records[-1]["confirmation_id"]


@pytest.mark.parametrize("point", [
    "intent_before", "review_before", "review_after", "dossier_after",
    "deadline_before", "deadline_after", "link_after", "complete_before", "complete_after",
])
def test_write_failure_then_restart_resumes_same_confirmation(tmp_path, monkeypatch, point):
    config = _config(tmp_path)
    app = build_app(config)
    dossier_id, draft_path, _ = _prepare(app, tmp_path)
    store = app.confirm_and_calculate._json_store
    original = store.write
    fired = []

    def at_boundary(path, payload):
        path = Path(path)
        matches = (
            (point == "intent_before" and path.parent.name == "confirmation-intents" and not payload.get("complete"))
            or (point.startswith("review_") and path.name == "confirmations.json")
            or (point == "dossier_after" and path == config.dossiers_file and not payload["dossiers"][dossier_id]["deadline_result_ref"])
            or (point.startswith("deadline_") and path == config.deadline_results_file)
            or (point == "link_after" and path == config.dossiers_file and payload["dossiers"][dossier_id]["deadline_result_ref"])
            or (point.startswith("complete_") and path.parent.name == "confirmation-intents" and payload.get("complete"))
        )
        if matches and not fired:
            fired.append(True)
            if point.endswith("after"):
                original(path, payload)
            raise OSError(f"injected {point}")
        return original(path, payload)

    with monkeypatch.context() as patch:
        patch.setattr(store, "write", at_boundary)
        with pytest.raises(OSError, match="injected"):
            app.confirm_and_calculate.run(draft_path)
    assert fired
    resumed = build_app(config).confirm_and_calculate.run(draft_path)
    confirmation_id = _assert_consistent(config, dossier_id)
    assert resumed.confirmation_id == confirmation_id
    replayed = build_app(config).confirm_and_calculate.run(draft_path)
    assert replayed.confirmation_id == resumed.confirmation_id
    assert replayed.deadline.to_primitive() == resumed.deadline.to_primitive()
    _assert_consistent(config, dossier_id)


def test_pending_confirmation_rejects_different_or_changed_draft(tmp_path, monkeypatch):
    config = _config(tmp_path)
    app = build_app(config)
    dossier_id, draft_path, draft = _prepare(app, tmp_path)
    def fail_save(*args):
        raise OSError("dossier unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(app.dossiers._repo, "save", fail_save)
        with pytest.raises(OSError):
            app.confirm_and_calculate.run(draft_path)
    assert app.review._repo.current_version(dossier_id) == 1
    assert app.dossiers.get(dossier_id).version.version == 0
    store = AtomicJsonStore()
    changed = copy.deepcopy(draft)
    changed["items"][0]["value"] = "different product"
    store.write(draft_path, changed)
    with pytest.raises(VersionConflictError, match="内容已改变"):
        build_app(config).confirm_and_calculate.run(draft_path)
    changed["draft_id"] = "different-draft"
    other_path = config.review_dir / "different.json"
    store.write(other_path, changed)
    with pytest.raises(VersionConflictError, match="未完成确认"):
        build_app(config).confirm_and_calculate.run(other_path)
    store.write(draft_path, draft)
    build_app(config).confirm_and_calculate.run(draft_path)
    _assert_consistent(config, dossier_id)


def test_completed_retry_is_idempotent_but_cannot_overwrite_a_new_confirmation(tmp_path):
    config = _config(tmp_path)
    app = build_app(config)
    dossier_id, first_path, first_draft = _prepare(app, tmp_path)
    first = app.confirm_and_calculate.run(first_path)
    assert app.confirm_and_calculate.run(first_path).confirmation_id == first.confirmation_id
    altered = copy.deepcopy(first_draft)
    altered["items"][0]["value"] = "changed completed draft"
    AtomicJsonStore().write(first_path, altered)
    with pytest.raises(VersionConflictError, match="内容已改变"):
        app.confirm_and_calculate.run(first_path)
    AtomicJsonStore().write(first_path, first_draft)
    _, second_path, _ = _prepare(app, tmp_path, dossier_id)
    assert app.confirm_and_calculate.run(second_path).new_version == 2
    with pytest.raises(VersionConflictError):
        app.confirm_and_calculate.run(first_path)
    _assert_consistent(config, dossier_id, 2)


def test_concurrent_same_draft_is_one_confirmation_and_deadline(tmp_path):
    config = _config(tmp_path)
    first, second = build_app(config), build_app(config)
    dossier_id, draft_path, _ = _prepare(first, tmp_path)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda app: app.confirm_and_calculate.run(draft_path), [first, second]))
    assert results[0].confirmation_id == results[1].confirmation_id
    _assert_consistent(config, dossier_id)


def test_corrupt_recovery_record_cannot_replace_frozen_draft_values(tmp_path, monkeypatch):
    config = _config(tmp_path)
    app = build_app(config)
    dossier_id, draft_path, _ = _prepare(app, tmp_path)

    def fail_review(*args):
        raise OSError("review write unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(app.review._repo, "save_confirmation", fail_review)
        with pytest.raises(OSError):
            app.confirm_and_calculate.run(draft_path)
    intent_path = next((tmp_path / "confirmation-intents").glob("*.json"))
    store = AtomicJsonStore()
    intent = store.read(intent_path)
    intent["confirmation"]["items"][0]["value"] = "corrupt recovery value"
    store.write(intent_path, intent)
    with pytest.raises(VersionConflictError, match="确认内容不一致"):
        build_app(config).confirm_and_calculate.run(draft_path)
    assert app.review._repo.current_version(dossier_id) == 0
    assert app.dossiers.get(dossier_id).product_name == "original name"


def test_reimported_identical_images_do_not_create_ambiguous_ocr_sources(tmp_path):
    app = build_app(_config(tmp_path))
    dossier_id = app.dossiers.create("original name").dossier_id
    first = write_png(tmp_path / "first.png")
    second = write_png(tmp_path / "second.png")
    processed = app.process_evidence.run(ProcessEvidenceRequest(dossier_id, [first, second, first]))
    assert len(app.dossiers.get(dossier_id).evidence_ids) == 1
    candidate = next(field for field in processed.candidates if field.name == "product_name")
    assert candidate.value == "智能手表X1运动版"
    assert candidate.quote


def test_same_confirmation_deadline_reuses_reference_and_rejects_conflicting_payload(tmp_path):
    config = _config(tmp_path)
    app = build_app(config)
    _, draft_path, _ = _prepare(app, tmp_path)
    result = app.confirm_and_calculate.run(draft_path)
    store = AtomicJsonStore()
    deadlines = LocalDeadlineResultStore(store, config.deadline_results_file)
    before = store.read(config.deadline_results_file)
    ref = deadlines.save(result.deadline)
    assert ref.endswith("#1")
    assert store.read(config.deadline_results_file) == before
    conflicting = replace(result.deadline, due_date=result.deadline.due_date + timedelta(days=1))
    with pytest.raises(ValueError, match="期限结果不一致"):
        deadlines.save(conflicting)
    assert store.read(config.deadline_results_file) == before


def test_process_exit_after_review_write_recovers_with_real_files(tmp_path):
    root = tmp_path / "中文恢复"
    config = _config(root)
    app = build_app(config)
    dossier_id, draft_path, _ = _prepare(app, root)
    script = """
import os, sys
from pathlib import Path
from buycare.bootstrap import build_app
from buycare.config import AppConfig
root = Path(sys.argv[1])
config = AppConfig(root_dir=root,evidence_dir=root/'evidence',dossiers_file=root/'dossiers.json',review_dir=root/'review',deadline_results_file=root/'deadline_results.json',ocr_provider='fake',extraction_provider='fake')
app = build_app(config)
store = app.confirm_and_calculate._json_store
original = store.write
def exit_after_review(path, payload):
    original(path, payload)
    if Path(path).name == 'confirmations.json':
        os._exit(23)
store.write = exit_after_review
app.confirm_and_calculate.run(Path(sys.argv[2]))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    process = subprocess.run([sys.executable, "-c", script, str(root), str(draft_path)], env=env, timeout=30)
    assert process.returncode == 23
    assert build_app(config).dossiers.get(dossier_id).version.version == 0
    assert build_app(config).review._repo.current_version(dossier_id) == 1
    result = build_app(config).confirm_and_calculate.run(draft_path)
    assert result.confirmation_id == _assert_consistent(config, dossier_id)
