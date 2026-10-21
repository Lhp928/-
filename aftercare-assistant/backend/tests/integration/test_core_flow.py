"""fake 适配器端到端集成测试：购买档案 -> 凭证 -> OCR -> 提取 -> 待核对 -> 确认 -> 期限 -> 保存/重读。

全程使用 fake 适配器，不访问网络；用 ``tmp_path`` 作为 ``root_dir``。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from buycare.adapters.storage.deadline_store import LocalDeadlineResultStore
from buycare.adapters.storage.json_store import AtomicJsonStore
from buycare.application.process_evidence import ProcessEvidenceRequest
from buycare.bootstrap import build_app
from buycare.config import AppConfig
from buycare.modules.deadlines.domain import DeadlineStatus
from buycare.modules.review.service import VersionConflictError
from tests.fixtures import write_png

_JSON = AtomicJsonStore()


# --------------------------------------------------------------------------- helpers
def _make_config(root: Path) -> AppConfig:
    """基于给定 root_dir 构造全 fake 配置（与 AppConfig.from_env 的字段布局一致）。"""
    return AppConfig(
        root_dir=root,
        evidence_dir=root / "evidence",
        dossiers_file=root / "dossiers.json",
        review_dir=root / "review",
        deadline_results_file=root / "deadline_results.json",
        ocr_provider="fake",
        extraction_provider="fake",
    )


def _load_draft(path: Path) -> dict:
    return _JSON.read(path)


def _save_draft(path: Path, data: dict) -> None:
    _JSON.write(path, data)


def _select_all(data: dict) -> None:
    for item in data["items"]:
        item["selected"] = True


def _item(data: dict, name: str) -> dict:
    for item in data["items"]:
        if item["name"] == name:
            return item
    raise AssertionError(f"草稿中缺少字段 {name}")


def _set_value(data: dict, name: str, value: object, *, selected: bool = True) -> None:
    item = _item(data, name)
    item["value"] = value
    item["selected"] = selected


def _process(app, dossier_id: str, image: Path):
    return app.process_evidence.run(ProcessEvidenceRequest(dossier_id, [image]))


def _prepare_confirmable_draft(draft_path: Path, start_date: str = "2026-10-01") -> None:
    """模拟用户：勾选全部候选，并人工补齐保修起算日。"""
    data = _load_draft(draft_path)
    _select_all(data)
    _set_value(data, "warranty_start_date", start_date)
    _save_draft(draft_path, data)


# --------------------------------------------------------------------------- tests
def test_fake_end_to_end_core_flow(tmp_path):
    """完整链路：建档案 -> 导入 -> OCR -> 提取 -> 待核对 -> 确认 -> DURATION 计算 -> 保存。"""
    config = _make_config(tmp_path)
    app = build_app(config)
    dossier = app.dossiers.create("智能手表X1运动版", merchant="星辰数码旗舰店")
    image = write_png(tmp_path / "receipt.png")

    result = _process(app, dossier.dossier_id, image)

    assert result.draft_path.is_file()
    assert result.evidence_ids  # 至少导入一条凭证
    candidate_names = {c.name for c in result.candidates}
    assert {"product_name", "merchant", "amount", "warranty_duration_value"} <= candidate_names

    _prepare_confirmable_draft(result.draft_path)
    confirmed = app.confirm_and_calculate.run(result.draft_path)

    assert confirmed.new_version == 1
    assert confirmed.deadline.status is DeadlineStatus.RESOLVED
    # 12 个月，SAME_DAY -> 2026-10-01 + 12 月 = 2027-10-01
    assert confirmed.deadline.due_date == date(2027, 10, 1)

    saved = app.dossiers.get(dossier.dossier_id)
    assert saved.version.version == 1
    assert saved.deadline_result_ref  # 已关联期限结果


def test_confirmed_facts_use_extracted_and_manual_sources(tmp_path):
    """候选来源保留 extracted_confirmed；人工补齐的保修起算日为 manual_input。"""
    app = build_app(_make_config(tmp_path))
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    result = _process(app, dossier.dossier_id, image)

    _prepare_confirmable_draft(result.draft_path)
    app.confirm_and_calculate.run(result.draft_path)

    saved = app.dossiers.get(dossier.dossier_id)
    # 金额来自候选原文 -> extracted_confirmed
    assert saved.facts["amount"].source == "extracted_confirmed"
    # 保修起算日为人工补齐 -> manual_input
    assert saved.facts["warranty_start_date"].source == "manual_input"
    assert saved.facts["warranty_start_date"].value == "2026-10-01"


def test_restart_reread_is_consistent(tmp_path):
    """程序重启后（同一 root_dir 重新组装）档案与期限结果一致。"""
    config = _make_config(tmp_path)
    app = build_app(config)
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    result = _process(app, dossier.dossier_id, image)
    _prepare_confirmable_draft(result.draft_path)
    app.confirm_and_calculate.run(result.draft_path)

    # 模拟进程重启
    app2 = build_app(_make_config(tmp_path))
    reloaded = app2.dossiers.get(dossier.dossier_id)
    assert reloaded.version.version == 1
    assert reloaded.facts["warranty_start_date"].source == "manual_input"

    deadline_store = LocalDeadlineResultStore(AtomicJsonStore(), config.deadline_results_file)
    latest = deadline_store.get_latest(dossier.dossier_id)
    assert latest is not None
    assert latest.status is DeadlineStatus.RESOLVED
    assert latest.due_date == date(2027, 10, 1)
    assert latest.confirmation_version == 1


def test_stale_draft_is_rejected(tmp_path):
    """旧版本核对文件（base_version 落后）再次提交 -> VersionConflictError。"""
    app = build_app(_make_config(tmp_path))
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    result = _process(app, dossier.dossier_id, image)
    _prepare_confirmable_draft(result.draft_path)

    completed = app.confirm_and_calculate.run(result.draft_path)  # 版本 -> 1
    replayed = app.confirm_and_calculate.run(result.draft_path)
    assert replayed.confirmation_id == completed.confirmation_id
    assert replayed.new_version == completed.new_version

    latest = _process(app, dossier.dossier_id, image)
    _prepare_confirmable_draft(latest.draft_path)
    assert app.confirm_and_calculate.run(latest.draft_path).new_version == 2

    with pytest.raises(VersionConflictError):
        app.confirm_and_calculate.run(result.draft_path)  # 不能覆盖后续版本


def test_reextraction_does_not_overwrite_confirmed(tmp_path):
    """重新提取不得覆盖已确认信息。"""
    app = build_app(_make_config(tmp_path))
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    first = _process(app, dossier.dossier_id, image)
    _prepare_confirmable_draft(first.draft_path)
    app.confirm_and_calculate.run(first.draft_path)

    # 二次提取（内容去重 -> 复用凭证），仅生成新草稿
    second = _process(app, dossier.dossier_id, image)
    assert second.draft_id != first.draft_id

    after = app.dossiers.get(dossier.dossier_id)
    assert after.version.version == 1
    assert after.facts["warranty_start_date"].source == "manual_input"
    assert after.facts["warranty_start_date"].value == "2026-10-01"


def test_manual_edit_is_saved_with_manual_input_source(tmp_path):
    """人工修改候选值被保存，且来源标记为 manual_input。"""
    app = build_app(_make_config(tmp_path))
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    result = _process(app, dossier.dossier_id, image)

    data = _load_draft(result.draft_path)
    _select_all(data)
    _set_value(data, "product_name", "用户手填商品名")
    _set_value(data, "warranty_start_date", "2026-10-01")
    _save_draft(result.draft_path, data)

    app.confirm_and_calculate.run(result.draft_path)

    saved = app.dossiers.get(dossier.dossier_id)
    assert saved.product_name == "用户手填商品名"
    assert saved.facts["product_name"].source == "manual_input"
    assert saved.facts["product_name"].value == "用户手填商品名"


def test_missing_start_date_yields_pending(tmp_path):
    """缺失起算日期（未补齐 warranty_start_date）-> 期限 PENDING，不产出到期日。"""
    app = build_app(_make_config(tmp_path))
    dossier = app.dossiers.create("智能手表X1运动版")
    image = write_png(tmp_path / "receipt.png")
    result = _process(app, dossier.dossier_id, image)

    # 勾选全部（含 duration value/unit），但 warranty_start_date 保持 MISSING（value=None）。
    data = _load_draft(result.draft_path)
    _select_all(data)
    _save_draft(result.draft_path, data)

    confirmed = app.confirm_and_calculate.run(result.draft_path)

    assert confirmed.deadline.status is DeadlineStatus.PENDING
    assert confirmed.deadline.due_date is None
    assert confirmed.deadline.pending_reason

    saved = app.dossiers.get(dossier.dossier_id)
    assert saved.deadline_result_ref  # 结果（即使 PENDING）也已保存并关联
