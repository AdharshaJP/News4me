"""Launch safety: caller addresses and sign-in limits, production guards, demo content, mock AI, email, verification, closing accounts."""
import re
import smtplib
import ssl
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app import demo_data, preflight, remove_demo, seed
from app.ai.embeddings import HashingEmbeddings
from app.auth import mailer as mailer_mod
from app.core.config import Settings, get_settings
from app.core.rate_limit import client_ip, reset_local_limits
from app.models.article import Article, ArticleEmbedding
from app.models.discussion import DiscussionComment, DiscussionPost
from app.models.engagement import Bookmark, Reaction
from app.models.social import UserFollow
from app.models.user import RefreshToken, User
from app.reembed import reembed
from tests.conftest import CapturingMailer, onboard, register
from tests.test_discussion import BASE, comments, named, new_post, reply, story, vote

API = "/api"


def switch(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


def request(xff=None, peer="10.0.0.9"):
    return SimpleNamespace(headers={"x-forwarded-for": xff} if xff else {}, client=SimpleNamespace(host=peer))


# ------------------------------------------------------------------ who is calling


def test_a_forged_forwarding_header_is_ignored_without_a_trusted_proxy(monkeypatch):
    switch(monkeypatch, TRUSTED_PROXY_HOPS="0")
    assert client_ip(request("1.2.3.4")) == "10.0.0.9"


def test_behind_proxies_only_what_our_proxies_appended_is_believed(monkeypatch):
    switch(monkeypatch, TRUSTED_PROXY_HOPS="1")
    assert client_ip(request("6.6.6.6, 203.0.113.7")) == "203.0.113.7"  # the left value is the visitor's invention
    assert client_ip(request()) == "10.0.0.9"
    switch(monkeypatch, TRUSTED_PROXY_HOPS="2")
    assert client_ip(request("6.6.6.6, 203.0.113.7, 172.16.0.1")) == "203.0.113.7"
    assert client_ip(request("203.0.113.7")) == "10.0.0.9"  # fewer entries than proxies: something is off, trust none of it


async def test_changing_the_forwarding_header_does_not_buy_more_password_guesses(client, monkeypatch):
    await register(client, "target@example.org")
    switch(monkeypatch, RATE_LIMIT_ENABLED="true", RATE_LIMIT_AUTH_PER_MINUTE="5", RATE_LIMIT_LOGIN_PER_ACCOUNT="100")
    reset_local_limits()
    codes = [(await client.post(f"{API}/auth/login", json={"email": "target@example.org", "password": "wrong-guess-1"}, headers={"X-Forwarded-For": f"9.9.9.{i}"})).status_code for i in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3


async def test_one_account_has_its_own_sign_in_limit_from_any_address(client, monkeypatch):
    await register(client, "target@example.org")
    switch(monkeypatch, RATE_LIMIT_ENABLED="true", RATE_LIMIT_AUTH_PER_MINUTE="1000", RATE_LIMIT_LOGIN_PER_ACCOUNT="3", TRUSTED_PROXY_HOPS="1")
    reset_local_limits()

    async def guess(email, ip):
        return (await client.post(f"{API}/auth/login", json={"email": email, "password": "wrong-guess-1"}, headers={"X-Forwarded-For": ip})).status_code

    assert [await guess("target@example.org", f"203.0.113.{i}") for i in range(5)] == [401, 401, 401, 429, 429]
    assert await guess("someone.else@example.org", "203.0.113.50") == 401  # other accounts are not affected
    mail = [(await client.post(f"{API}/auth/forgot-password", json={"email": "target@example.org"})).status_code for _ in range(5)]
    assert mail == [202, 202, 202, 429, 429]  # nobody can fill an inbox with reset links


# ------------------------------------------------------------------ production guards

GOOD = dict(
    app_env="production", jwt_secret="a" * 48, jwt_refresh_secret="b" * 48, cookie_secure=True, database_url="postgresql://u:p@db/n", frontend_url="https://news.example.org",
    smtp_host="smtp.example.org", smtp_from="News4me <hello@news.example.org>", use_mock_news=False, llm_provider="openai", llm_api_key="k", embedding_provider="openai", embedding_api_key="k",
    rate_limit_enabled=True, require_email_verification=None, smtp_security="starttls", allow_mock_ai=False,
)


def settings(**over):
    return Settings(_env_file=None, **{**GOOD, **over})


def test_a_complete_production_setup_passes():
    assert settings().production_problems() == []
    settings().assert_production_safe()
    assert settings().verification_required is True and settings(app_env="development").verification_required is False


@pytest.mark.parametrize("change, word", [
    ({"jwt_secret": "dev-only-change-me-access-secret-0123456789"}, "default JWT"), ({"jwt_secret": "short"}, "32 characters"), ({"jwt_refresh_secret": "a" * 48}, "different"),
    ({"cookie_secure": False}, "COOKIE_SECURE"), ({"database_url": "sqlite+aiosqlite:///x.db"}, "SQLite"), ({"frontend_url": "http://localhost:5173"}, "FRONTEND_URL"),
    ({"smtp_host": ""}, "SMTP_HOST"), ({"smtp_from": "x@news4me.local"}, "SMTP_FROM"), ({"smtp_security": "none"}, "unencrypted"), ({"require_email_verification": False}, "VERIFICATION"),
    ({"rate_limit_enabled": False}, "RATE_LIMIT"), ({"use_mock_news": True}, "USE_MOCK_NEWS"), ({"llm_provider": "mock"}, "LLM_PROVIDER"), ({"llm_api_key": ""}, "LLM_PROVIDER"),
    ({"embedding_provider": "mock"}, "EMBEDDING_PROVIDER"), ({"embedding_api_key": ""}, "EMBEDDING_PROVIDER"),
])
def test_production_refuses_to_start_when_something_is_unsafe(change, word):
    with pytest.raises(RuntimeError, match="Refusing to start in production") as err:
        settings(**change).assert_production_safe()
    assert word in str(err.value)


def test_mock_ai_is_only_accepted_on_purpose_and_development_is_never_blocked():
    settings(llm_provider="mock", llm_api_key="", embedding_provider="mock", embedding_api_key="", allow_mock_ai=True).assert_production_safe()
    settings(app_env="development", llm_provider="mock", smtp_host="", cookie_secure=False).assert_production_safe()


async def test_demo_accounts_block_production_and_the_seed_never_runs_there(client, session, monkeypatch):
    await demo_data.refuse_demo_accounts_in_production(session)  # an empty database is fine
    await register(client, "asha@news4me.dev")
    with pytest.raises(RuntimeError, match="demo account"):
        await demo_data.refuse_demo_accounts_in_production(session)
    switch(monkeypatch, APP_ENV="production")
    with pytest.raises(SystemExit, match="never runs in production"):
        await seed.seed()


async def test_preflight_lists_problems_without_changing_anything(client, news, session):
    await register(client, "asha@news4me.dev")
    found = " ".join(await preflight.problems())
    assert "demo account" in found and "fictional sample stories" in found and "APP_ENV" in found
    assert (await demo_data.count(session))["accounts"] == 1


async def test_removing_demo_content_previews_first_and_keeps_real_accounts(client, news, session, capsys):
    demo = await named(client, "asha@news4me.dev", "Asha Demo")
    real = await named(client, "real@example.org", "Real Reader")
    art = await story(session)
    await new_post(client, demo, art.id, title="Demo words")
    await onboard(client, real)
    await client.get(f"{API}/editions/today", headers=real)  # a real reader's edition points at sample stories
    before = await demo_data.count(session)
    assert before["accounts"] == 1 and before["articles"] > 0 and before["discussions_on_those_articles"] == 1
    await session.commit()

    await remove_demo.run(apply=False)
    assert "Nothing was changed" in capsys.readouterr().out and (await demo_data.count(session)) == before
    await session.commit()
    await remove_demo.run(apply=True)
    assert (await demo_data.count(session)) == {"accounts": 0, "articles": 0, "discussions_on_those_articles": 0}
    emails = list((await session.execute(select(User.email))).scalars())
    assert emails == ["real@example.org"]
    assert (await client.get(f"{API}/users/me", headers=real)).status_code == 200


async def test_reembedding_replaces_other_models_vectors_in_place(news, session):
    class Newer(HashingEmbeddings):
        def __init__(self, dim):
            super().__init__(dim)
            self.model = "newer-model"

    dim = get_settings().embedding_dim
    total = (await session.execute(select(func.count()).select_from(ArticleEmbedding))).scalar_one()
    assert total > 0
    assert await reembed(session, Newer(dim), dim, batch=7) == total
    assert set((await session.execute(select(ArticleEmbedding.embedding_model))).scalars()) == {"newer-model"}
    assert (await session.execute(select(func.count()).select_from(ArticleEmbedding))).scalar_one() == total
    assert await reembed(session, Newer(dim), dim) == 0  # safe to run again


async def test_reembedding_stops_if_the_vector_size_does_not_match(news, session):
    from app.ai.base import AIProviderError

    class Wrong(HashingEmbeddings):
        def __init__(self):
            super().__init__(16)
            self.model = "wrong-size"

    with pytest.raises(AIProviderError, match="dimensional"):
        await reembed(session, Wrong(), get_settings().embedding_dim)
    assert "wrong-size" not in set((await session.execute(select(ArticleEmbedding.embedding_model))).scalars())


# ------------------------------------------------------------------ email


class FakeSMTP:
    log: list = []

    def __init__(self, host, port, timeout=None, context=None):
        self.log.append(("connect", type(self).__name__, port, context))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.log.append(("starttls", context))

    def login(self, u, p):
        self.log.append(("login", u))

    def send_message(self, m):
        self.log.append(("send", m["To"]))


class FakeSSL(FakeSMTP):
    pass


@pytest.mark.parametrize("security, port", [("starttls", "587"), ("ssl", "465")])
async def test_mail_is_sent_encrypted_and_the_server_certificate_is_checked(monkeypatch, security, port):
    FakeSMTP.log = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSSL)
    switch(monkeypatch, SMTP_HOST="smtp.example.org", SMTP_PORT=port, SMTP_SECURITY=security, SMTP_USER="u", SMTP_PASSWORD="p")
    await mailer_mod.SMTPMailer().send("to@example.org", "Hi", "Body")
    steps = [x[0] for x in FakeSMTP.log]
    context = FakeSMTP.log[0][3] if security == "ssl" else FakeSMTP.log[1][1]
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert steps == (["connect", "login", "send"] if security == "ssl" else ["connect", "starttls", "login", "send"])


# ------------------------------------------------------------------ email verification


def last_link_token():
    return re.search(r"token=([\w\-]+)", CapturingMailer.outbox[-1][2]).group(1)


async def test_unverified_readers_can_read_but_not_do_anything_others_see(client, news, session, monkeypatch):
    switch(monkeypatch, REQUIRE_EMAIL_VERIFICATION="true")
    h = await register(client, "new@example.org")
    me = (await client.get(f"{API}/users/me", headers=h)).json()
    assert me["needs_verification"] is True and me["is_verified"] is False
    art = await story(session)
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=h)).status_code == 200
    assert (await client.get(f"{API}/news", headers=h)).status_code == 200
    for r in (
        await client.put(f"{API}/users/me/display-name", headers=h, json={"display_name": "Newcomer"}),
        await client.put(f"{API}/users/me/profile", headers=h, json={"bio": "hello"}),
        await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "T", "body": "B"}),
        await client.put(f"{API}/readers/anyone/follow", headers=h, json={"notify": True}),
    ):
        assert r.status_code == 403 and "verify your email" in r.json()["detail"]

    sent = len(CapturingMailer.outbox)
    assert (await client.post(f"{API}/auth/resend-verification", headers=h)).status_code == 202
    assert len(CapturingMailer.outbox) == sent + 1 and CapturingMailer.outbox[-1][0] == "new@example.org"
    assert (await client.post(f"{API}/auth/verify-email", json={"token": last_link_token()})).status_code == 204
    assert (await client.get(f"{API}/users/me", headers=h)).json()["needs_verification"] is False
    assert (await client.put(f"{API}/users/me/display-name", headers=h, json={"display_name": "Newcomer"})).status_code == 200
    again = len(CapturingMailer.outbox)
    await client.post(f"{API}/auth/resend-verification", headers=h)
    assert len(CapturingMailer.outbox) == again  # already verified: nothing is sent


async def test_a_password_reset_also_proves_the_address_and_a_failed_send_is_admitted(client, monkeypatch):
    switch(monkeypatch, REQUIRE_EMAIL_VERIFICATION="true")
    h = await register(client, "new@example.org")

    class Broken(mailer_mod.Mailer):
        async def send(self, *a):
            raise OSError("mail server down")

    with monkeypatch.context() as m:
        m.setattr("app.auth.service.get_mailer", lambda: Broken())
        assert (await client.post(f"{API}/auth/resend-verification", headers=h)).status_code == 503
    await client.post(f"{API}/auth/forgot-password", json={"email": "new@example.org"})
    r = await client.post(f"{API}/auth/reset-password", json={"token": last_link_token(), "password": "an0ther-pass", "confirm_password": "an0ther-pass"})
    assert r.status_code == 204, r.text
    login = await client.post(f"{API}/auth/login", json={"email": "new@example.org", "password": "an0ther-pass"})
    assert login.json()["user"]["needs_verification"] is False


async def test_resending_needs_a_login(client):
    assert (await client.post(f"{API}/auth/resend-verification")).status_code == 401


# ------------------------------------------------------------------ closing an account


async def close(client, h, **body):
    return await client.post(f"{API}/users/me/delete", headers=h, json=body)


async def test_closing_an_account_needs_the_right_password(client):
    h = await register(client, "bye@example.org", password="s3cretpass1")
    assert (await close(client, h)).status_code == 403
    assert (await close(client, h, password="not-it")).status_code == 403
    assert (await close(client, h, confirm_email="bye@example.org")).status_code == 403  # an email is not enough when there is a password
    assert (await client.get(f"{API}/users/me", headers=h)).status_code == 200
    assert (await client.post(f"{API}/users/me/delete", json={"password": "s3cretpass1"})).status_code == 401


async def test_a_google_only_account_confirms_with_its_email(client, session):
    h = await register(client, "g@example.org")
    user = (await session.execute(select(User).where(User.email == "g@example.org"))).scalar_one()
    user.password_hash = None
    await session.commit()
    assert (await client.get(f"{API}/users/me", headers=h)).json()["google_only"] is True
    assert (await close(client, h, confirm_email="wrong@example.org")).status_code == 403
    assert (await close(client, h, confirm_email="G@example.org")).status_code == 204


async def test_closing_an_account_removes_the_person_and_keeps_other_peoples_conversation(client, news, session):
    leaver = await named(client, "leaver@example.org", "Leaver")
    other = await named(client, "stayer@example.org", "Stayer")
    await onboard(client, leaver)
    await client.get(f"{API}/editions/today", headers=leaver)
    art = await story(session)
    await client.post(f"{API}/news/{art.id}/interactions", headers=leaver, json={"type": "open"})
    mine = await new_post(client, leaver, art.id, title="My secret title", body="My secret body")
    await reply(client, other, mine["id"], "Stayer's answer stays.")
    theirs = await new_post(client, other, art.id, title="Stayer's post")
    c = await reply(client, leaver, theirs["id"], "Leaver's secret reply.")
    await reply(client, other, theirs["id"], "Answering the leaver.", parent=c["id"])
    assert (await vote(client, leaver, "post", theirs["id"], 1)).status_code == 200
    await client.put(f"{BASE}/posts/{theirs['id']}/reactions/helpful", headers=leaver, json={"on": True})
    await client.put(f"{BASE}/posts/{theirs['id']}/bookmark", headers=leaver, json={"on": True})
    await client.put(f"{API}/readers/Stayer/follow", headers=leaver, json={"notify": True})
    await client.put(f"{API}/readers/Leaver/follow", headers=other, json={"notify": True})

    r = await close(client, leaver, password="s3cretpass1")
    assert r.status_code == 204, r.text
    assert (await client.get(f"{API}/users/me", headers=leaver)).status_code == 401  # the old token is useless
    assert (await client.post(f"{API}/auth/login", json={"email": "leaver@example.org", "password": "s3cretpass1"})).status_code == 401

    after = (await client.get(f"{BASE}/posts/{theirs['id']}", headers=other)).json()
    assert after["score"] == 0 and after["reactions"]["helpful"] == 0 and after["comment_count"] == 1
    thread = (await comments(client, other, theirs["id"]))["items"]
    assert thread[0]["status"] == "deleted" and thread[0]["body"] is None and thread[0]["author"] is None
    assert thread[0]["replies"][0]["body"] == "Answering the leaver."
    gone = await client.get(f"{BASE}/posts/{mine['id']}", headers=other)
    assert gone.json()["status"] == "deleted" and "secret" not in gone.text
    assert (await comments(client, other, mine["id"]))["items"][0]["body"] == "Stayer's answer stays."
    assert (await client.get(f"{API}/readers/Leaver", headers=other)).status_code == 404

    session.expire_all()
    for model in (UserFollow, Reaction, Bookmark):
        assert (await session.execute(select(func.count()).select_from(model))).scalar_one() == 0
    assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 1
    assert (await session.execute(select(func.count()).select_from(RefreshToken))).scalar_one() == 1  # only the other reader's
    for model, column in ((DiscussionPost, DiscussionPost.body), (DiscussionComment, DiscussionComment.body)):
        assert not any("secret" in b for b in (await session.execute(select(column))).scalars())

    # the email and the display name are free again
    fresh = await register(client, "leaver@example.org")
    assert (await client.put(f"{API}/users/me/display-name", headers=fresh, json={"display_name": "Leaver"})).status_code == 200
    assert uuid.UUID(mine["id"])
    assert (await session.execute(select(func.count()).select_from(Article))).scalar_one() > 0
