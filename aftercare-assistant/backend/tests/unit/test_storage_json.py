"""通用原子 JSON 存储测试。"""

from __future__ import annotations

import json

import pytest

from buycare.adapters.storage.json_store import AtomicJsonStore, JsonStore, JsonStoreError


def test_atomic_write_creates_parent_and_no_temp_leftover(tmp_path):
    store = AtomicJsonStore()
    target = tmp_path / "nested" / "deep" / "data.json"

    store.write(target, {"a": 1})

    assert target.is_file()
    # 写入完成后不应残留任何 .tmp 临时文件
    leftovers = [p for p in target.parent.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []


def test_write_then_read_consistent(tmp_path):
    store = AtomicJsonStore()
    target = tmp_path / "data.json"
    obj = {"dossiers": {"d1": {"amount": "1299.00", "tags": ["a", "b"]}}, "n": 3, "ok": True}

    store.write(target, obj)

    assert store.read(target) == obj


def test_overwrite_is_atomic_and_reflects_new_value(tmp_path):
    store = AtomicJsonStore()
    target = tmp_path / "data.json"
    store.write(target, {"v": 1})
    store.write(target, {"v": 2})

    assert store.read(target) == {"v": 2}


def test_read_corrupt_json_raises(tmp_path):
    target = tmp_path / "broken.json"
    target.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(JsonStoreError):
        AtomicJsonStore().read(target)


def test_read_empty_json_raises(tmp_path):
    target = tmp_path / "empty.json"
    target.write_text("   \n", encoding="utf-8")

    with pytest.raises(JsonStoreError):
        AtomicJsonStore().read(target)


def test_read_non_object_raises(tmp_path):
    target = tmp_path / "list.json"
    target.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

    with pytest.raises(JsonStoreError):
        AtomicJsonStore().read(target)


def test_read_missing_file_raises_filenotfound(tmp_path):
    with pytest.raises(FileNotFoundError):
        AtomicJsonStore().read(tmp_path / "nope.json")


def test_atomic_json_store_satisfies_protocol():
    assert isinstance(AtomicJsonStore(), JsonStore)