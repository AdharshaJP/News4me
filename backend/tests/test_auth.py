import re

import pytest

from tests.conftest import CapturingMailer, register

PW = "s3cretpass1"


async def test_register_login_me(client):
    h = await register(client)
    me = await client.get("/api/users/me", headers=h)
    assert me.status_code == 200 and me.json()["email"] == "reader@example.com"
    assert "password" not in me.text and "hash" not in me.text
    r = await client.post("/api/auth/login", json={"email": "READER@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["access_token"]


async def test_passwords_are_hashed_with_argon2(client, session):
    from sqlalchemy import select

    from app.models.user import User

    await register(client)
    u = (await session.execute(select(User))).scalar_one()
    assert u.password_hash.startswith("$argon2") and PW not in u.password_hash


@pytest.mark.parametrize("pw,confirm,msg", [
    ("short1", "short1", "at least"), ("onlyletters", "onlyletters", "mix"),
    ("s3cretpass1", "different1", "do not match"),
])
async def test_register_validation(client, pw, confirm, msg):
    r = await client.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": pw, "confirm_password": confirm})
    assert r.status_code == 422 and msg in r.json()["detail"]


async def test_register_rejects_bad_email_and_duplicates(client):
    bad = await client.post("/api/auth/register", json={"name": "A", "email": "nope", "password": PW, "confirm_password": PW})
    assert bad.status_code == 422
    await register(client)
    dup = await client.post("/api/auth/register", json={"name": "B", "email": "Reader@Example.com", "password": PW, "confirm_password": PW})
    assert dup.status_code == 409


async def test_login_failures_are_generic(client):
    await register(client)
    wrong = await client.post("/api/auth/login", json={"email": "reader@example.com", "password": "wrongpass1"})
    unknown = await client.post("/api/auth/login", json={"email": "ghost@example.com", "password": PW})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # no account enumeration


@pytest.mark.parametrize("path", [
    "/api/users/me", "/api/editions/today", "/api/preferences", "/api/personalization", "/api/saved", "/api/history",
    "/api/news", "/api/news/search?q=ai",
])
async def test_protected_endpoints_require_auth(client, path):
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer garbage"})).status_code == 401


async def test_refresh_rotates_and_detects_reuse(client):
    r = await client.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": PW, "confirm_password": PW})
    old_cookie = r.cookies.get("n4m_refresh")
    assert old_cookie
    ok = await client.post("/api/auth/refresh")
    assert ok.status_code == 200 and ok.json()["access_token"]
    new_cookie = ok.cookies.get("n4m_refresh") or client.cookies.get("n4m_refresh")
    assert new_cookie != old_cookie
    # replaying the spent token is treated as theft: the whole family is revoked
    client.cookies.set("n4m_refresh", old_cookie, path="/api/auth")
    replay = await client.post("/api/auth/refresh")
    assert replay.status_code == 401
    client.cookies.set("n4m_refresh", new_cookie, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_refresh_without_cookie_and_logout(client):
    assert (await client.post("/api/auth/refresh")).status_code == 401
    await client.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": PW, "confirm_password": PW})
    cookie = client.cookies.get("n4m_refresh")
    assert (await client.post("/api/auth/logout")).status_code == 204
    client.cookies.set("n4m_refresh", cookie, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401  # revoked server-side


async def test_refresh_token_is_httponly_cookie(client):
    r = await client.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": PW, "confirm_password": PW})
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "path=/api/auth" in header


async def test_access_token_cannot_be_used_as_refresh(client):
    r = await client.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": PW, "confirm_password": PW})
    client.cookies.set("n4m_refresh", r.json()["access_token"], path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401


def _token_from_outbox(idx=-1):
    return re.search(r"token=([\w\-]+)", CapturingMailer.outbox[idx][2]).group(1)


async def test_email_verification(client):
    h = await register(client)
    assert (await client.get("/api/users/me", headers=h)).json()["is_verified"] is False
    token = _token_from_outbox()
    assert (await client.post("/api/auth/verify-email", json={"token": token})).status_code == 204
    assert (await client.get("/api/users/me", headers=h)).json()["is_verified"] is True
    assert (await client.post("/api/auth/verify-email", json={"token": token})).status_code == 400  # single use


async def test_password_reset_flow(client):
    await register(client)
    CapturingMailer.outbox.clear()
    r = await client.post("/api/auth/forgot-password", json={"email": "reader@example.com"})
    assert r.status_code == 202
    token = _token_from_outbox()
    new = "brandnewpass9"
    done = await client.post("/api/auth/reset-password", json={"token": token, "password": new, "confirm_password": new})
    assert done.status_code == 204
    assert (await client.post("/api/auth/login", json={"email": "reader@example.com", "password": PW})).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "reader@example.com", "password": new})).status_code == 200
    again = await client.post("/api/auth/reset-password", json={"token": token, "password": new, "confirm_password": new})
    assert again.status_code == 400


async def test_forgot_password_does_not_reveal_accounts(client):
    CapturingMailer.outbox.clear()
    r = await client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert r.status_code == 202 and CapturingMailer.outbox == []


async def test_google_oauth_disabled_by_default(client):
    assert (await client.get("/api/auth/providers")).json() == {"google": False}
    assert (await client.get("/api/auth/google/login")).status_code == 501


async def test_auth_rate_limit(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "3")
    get_settings.cache_clear()
    codes = [(await client.post("/api/auth/login", json={"email": "x@example.com", "password": "whatever1"})).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
