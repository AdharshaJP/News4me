from sqlalchemy import select

from app.models.article import Article
from tests.conftest import find_article, onboard, register


def scores(body):
    return {i["topic"]: i["score"] for i in body["interests"]}


async def test_onboarding_sets_interests_and_marks_onboarded(client):
    h = await register(client)
    assert (await client.get("/api/preferences", headers=h)).json()["onboarded"] is False
    body = await onboard(client, h, ("AI", "India", "Science"), budget=5)
    assert set(scores(body)) == {"AI", "India", "Science"} and body["onboarded"] and body["reading_budget"] == 5
    assert {i["source"] for i in body["interests"]} == {"ONBOARDING"}


async def test_onboarding_requires_a_topic_and_valid_topics(client):
    h = await register(client)
    r = await client.put("/api/preferences", headers=h, json={"topics": [], "complete_onboarding": True})
    assert r.status_code == 422
    r = await client.put("/api/preferences", headers=h, json={"topics": ["Astrology"]})
    assert r.status_code == 422
    r = await client.put("/api/preferences", headers=h, json={"topics": ["AI"], "reading_budget": 7})
    assert r.status_code == 422


async def test_add_and_remove_interest(client):
    h = await register(client)
    await onboard(client, h, ("AI",))
    r = await client.post("/api/preferences/topics", headers=h, json={"topic": "gaming"})
    assert "Gaming" in scores(r.json())
    r = await client.delete("/api/preferences/topics/Gaming", headers=h)
    assert "Gaming" not in scores(r.json())
    assert (await client.delete("/api/preferences/topics/Nonsense", headers=h)).status_code == 422


async def test_replacing_explicit_interests_removes_unselected(client):
    h = await register(client)
    await onboard(client, h, ("AI", "Sports"))
    body = (await client.put("/api/preferences", headers=h, json={"topics": ["AI"]})).json()
    assert set(scores(body)) == {"AI"}


async def test_interactions_nudge_preferences_gradually(client, news, session):
    h = await register(client)
    await onboard(client, h, ("Technology",))
    art = await find_article(session, "Cloud providers expand data center")  # Technology + AI
    before = scores((await client.get("/api/preferences", headers=h)).json())
    r = await client.post("/api/interactions", headers=h, json={"article_id": str(art.id), "interaction_type": "LIKE"})
    assert r.status_code == 201 and r.json()["recorded"]
    after = scores((await client.get("/api/preferences", headers=h)).json())
    assert 0 < after["Technology"] - before["Technology"] <= 0.11  # one like is a small step
    assert "AI" in after and after["AI"] < 0.15  # a brand-new learned topic starts tiny
    sources = {i["topic"]: i["source"] for i in (await client.get("/api/preferences", headers=h)).json()["interests"]}
    assert sources["Technology"] == "ONBOARDING" and sources["AI"] == "BEHAVIOR"


async def test_repeated_identical_signals_are_ignored(client, news, session):
    h = await register(client)
    art = await find_article(session, "Cloud providers expand data center")
    body = {"article_id": str(art.id), "interaction_type": "OPEN"}
    assert (await client.post("/api/interactions", headers=h, json=body)).json()["recorded"] is True
    assert (await client.post("/api/interactions", headers=h, json=body)).json()["recorded"] is False


async def test_dislike_lowers_and_skip_signals(client, news, session):
    h = await register(client)
    await onboard(client, h, ("Sports",))
    art = await find_article(session, "cricket championship final")
    before = scores((await client.get("/api/preferences", headers=h)).json())["Sports"]
    await client.post("/api/interactions", headers=h, json={"article_id": str(art.id), "interaction_type": "DISLIKE"})
    after = scores((await client.get("/api/preferences", headers=h)).json())["Sports"]
    assert after < before and before - after <= 0.11


async def test_reset_learned_keeps_explicit_choices(client, news, session):
    h = await register(client)
    await onboard(client, h, ("Technology",))
    art = await find_article(session, "Cloud providers expand data center")
    for kind in ("LIKE", "SAVE"):
        await client.post("/api/interactions", headers=h, json={"article_id": str(art.id), "interaction_type": kind})
    learned = (await client.get("/api/personalization", headers=h)).json()
    assert "AI" in scores(learned) and scores(learned)["Technology"] > 0.7
    reset = (await client.post("/api/personalization/reset", headers=h)).json()
    assert set(scores(reset)) == {"Technology"} and scores(reset)["Technology"] == 0.7


async def test_personalization_profile_lists_recently_explored(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    await client.post("/api/interactions", headers=h, json={"article_id": str(art.id), "interaction_type": "READ", "reading_duration": 90})
    p = (await client.get("/api/personalization", headers=h)).json()
    assert p["interactions_count"] == 1 and any("Lumen" in x or "Atlas" in x for x in p["recently_explored"])


async def test_users_are_isolated(client, news, session):
    a = await register(client, "a@example.com")
    b = await register(client, "b@example.com")
    await onboard(client, a, ("AI",))
    art = await find_article(session, "unveils Atlas-2")
    await client.post("/api/interactions", headers=a, json={"article_id": str(art.id), "interaction_type": "LIKE"})
    await client.post(f"/api/saved/{art.id}", headers=a)
    pb = (await client.get("/api/personalization", headers=b)).json()
    assert pb["interests"] == [] and pb["interactions_count"] == 0
    assert (await client.get("/api/saved", headers=b)).json()["items"] == []
    assert (await client.get("/api/history", headers=b)).json() == []
    assert len((await client.get("/api/history", headers=a)).json()) >= 1


async def test_interaction_validation(client, news):
    h = await register(client)
    bad = await client.post("/api/interactions", headers=h, json={"article_id": "x", "interaction_type": "OPEN"})
    assert bad.status_code == 422
    missing = await client.post("/api/interactions", headers=h, json={"article_id": "00000000-0000-0000-0000-000000000000", "interaction_type": "OPEN"})
    assert missing.status_code == 404
    kind = await client.post("/api/interactions", headers=h, json={"article_id": "00000000-0000-0000-0000-000000000000", "interaction_type": "HACK"})
    assert kind.status_code == 422


async def test_saved_articles_lifecycle(client, news, session):
    h = await register(client)
    arts = (await session.execute(select(Article).limit(3))).scalars().all()
    for a in arts:
        assert (await client.post(f"/api/saved/{a.id}", headers=h)).status_code == 201
    again = await client.post(f"/api/saved/{arts[0].id}", headers=h)
    assert again.json()["newly_saved"] is False  # idempotent
    saved = (await client.get("/api/saved", headers=h)).json()["items"]
    assert len(saved) == 3
    detail = (await client.get(f"/api/news/{arts[0].id}", headers=h)).json()
    assert detail["is_saved"] is True
    word = arts[1].title.split()[0].lower()
    found = (await client.get("/api/saved", params={"q": word}, headers=h)).json()["items"]
    assert any(i["id"] == str(arts[1].id) for i in found)
    assert (await client.delete(f"/api/saved/{arts[0].id}", headers=h)).status_code == 204
    assert len((await client.get("/api/saved", headers=h)).json()["items"]) == 2
    assert (await client.get(f"/api/news/{arts[0].id}", headers=h)).json()["is_saved"] is False
    assert (await client.post("/api/saved/00000000-0000-0000-0000-000000000000", headers=h)).status_code == 404


async def test_appearance_defaults_saves_and_validates(client):
    h = await register(client)
    me = (await client.get("/api/users/me", headers=h)).json()
    assert me["appearance"] == {"theme": "classic", "layout": "broadsheet", "text_size": "medium"}
    r = await client.put("/api/users/me/appearance", headers=h, json={"theme": "evening", "layout": "magazine", "text_size": "large"})
    assert r.status_code == 200 and r.json()["appearance"]["theme"] == "evening"
    assert (await client.get("/api/users/me", headers=h)).json()["appearance"]["layout"] == "magazine"
    for bad in ({"theme": "neon"}, {"layout": "infinite-feed"}, {"text_size": "huge"}):
        assert (await client.put("/api/users/me/appearance", headers=h, json=bad)).status_code == 422
    other = await register(client, "other@example.com")  # per-user
    assert (await client.get("/api/users/me", headers=other)).json()["appearance"]["theme"] == "classic"
