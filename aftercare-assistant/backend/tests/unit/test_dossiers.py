"""dossiers 模块单元测试：创建/读取/版本推进、金额字符串往返、语义日期共存、已确认信息覆盖。"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal

import pytest

from buycare.adapters.storage.dossier_repo import LocalDossierRepository
from buycare.adapters.storage.json_store import AtomicJsonStore
from buycare.modules.dossiers import (
    SOURCE_MANUAL_INPUT,
    ConfirmedFact,
    DateKind,
    DossierNotFound,
    DossierService,
    Money,
    SemanticDate,
)

_NOW = datetime(2026, 10, 9, 12, 0, 0)


def _make_service(tmp_path):
    """构造注入 fake id_factory / clock 的 DossierService 及底层仓库。"""
    store = AtomicJsonStore()
    path = tmp_path / "dossiers.json"
    repo = LocalDossierRepository(store, path)

    counter = {"n": 0}

    def id_factory() -> str:
        counter["n"] += 1
        return f"d{counter['n']}"

    def clock() -> datetime:
        return _NOW

    return DossierService(repo, id_factory, clock), repo, path


def _read_raw(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_create_read_and_version_advance(tmp_path):
    service, _repo, _path = _make_service(tmp_path)

    dossier = service.create("手机", merchant="某商家", channel="京东", amount=Money(Decimal("1299.00")))
    assert dossier.version.version == 0

    loaded = service.get(dossier.dossier_id)
    assert loaded.product_name == "手机"
    assert loaded.merchant == "某商家"
    assert loaded.channel == "京东"
    assert loaded.version.version == 0

    # 版本随确认推进
    advanced = service.apply_confirmed_facts(
        dossier.dossier_id,
        new_version=1,
        product_name="手机 15",
        merchant=None,
        channel=None,
        amount=None,
        dates=[],
        facts={},
        updated_at=_NOW,
    )
    assert advanced.version.version == 1
    assert service.get(dossier.dossier_id).version.version == 1


def test_get_missing_raises_dossier_not_found(tmp_path):
    service, _repo, _path = _make_service(tmp_path)
    with pytest.raises(DossierNotFound):
        service.get("does-not-exist")


def test_amount_serialized_as_string_and_roundtrips(tmp_path):
    service, _repo, path = _make_service(tmp_path)

    dossier = service.create("耳机", amount=Money(Decimal("1299.00")))

    # 明确字符串序列化
    assert dossier.amount.to_primitive() == {"amount": "1299.00", "currency": "CNY"}
    stored = _read_raw(path)["dossiers"][dossier.dossier_id]["amount"]
    assert stored == {"amount": "1299.00", "currency": "CNY"}

    # 重读后仍是 Decimal 且数值精确
    reloaded = service.get(dossier.dossier_id)
    assert isinstance(reloaded.amount.amount, Decimal)
    assert reloaded.amount.amount == Decimal("1299.00")
    assert reloaded.amount.currency == "CNY"

    # 纯 primitive 往返
    assert Money.from_primitive(dossier.amount.to_primitive()) == dossier.amount


def test_semantic_dates_coexist_and_are_not_merged(tmp_path):
    service, _repo, path = _make_service(tmp_path)
    dossier = service.create("相机")

    dates = [
        SemanticDate(DateKind.ORDER, date(2026, 10, 1), "extracted_confirmed"),
        SemanticDate(DateKind.PAYMENT, date(2026, 10, 1), "manual_input"),
        SemanticDate(DateKind.DELIVERY, date(2026, 10, 4), "extracted_confirmed"),
    ]
    service.apply_confirmed_facts(
        dossier.dossier_id, 1, None, None, None, None, dates, {}, _NOW
    )

    reloaded = service.get(dossier.dossier_id)
    assert {d.kind for d in reloaded.dates} == {
        DateKind.ORDER,
        DateKind.PAYMENT,
        DateKind.DELIVERY,
    }
    assert len(reloaded.dates) == 3

    raw_record = _read_raw(path)["dossiers"][dossier.dossier_id]
    assert [d["kind"] for d in raw_record["dates"]] == ["ORDER", "PAYMENT", "DELIVERY"]
    # 绝不存在被合并的单一 purchase_date
    assert "purchase_date" not in raw_record


def test_attach_evidence_is_idempotent(tmp_path):
    service, _repo, _path = _make_service(tmp_path)
    dossier = service.create("平板")

    service.attach_evidence(dossier.dossier_id, "ev1")
    service.attach_evidence(dossier.dossier_id, "ev1")
    service.attach_evidence(dossier.dossier_id, "ev2")

    assert service.get(dossier.dossier_id).evidence_ids == ["ev1", "ev2"]


def test_apply_confirmed_facts_overrides_only_provided_and_merges_facts(tmp_path):
    service, _repo, _path = _make_service(tmp_path)
    dossier = service.create(
        "旧机", merchant="A商家", channel="B渠道", amount=Money(Decimal("10.00"))
    )

    fact1 = ConfirmedFact(
        name="product_name",
        value="新机",
        source=SOURCE_MANUAL_INPUT,
        source_evidence_id=None,
        source_block_id=None,
        quote=None,
        confirmed_at=_NOW,
    )
    service.apply_confirmed_facts(
        dossier.dossier_id,
        new_version=1,
        product_name="新机",
        merchant=None,
        channel="C渠道",
        amount=None,
        dates=[],
        facts={"product_name": fact1},
        updated_at=_NOW,
    )

    after = service.get(dossier.dossier_id)
    assert after.product_name == "新机"  # 覆盖
    assert after.channel == "C渠道"  # 覆盖
    assert after.merchant == "A商家"  # None -> 未确认，保留原值
    assert after.amount == Money(Decimal("10.00"))  # None -> 保留
    assert after.version.version == 1
    assert set(after.facts) == {"product_name"}

    # 第二轮确认一个新事实：既有已确认事实必须保留（合并而非清空）
    fact2 = ConfirmedFact(
        name="merchant",
        value="D商家",
        source=SOURCE_MANUAL_INPUT,
        source_evidence_id=None,
        source_block_id=None,
        quote=None,
        confirmed_at=_NOW,
    )
    service.apply_confirmed_facts(
        dossier.dossier_id, 2, None, "D商家", None, None, [], {"merchant": fact2}, _NOW
    )
    final = service.get(dossier.dossier_id)
    assert set(final.facts) == {"product_name", "merchant"}
    assert final.facts["merchant"].value == "D商家"
    assert final.version.version == 2


def test_empty_dates_do_not_clear_existing_dates(tmp_path):
    service, _repo, _path = _make_service(tmp_path)
    dossier = service.create("手表")
    service.apply_confirmed_facts(
        dossier.dossier_id,
        1,
        None,
        None,
        None,
        None,
        [SemanticDate(DateKind.PAYMENT, date(2026, 10, 2), "manual_input")],
        {},
        _NOW,
    )
    # 新确认未包含日期 -> 既有已确认日期不被清空
    service.apply_confirmed_facts(dossier.dossier_id, 2, None, None, None, None, [], {}, _NOW)
    assert len(service.get(dossier.dossier_id).dates) == 1