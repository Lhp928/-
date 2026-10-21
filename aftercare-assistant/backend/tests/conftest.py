"""测试夹具：隔离的 SQLite + 受控目录 + 真实 FastAPI 应用。"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from tests.support import ASGIClient, make_settings  # noqa: E402


def idem(seed: str | None = None) -> dict:
    return {"Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_DNS, seed or uuid.uuid4().hex))}


@pytest.fixture
def client_factory(tmp_path):
    def _make(**overrides):
        return ASGIClient.from_settings(make_settings(tmp_path, **overrides))

    return _make


@pytest.fixture
def client(client_factory):
    return client_factory()


@pytest.fixture
def create_item(client):
    def _create(**fields):
        payload = {"name": "阅读台灯"}
        payload.update(fields)
        resp = client.post("/api/v1/items", headers=idem(), json=payload)
        assert resp.status_code == 201, resp.text
        return resp.json()["data"]

    return _create