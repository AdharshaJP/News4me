import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.ai.factory import get_embedder
from app.db.session import get_sessionmaker
from app.models.activity import UserInteraction
from app.models.article import Article, ArticleTopic
from app.models.thread import Thread, ThreadArticle, ThreadDevelopment, UserThreadFollow
from app.models.user import User
from app.news.ingestion import IngestReport, store_articles
from app.news.providers import RawArticle
from app.workers import jobs
from tests.conftest import find_article, onboard, register


async def follow(client, h, article=None, query=None):
    body = {"article_id": str(article.id)} if article is not None else {"query": query}
    return await client.post("/api/threads/follow", headers=h, json=body)


def sections(ed):
    return {s["section"]: s["stories"] for s in ed["sections"]}


async def count(session, model, *where):
    return (await session.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


# ------------------------------------------------------------------ follow / timeline

async def test_follow_builds_a_timeline_with_grounded_notes(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    r = await follow(client, h, art)
    assert r.status_code == 201
    body = r.json()
    assert body["newly_followed"] is True and body["message"] == "Added to your next edition."
    assert body["thread"]["title"] == "Lumen Labs" and body["thread"]["article_count"] >= 3

    detail = (await client.get(f"/api/threads/{body['thread']['id']}", headers=h)).json()
    titles = [t["article"]["title"] for t in detail["timeline"]]
    assert any("teases" in t for t in titles) and any("unveils" in t for t in titles) and any("registration" in t for t in titles)
    dates = [t["article"]["published_at"] for t in detail["timeline"]]
    assert dates == sorted(dates, reverse=True)  # newest first
    assert detail["timeline"][-1]["note"] is None  # the first article has nothing before it
    header = detail["header"]
    assert header and header["note"]["yesterday"] and header["note"]["today"] and header["note"]["new"]
    assert header["note"]["ai_generated"] is False  # no LLM configured: publisher text, labelled honestly
    for item in detail["timeline"]:
        assert item["article"]["url"].startswith("http")  # attribution always available


async def test_follow_is_idempotent_and_confirms(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    first, second = (await follow(client, h, art)).json(), (await follow(client, h, art)).json()
    assert first["thread"]["id"] == second["thread"]["id"] and second["newly_followed"] is False
    assert await count(session, UserThreadFollow) == 1
    assert len((await client.get("/api/threads", headers=h)).json()) == 1


async def test_follow_by_phrase_from_recently_explored(client, news):
    h = await register(client)
    r = await follow(client, h, query="Lumen Labs")
    assert r.status_code == 201 and r.json()["thread"]["title"] == "Lumen Labs"


async def test_follow_by_phrase_with_no_match_is_a_friendly_404(client, news):
    h = await register(client)
    r = await follow(client, h, query="zzzxqv wwwyyy")
    assert r.status_code == 404 and "couldn't find" in r.json()["detail"]


async def test_follow_requires_exactly_one_of_article_or_query(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    assert (await client.post("/api/threads/follow", headers=h, json={})).status_code == 422
    both = await client.post("/api/threads/follow", headers=h, json={"article_id": str(art.id), "query": "Lumen"})
    assert both.status_code == 422
    missing = await client.post("/api/threads/follow", headers=h, json={"article_id": str(uuid.uuid4())})
    assert missing.status_code == 404


async def test_second_user_joins_the_same_shared_thread(client, news, session):
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    ta = (await follow(client, a, await find_article(session, "unveils Atlas-2"))).json()["thread"]
    tb = (await follow(client, b, await find_article(session, "opens Atlas-2 registration"))).json()["thread"]
    assert ta["id"] == tb["id"]
    assert await count(session, Thread) == 1 and await count(session, UserThreadFollow) == 2


async def test_following_a_duplicate_copy_follows_the_canonical_story(client, news, session):
    h = await register(client)
    copies = (await session.execute(select(Article).where(Article.title.contains("rade corridor")))).scalars().all()
    dup = next(a for a in copies if a.duplicate_of_id is not None)
    thread = (await follow(client, h, dup)).json()["thread"]
    assert thread["latest_article"]["id"] != str(dup.id) or dup.duplicate_of_id is None
    seed = await session.get(Thread, uuid.UUID(thread["id"]))
    assert seed.seed_article_id == dup.duplicate_of_id


# ------------------------------------------------------------------ access control & isolation

async def test_threads_require_login(client):
    for method, path in [("get", "/api/threads"), ("get", "/api/threads/article-ids"), ("post", "/api/threads/follow"),
                         ("get", f"/api/threads/{uuid.uuid4()}"), ("delete", f"/api/threads/{uuid.uuid4()}/follow")]:
        assert (await getattr(client, method)(path)).status_code == 401, path


async def test_only_followers_can_open_a_thread_and_lists_are_per_user(client, news, session):
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    tid = (await follow(client, a, await find_article(session, "unveils Atlas-2"))).json()["thread"]["id"]
    assert (await client.get(f"/api/threads/{tid}", headers=b)).status_code == 404
    assert (await client.get("/api/threads", headers=b)).json() == []
    assert (await client.get("/api/threads/article-ids", headers=b)).json() == {}
    assert (await client.get("/api/threads/article-ids", headers=a)).json() != {}
    assert (await client.get(f"/api/threads/{uuid.uuid4()}", headers=a)).status_code == 404


async def test_empty_state_for_a_new_reader(client):
    h = await register(client)
    assert (await client.get("/api/threads", headers=h)).json() == []
    assert (await client.get("/api/threads/article-ids", headers=h)).json() == {}


async def test_article_page_knows_which_thread_you_follow(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    assert (await client.get(f"/api/news/{art.id}", headers=h)).json()["thread"] is None
    await follow(client, h, art)
    d = (await client.get(f"/api/news/{art.id}", headers=h)).json()
    assert d["thread"]["title"] == "Lumen Labs"
    ids = (await client.get("/api/threads/article-ids", headers=h)).json()
    assert str(art.id) in ids and ids[str(art.id)] == d["thread"]["id"]


# ------------------------------------------------------------------ learning signal

async def test_following_is_a_save_weighted_signal_with_dedupe_and_no_unfollow_penalty(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    topics = {t.topic: t.confidence for t in (await session.execute(select(ArticleTopic).where(ArticleTopic.article_id == art.id))).scalars()}
    top, conf = max(topics.items(), key=lambda kv: kv[1])

    def score():
        return client.get("/api/preferences", headers=h)

    tid = (await follow(client, h, art)).json()["thread"]["id"]
    interests = {i["topic"]: i["score"] for i in (await score()).json()["interests"]}
    assert interests[top] == pytest.approx(0.08 * conf, abs=0.005)  # same weight as a Save, scaled by topic confidence

    after_follow = interests[top]
    await client.delete(f"/api/threads/{tid}/follow", headers=h)  # unfollow: no negative signal
    assert {i["topic"]: i["score"] for i in (await score()).json()["interests"]}[top] == pytest.approx(after_follow, abs=1e-6)

    await follow(client, h, art)  # refollow inside the 10-minute window: signal is de-duplicated
    history = (await client.get("/api/history", headers=h)).json()
    assert [i["interaction_type"] for i in history].count("FOLLOW") == 1
    assert {i["topic"]: i["score"] for i in (await score()).json()["interests"]}[top] == pytest.approx(after_follow, abs=1e-6)


async def test_follow_signal_respects_the_per_topic_cap(client, news, session):
    from app.core.config import get_settings

    h = await register(client)
    me = (await session.execute(select(User))).scalar_one()
    art = await find_article(session, "unveils Atlas-2")
    from app.models.activity import InteractionType
    from app.services import preference_service

    for _ in range(30):  # bypass the 10-minute window to prove the cap on its own
        await preference_service.record_interaction(session, me, art, InteractionType.FOLLOW)
        await session.execute(UserInteraction.__table__.delete())
    prefs = await preference_service.effective_prefs(session, me.id)
    assert max(p.delta for p in prefs.values()) <= get_settings().pref_learned_cap + 1e-9


# ------------------------------------------------------------------ last follower leaves / refollow

async def _add_late_article(session, title, desc, hours_ago=1):
    raw = RawArticle(title=title, description=desc, url=f"https://example.com/late/{uuid.uuid4().hex}", source_name="Harbor Wire",
                     published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago), category="technology")
    await store_articles(session, [raw], 8, get_embedder(), IngestReport())
    await session.commit()


LATE_TITLE = "European enterprise customers to get Atlas-2 AI agent next month"
LATE_DESC = ("Lumen Labs said its agent model will open for registration in Europe. "
             "Data residency terms are still being finalised.")


async def test_unfollowed_thread_keeps_history_stops_updating_and_catches_up_on_refollow(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    art_id = art.id
    tid = (await follow(client, h, art)).json()["thread"]["id"]
    members_before = await count(session, ThreadArticle, ThreadArticle.thread_id == uuid.UUID(tid))
    devs_before = await count(session, ThreadDevelopment)
    assert members_before >= 3 and devs_before >= 2

    assert (await client.delete(f"/api/threads/{tid}/follow", headers=h)).status_code == 204
    assert await count(session, UserThreadFollow) == 0
    assert await count(session, ThreadArticle, ThreadArticle.thread_id == uuid.UUID(tid)) == members_before  # history kept
    assert await count(session, ThreadDevelopment) == devs_before

    await _add_late_article(session, LATE_TITLE, LATE_DESC)
    assert await jobs.update_threads() == 0  # nobody follows it, so it is not maintained
    session.expire_all()
    assert await count(session, ThreadArticle, ThreadArticle.thread_id == uuid.UUID(tid)) == members_before

    again = (await client.post("/api/threads/follow", headers=h, json={"article_id": str(art_id)})).json()  # someone refollows later
    assert again["thread"]["id"] == tid and again["newly_followed"] is True
    assert again["thread"]["article_count"] == members_before + 1  # caught up on what was missed
    assert await count(session, Thread) == 1  # same thread, not a new one
    detail = (await client.get(f"/api/threads/{tid}", headers=h)).json()
    newest = detail["timeline"][0]
    assert newest["article"]["title"] == LATE_TITLE and newest["note"]["new"]
    assert any("teases" in t["article"]["title"] for t in detail["timeline"])  # old history still there


async def test_worker_job_extends_followed_threads_once(client, news, session):
    h = await register(client)
    tid = (await follow(client, h, await find_article(session, "unveils Atlas-2"))).json()["thread"]["id"]
    before = (await client.get(f"/api/threads/{tid}", headers=h)).json()["article_count"]
    await _add_late_article(session, LATE_TITLE, LATE_DESC)
    assert await jobs.update_threads() == 1
    assert await jobs.update_threads() == 0  # idempotent: nothing new, no duplicate developments
    session.expire_all()
    detail = (await client.get(f"/api/threads/{tid}", headers=h)).json()
    assert detail["article_count"] == before + 1
    assert await count(session, ThreadDevelopment, ThreadDevelopment.thread_id == uuid.UUID(tid)) == detail["article_count"] - 1
    assert detail["has_new"] is True
    again = (await client.get("/api/threads", headers=h)).json()  # viewing the thread marks it as seen
    assert again[0]["has_new"] is False


# ------------------------------------------------------------------ fact safety & failure paths

class FakeLLM:
    is_mock = False
    name = "fake"

    def __init__(self, new="Pricing and registration opened.", raises=False):
        self.new, self.raises = new, raises

    async def generate_json(self, system, user, *, max_tokens=2500):
        from app.ai.base import AIProviderError

        if self.raises:
            raise AIProviderError("down")
        return {"has_meaningful_change": True, "yesterday": "Lumen Labs announced Atlas-2.", "today": "Registration opened.",
                "new": self.new, "still_unclear": "Availability outside the United States."}


def use_llm(monkeypatch, llm):
    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: llm)
    monkeypatch.setattr("app.services.thread_service.get_llm", lambda: llm)


async def test_ai_development_notes_are_used_when_grounded(client, news, session, monkeypatch):
    use_llm(monkeypatch, FakeLLM())
    h = await register(client)
    t = (await follow(client, h, await find_article(session, "unveils Atlas-2"))).json()["thread"]
    assert t["open_questions"] == ["Availability outside the United States."]
    detail = (await client.get(f"/api/threads/{t['id']}", headers=h)).json()
    assert detail["header"]["note"]["ai_generated"] is True


async def test_invented_numbers_are_replaced_with_publisher_text(client, news, session, monkeypatch):
    use_llm(monkeypatch, FakeLLM(new="It cost 999 billion dollars."))
    h = await register(client)
    t = (await follow(client, h, await find_article(session, "unveils Atlas-2"))).json()["thread"]
    detail = (await client.get(f"/api/threads/{t['id']}", headers=h)).json()
    text = " ".join(str(v) for item in detail["timeline"] if item["note"] for v in item["note"].values())
    assert "999" not in text
    assert detail["header"]["note"]["ai_generated"] is False and detail["header"]["note"]["new"]


async def test_llm_outage_still_gives_a_thread(client, news, session, monkeypatch):
    use_llm(monkeypatch, FakeLLM(raises=True))
    h = await register(client)
    r = await follow(client, h, await find_article(session, "unveils Atlas-2"))
    assert r.status_code == 201 and r.json()["thread"]["article_count"] >= 3
    detail = (await client.get(f"/api/threads/{r.json()['thread']['id']}", headers=h)).json()
    assert detail["header"]["note"]["new"] and detail["header"]["note"]["ai_generated"] is False


async def test_article_without_an_embedding_becomes_a_single_story_thread(client, news, session):
    art = Article(title="Brand new story without vectors", description="Something happened today.", url="https://example.com/novec",
                  source_name="Harbor Wire", published_at=datetime.now(timezone.utc), content_hash="h" * 64)
    session.add(art)
    await session.commit()
    h = await register(client)
    r = await follow(client, h, art)
    assert r.status_code == 201
    t = r.json()["thread"]
    assert t["article_count"] == 1 and t["open_questions"] == []
    detail = (await client.get(f"/api/threads/{t['id']}", headers=h)).json()
    assert detail["header"] is None and len(detail["timeline"]) == 1  # honest: no developments yet


async def test_overlapping_threads_are_logged_not_merged(client, news, session, caplog):
    from app.services import thread_service

    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    tid = uuid.UUID((await follow(client, h, art)).json()["thread"]["id"])
    other_seed = await find_article(session, "Cloud providers expand")
    other = Thread(title="Other", seed_article_id=other_seed.id)
    session.add(other)
    await session.flush()
    with caplog.at_level(logging.WARNING):
        await thread_service._add_member(session, other, art, 0.5)
    assert any("thread_overlap" in r.getMessage() for r in caplog.records)
    assert await count(session, Thread) == 2 and tid != other.id  # logged, not merged


def test_significance_rule():
    from app.services.thread_service import is_significant

    a = Article(coverage_count=1, source_priority=5)
    assert not is_significant(a)
    assert is_significant(Article(coverage_count=2, source_priority=5))
    assert is_significant(Article(coverage_count=1, source_priority=7))


# ------------------------------------------------------------------ edition integration

async def test_followed_thread_update_appears_in_what_changed_with_a_plain_reason(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    await follow(client, h, await find_article(session, "unveils Atlas-2"))
    ed = (await client.get("/api/editions/today", headers=h)).json()
    changed = sections(ed).get("WHAT_CHANGED")
    assert changed, "a significant update to a followed thread should reach the edition"
    first = changed[0]
    assert first["what_changed"]["thread_title"] == "Lumen Labs" and first["what_changed"]["thread_id"]
    assert first["reasons"][0].startswith("You follow this story")
    assert first["what_changed"]["yesterday"] and first["what_changed"]["new"]
    assert not re.search(r"score|0\.\d", " ".join(first["reasons"]))  # plain language only


async def test_a_thread_contributes_at_most_one_update_per_edition(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"), budget=20)  # plenty of What Changed slots
    await follow(client, h, await find_article(session, "unveils Atlas-2"))
    ed = (await client.get("/api/editions/today", headers=h)).json()
    from_thread = [s for s in sections(ed).get("WHAT_CHANGED", []) if s["what_changed"]["thread_title"] == "Lumen Labs"]
    assert len(from_thread) == 1


async def test_followed_updates_outrank_inferred_follow_ups(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology", "Startups"), budget=5)  # only one What Changed slot
    rupay = await find_article(session, "Rupay Labs raises")
    await client.post("/api/interactions", headers=h, json={"article_id": str(rupay.id), "interaction_type": "READ"})
    baseline = sections((await client.get("/api/editions/today", headers=h)).json()).get("WHAT_CHANGED", [])
    assert baseline and baseline[0]["what_changed"]["thread_id"] is None  # inferred from reading
    await follow(client, h, await find_article(session, "unveils Atlas-2"))
    ed = (await client.post("/api/editions/generate", headers=h, json={"budget": 5, "force": True})).json()
    changed = sections(ed)["WHAT_CHANGED"]
    assert len(changed) == 1 and changed[0]["what_changed"]["thread_title"] == "Lumen Labs"


async def test_readers_without_follows_get_no_thread_reasons(client, news):
    h = await register(client)
    await onboard(client, h)
    ed = (await client.get("/api/editions/today", headers=h)).json()
    assert all(s["what_changed"]["thread_id"] is None for s in sum(sections(ed).values(), []) if s["what_changed"])


async def test_following_does_not_rebuild_todays_edition(client, news, session):
    h = await register(client)
    await onboard(client, h)
    before = (await client.get("/api/editions/today", headers=h)).json()
    await follow(client, h, await find_article(session, "unveils Atlas-2"))
    after = (await client.get("/api/editions/today", headers=h)).json()
    assert before["id"] == after["id"] and before["generated_at"] == after["generated_at"]  # picked up by the next edition / Reprint
    reprint = (await client.post("/api/editions/generate", headers=h, json={"force": True})).json()
    assert reprint["version"] == before["version"] + 1


async def test_already_read_update_is_not_pushed_again(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    await follow(client, h, await find_article(session, "unveils Atlas-2"))
    ed = (await client.get("/api/editions/today", headers=h)).json()
    shown = sections(ed)["WHAT_CHANGED"][0]["article"]["id"]
    await client.post("/api/interactions", headers=h, json={"article_id": shown, "interaction_type": "READ"})
    again = (await client.post("/api/editions/generate", headers=h, json={"force": True})).json()
    assert shown not in [s["article"]["id"] for sec in again["sections"] for s in sec["stories"]]
