"""Country and region filters: how stories are tied to places, and that the paper, news and search respect them."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.ai.factory import get_embedder
from app.models.article import Article, ArticleCountry, NewsSource
from app.news import geo
from app.news.ingestion import IngestReport, backfill_places, places_for, store_articles
from app.news.providers import RawArticle
from app.news.sources import DEFAULT_SOURCES
from tests.conftest import onboard, register


def src(**kw) -> NewsSource:
    return NewsSource(name=kw.pop("name", "Test Wire"), url=kw.pop("url", "http://x/rss"), **kw)


# ------------------------------------------------------------------ pure: which stories are a country's

def test_scope_round_trips_and_ignores_garbage():
    assert geo.scope_of(None) == "" and geo.scope_of("XX") == ""
    assert geo.scope_of("IN") == "IN" and geo.scope_of("IN", "tamil-nadu") == "IN:tamil-nadu"
    assert geo.scope_of("IN", "narnia") == "IN" and geo.scope_of("US", "tamil-nadu") == "US"
    assert geo.split_scope("IN:kerala") == ("IN", "kerala") and geo.split_scope("") == (None, None)


def test_only_local_outlets_make_a_story_a_countrys():
    assert places_for(None) == {}
    assert places_for(src(scope="global", country=None)) == {}
    assert places_for(src(scope="national", country="IN")) == {("IN", ""): "outlet"}
    assert places_for(src(scope="regional", country="IN", region="kerala")) == {("IN", ""): "outlet", ("IN", "kerala"): "outlet"}
    # a world-wire outlet based in a country is not local news, and a place named in a headline never counts
    assert places_for(src(scope="mixed", country="IN")) == {}
    assert places_for(src(scope="regional", country="IN", region="atlantis")) == {("IN", ""): "outlet"}


def test_default_sources_are_well_formed():
    urls = [s[1] for s in DEFAULT_SOURCES]
    assert len(urls) == len(set(urls)) and len(urls) >= 60
    local = {s[5] for s in DEFAULT_SOURCES if s[7] in ("national", "regional")}
    assert local == set(geo.COUNTRIES)  # every country on offer has at least one local outlet
    for name, _, kind, _, priority, country, region, scope in DEFAULT_SOURCES:
        assert kind == "rss" and 1 <= priority <= 10 and scope in ("global", "national", "regional", "mixed"), name
        assert (country is None) == (scope == "global"), name
        assert (region is None) == (scope != "regional"), name
        if region:
            assert geo.is_region(country, region), name


# ------------------------------------------------------------------ ingestion

BODY = "Officials said the new metro line will open to passengers next month after a final safety review of the tracks."


def raw(title, url, name, minutes=0, body=BODY):
    return RawArticle(title=title, url=url, source_name=name, published_at=datetime.now(timezone.utc) - timedelta(minutes=minutes), description=body)


async def stories(session):
    return {a.source_name: a for a in (await session.execute(select(Article))).scalars()}


async def test_a_local_outlets_story_is_tagged_and_never_hidden_under_a_world_wire_copy(session):
    wire = src(name="World Wire", url="http://w/rss", scope="global")
    local = src(name="Chennai Daily", url="http://c/rss", scope="regional", country="IN", region="tamil-nadu")
    session.add_all([wire, local])
    await session.flush()
    report = IngestReport()
    await store_articles(session, [raw("Metro line opens after safety review", "http://w/1", "World Wire")], 5, get_embedder(), report, source=wire)
    await store_articles(session, [raw("Metro line opens after final safety review", "http://c/1", "Chennai Daily", 5, BODY.replace("next month", "next month, officials said"))],
                         5, get_embedder(), report, source=local)
    arts = await stories(session)
    assert report.duplicates_linked == 0 and arts["Chennai Daily"].duplicate_of_id is None  # same event, but the local copy stays visible
    places = {(c, r, b) for c, r, b in (await session.execute(
        select(ArticleCountry.country, ArticleCountry.region, ArticleCountry.basis).where(ArticleCountry.article_id == arts["Chennai Daily"].id))).all()}
    assert places == {("IN", "", "outlet"), ("IN", "tamil-nadu", "outlet")}
    assert not (await session.execute(select(ArticleCountry).where(ArticleCountry.article_id == arts["World Wire"].id))).first()


async def test_outlets_of_the_same_country_are_still_grouped_and_a_world_copy_folds_under_a_local_one(session):
    a = src(name="Delhi Post", url="http://a/rss", scope="national", country="IN")
    b = src(name="Mumbai Mail", url="http://b/rss", scope="national", country="IN")
    wire = src(name="World Wire", url="http://w/rss", scope="global")
    session.add_all([a, b, wire])
    await session.flush()
    report = IngestReport()
    await store_articles(session, [raw("Metro line opens after safety review", "http://a/1", "Delhi Post")], 5, get_embedder(), report, source=a)
    await store_articles(session, [raw("Metro line opens after final safety review", "http://b/1", "Mumbai Mail", 3, BODY.replace("next month", "next month, officials said"))], 5, get_embedder(), report, source=b)
    await store_articles(session, [raw("Metro line opens following safety review", "http://w/1", "World Wire", 6, BODY.replace("next month", "next month, according to officials"))], 5, get_embedder(), report, source=wire)
    arts = await stories(session)
    assert arts["Mumbai Mail"].duplicate_of_id == arts["Delhi Post"].id and arts["World Wire"].duplicate_of_id == arts["Delhi Post"].id
    assert report.duplicates_linked == 2


async def test_backfill_tags_old_stories_by_their_outlet_once(session):
    session.add(src(name="Chennai Daily", url="http://c/rss", scope="regional", country="IN", region="tamil-nadu"))
    now = datetime.now(timezone.utc)
    session.add(Article(title="Bridge reopens", url="http://old/1", source_name="Chennai Daily", published_at=now, content_hash="h1"))
    session.add(Article(title="Kolkata bridge reopens", url="http://old/2", source_name="Old Wire", published_at=now, content_hash="h2"))  # names a place, but not a local outlet
    await session.commit()
    assert await backfill_places(session) == 1
    rows = (await session.execute(select(ArticleCountry.country, ArticleCountry.region))).all()
    assert sorted(rows) == [("IN", ""), ("IN", "tamil-nadu")]


# ------------------------------------------------------------------ API

async def tag(session, titles_places: dict[str, list[tuple[str, str]]]):
    for title, places in titles_places.items():
        art = (await session.execute(select(Article).where(Article.title == title))).scalar_one()
        for country, region in places:
            session.add(ArticleCountry(article_id=art.id, country=country, region=region, basis="mentioned"))
    await session.commit()


async def canonical_titles(session, n=6) -> list[str]:
    rows = (await session.execute(select(Article.title).where(Article.duplicate_of_id.is_(None)).order_by(Article.published_at.desc()).limit(n))).scalars()
    return list(rows)


async def test_country_choices_and_setting_one(client):
    h = await register(client)
    names = {c["code"]: c for c in (await client.get("/api/geo/countries", headers=h)).json()}
    assert set(names) == set(geo.COUNTRIES) and any(r["slug"] == "tamil-nadu" for r in names["IN"]["regions"])
    assert (await client.get("/api/users/me", headers=h)).json()["country"] is None  # Global by default

    r = await client.put("/api/users/me/country", headers=h, json={"country": "in", "region": "Tamil-Nadu"})
    assert r.status_code == 200 and (r.json()["country"], r.json()["region"]) == ("IN", "tamil-nadu")
    r = await client.put("/api/users/me/country", headers=h, json={"country": "US", "region": "tamil-nadu"})
    assert r.status_code == 422
    assert (await client.put("/api/users/me/country", headers=h, json={"country": "ZZ"})).status_code == 422
    r = await client.put("/api/users/me/country", headers=h, json={"country": None})
    assert r.json()["country"] is None and r.json()["region"] is None
    assert (await client.get("/api/geo/countries")).status_code == 401


async def test_news_and_search_follow_the_country(client, news, session):
    h = await register(client)
    a, b, c = (await canonical_titles(session, 3))
    await tag(session, {a: [("NG", ""), ("IN", ""), ("IN", "kerala")], b: [("NG", "")], c: [("ZA", "")]})

    everything = (await client.get("/api/news?page_size=50", headers=h)).json()["items"]
    assert len(everything) > 3
    only_in = {i["title"] for i in (await client.get("/api/news?country=NG&page_size=50", headers=h)).json()["items"]}
    assert only_in == {a, b}
    assert {i["title"] for i in (await client.get("/api/news?country=IN&region=kerala", headers=h)).json()["items"]} == {a}
    assert {i["title"] for i in (await client.get("/api/news?country=IN&page_size=50", headers=h)).json()["items"]} == {a}  # no story is a country's just for naming it
    assert (await client.get("/api/news?country=NG&region=lagos", headers=h)).status_code == 422  # regions exist for India only
    assert (await client.get("/api/news?country=GLOBAL&page_size=50", headers=h)).json()["items"] == everything
    assert (await client.get("/api/news?country=ZZ", headers=h)).status_code == 422

    await client.put("/api/users/me/country", headers=h, json={"country": "NG"})  # the saved choice is the default
    assert {i["title"] for i in (await client.get("/api/news?page_size=50", headers=h)).json()["items"]} == {a, b}
    word = a.split()[0]
    hits = (await client.get(f"/api/news/search?q={word}&mode=keyword", headers=h)).json()["items"]
    assert hits and {i["title"] for i in hits} <= {a, b}
    wide = (await client.get(f"/api/news/search?q={word}&mode=keyword&country=GLOBAL", headers=h)).json()["items"]
    assert len(wide) >= len(hits)


async def test_the_paper_is_built_for_the_chosen_country_and_rebuilt_when_it_changes(client, news, session):
    h = await register(client)
    await onboard(client, h)
    first = (await client.get("/api/editions/today", headers=h)).json()
    assert first["scope"] == "" and first["story_count"] > 3

    titles = await canonical_titles(session, 4)
    await tag(session, {t: [("NG", "")] for t in titles})
    await client.put("/api/users/me/country", headers=h, json={"country": "NG"})
    india = (await client.get("/api/editions/today", headers=h)).json()
    got = {s["article"]["title"] for sec in india["sections"] for s in sec["stories"]}
    assert india["scope"] == "NG" and got and got <= set(titles)
    assert india["version"] == first["version"] + 1  # rebuilt, not reused
    assert "shorter" in (india["notice"] or "") and "Nigeria" in india["notice"]  # thin pool: said plainly, never padded

    again = (await client.get("/api/editions/today", headers=h)).json()
    assert again["id"] == india["id"]  # opening it again does not rebuild it

    await client.put("/api/users/me/country", headers=h, json={"country": None})
    back = (await client.get("/api/editions/today", headers=h)).json()
    assert back["scope"] == "" and back["story_count"] > india["story_count"]


async def test_a_country_with_no_stories_gets_a_calm_notice_not_a_blank_page(client, news):
    h = await register(client)
    await onboard(client, h)
    await client.put("/api/users/me/country", headers=h, json={"country": "JP"})
    r = (await client.get("/api/editions/today", headers=h)).json()
    assert r["story_count"] == 0 and "Japan" in r["notice"] and "Global" in r["notice"]


async def test_each_readers_country_is_their_own(client, news, session):
    h1, h2 = await register(client, "a@example.com", "A"), await register(client, "b@example.com", "B")
    await client.put("/api/users/me/country", headers=h1, json={"country": "JP"})
    assert (await client.get("/api/users/me", headers=h2)).json()["country"] is None


async def test_a_followed_thread_update_from_elsewhere_stays_out_of_a_country_paper(client, news, session):
    """Following a story is a global choice; a country paper is that country's own news only."""
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    art = (await session.execute(select(Article).where(Article.title.contains("unveils Atlas-2")))).scalars().first()
    assert (await client.post("/api/threads/follow", headers=h, json={"article_id": str(art.id)})).status_code in (200, 201)
    sections = lambda ed: {s["section"] for s in ed["sections"]}  # noqa: E731
    assert "WHAT_CHANGED" in sections((await client.get("/api/editions/today", headers=h)).json())

    await client.put("/api/users/me/country", headers=h, json={"country": "NG"})
    paper = (await client.get("/api/editions/today", headers=h)).json()
    assert "WHAT_CHANGED" not in sections(paper) and paper["story_count"] == 0
