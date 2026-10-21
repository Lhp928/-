"""Signed session validation and fail-closed identity boundaries."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from time import time

import pytest

from app.core.config import Settings
from app.core.sessions import issue_session_cookie, verify_session_cookie
from tests.conftest import idem
from tests.session_support import TEST_SESSION_SECRET, signed_session


def test_signed_session_can_read_and_update_its_own_item(client_factory):
    client = client_factory(dev_user_id=None, session_secret=TEST_SESSION_SECRET)
    cookie = signed_session("user_a")
    created = client.post(
        "/api/v1/items", cookies=cookie, headers=idem(), json={"name": "我的物品"}
    )
    assert created.status_code == 201
    item = created.json()["data"]
    assert client.get(f"/api/v1/items/{item['id']}", cookies=cookie).status_code == 200
    updated = client.patch(
        f"/api/v1/items/{item['id']}", cookies=cookie,
        json={"expectedRevision": 1, "changes": {"name": "已更新"}},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["revision"] == 2


@pytest.mark.parametrize("invalid_kind", [
    "plaintext", "malformed", "payload_tamper", "signature_tamper", "wrong_secret", "expired",
])
def test_invalid_session_cannot_read_or_modify_an_existing_item(client_factory, invalid_kind):
    client = client_factory(dev_user_id=None, session_secret=TEST_SESSION_SECRET)
    valid_cookie = signed_session("user_a")
    item = client.post(
        "/api/v1/items", cookies=valid_cookie, headers=idem(), json={"name": "原始物品"}
    ).json()["data"]
    token = valid_cookie["aftercare_session"]
    version, payload, signature = token.split(".")
    if invalid_kind == "plaintext":
        token = "user_a"
    elif invalid_kind == "malformed":
        token = "v1.invalid$.invalid$"
    elif invalid_kind == "payload_tamper":
        other_payload = signed_session("user_b")["aftercare_session"].split(".")[1]
        token = f"{version}.{other_payload}.{signature}"
    elif invalid_kind == "signature_tamper":
        token = f"{version}.{payload}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"
    elif invalid_kind == "wrong_secret":
        token = issue_session_cookie("user_a", "another-synthetic-session-key-0123456789", expires_at=int(time()) + 3600)
    elif invalid_kind == "expired":
        token = issue_session_cookie("user_a", TEST_SESSION_SECRET, expires_at=int(time()) - 1)
    cookie = {"aftercare_session": token}
    for response in [
        client.get("/api/v1/items", cookies=cookie),
        client.patch(f"/api/v1/items/{item['id']}", cookies=cookie,
                     json={"expectedRevision": 1, "changes": {"name": "非法修改"}}),
    ]:
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        assert response.json()["requestId"]
    detail = client.get(f"/api/v1/items/{item['id']}", cookies=valid_cookie).json()["data"]
    assert detail["name"] == "原始物品" and detail["revision"] == 1


@pytest.mark.parametrize("secret", [None, "", "short-key"])
def test_production_without_strong_signing_secret_fails_closed(client_factory, secret):
    client = client_factory(dev_user_id=None, session_secret=secret)
    response = client.get("/api/v1/items", cookies=signed_session("user_a"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_expiry_is_rejected_at_exact_boundary():
    token = issue_session_cookie("user_a", TEST_SESSION_SECRET, expires_at=2_000_000_000)
    assert verify_session_cookie(token, TEST_SESSION_SECRET, now=1_999_999_999) == "user_a"
    assert verify_session_cookie(token, TEST_SESSION_SECRET, now=2_000_000_000) is None
    assert verify_session_cookie(token, TEST_SESSION_SECRET, now=2_000_000_001) is None


def test_development_cookie_cannot_override_the_fixed_user(client_factory):
    client = client_factory(dev_user_id="fixed_dev", session_secret=TEST_SESSION_SECRET)
    item = client.post("/api/v1/items", headers=idem(), json={"name": "开发物品"}).json()["data"]
    for cookie in [{"aftercare_session": "other_user"}, signed_session("other_user")]:
        response = client.get("/api/v1/items", cookies=cookie)
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["data"]["items"]] == [item["id"]]
    with client.app.state.container.db.read() as conn:
        assert client.app.state.container.items.get(conn, item["id"], "fixed_dev") is not None
        assert client.app.state.container.items.get(conn, item["id"], "other_user") is None


@pytest.mark.parametrize("claims", [
    {"sub": "", "exp": 2_000_000_000},
    {"sub": "user_a", "exp": True},
    {"sub": "user_a", "exp": "2000000000"},
    {"sub": "user_a", "exp": 2_000_000_000, "admin": True},
])
def test_even_signed_invalid_claims_are_rejected(claims):
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    signed = f"v1.{payload}"
    signature = base64.urlsafe_b64encode(
        hmac.digest(TEST_SESSION_SECRET.encode(), signed.encode(), hashlib.sha256)
    ).rstrip(b"=").decode()
    assert verify_session_cookie(f"{signed}.{signature}", TEST_SESSION_SECRET, now=1) is None


def test_session_secret_from_environment_is_not_in_settings_repr(monkeypatch, tmp_path):
    monkeypatch.setenv("BUYCARE_SESSION_SECRET", TEST_SESSION_SECRET)
    monkeypatch.setenv("BUYCARE_DEV_USER_ID", "")
    settings = Settings.from_env(tmp_path / "not-present.env")
    assert settings.session_secret == TEST_SESSION_SECRET
    assert settings.dev_user_id is None
    assert TEST_SESSION_SECRET not in repr(settings)
