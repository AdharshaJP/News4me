from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.config import get_settings
from app.models.article import Article, NewsSource
from sqlalchemy import func, select

from app.db.session import get_sessionmaker
from app.models.article import Article, ArticleEmbedding, ArticleTopic
from app.news.ingestion import embed_missing, ingest_all
from tests.conftest import find_article, register


async def test_ingestion_stores_embeds_and_tags(client, news, session):
    assert news.stored > 30 and news.sources_failed == 0
    n_articles = (await session.execute(select(func.count()).select_from(Article))).scalar_one()
    n_emb = (await session.execute(select(func.count()).select_from(ArticleEmbedding))).scalar_one()
    n_topics = (await session.execute(select(func.count()).select_from(ArticleTopic))).scalar_one()
    assert n_articles == n_emb == news.stored and n_topics >= n_articles


async def test_reingesting_is_idempotent(client, news, session):
    before = (await session.execute(select(func.count()).select_from(Article))).scalar_one()
    async with get_sessionmaker()() as db:
        again = await ingest_all(db)
    assert again.stored == 0 and again.skipped_known > 0
    assert (await session.execute(select(func.count()).select_from(Article))).scalar_one() == before


async def test_same_story_from_several_outlets_is_clustered(client, news, session):
    corridor = (await session.execute(select(Article).where(Article.title.contains("rade corridor")))).scalars().all()
    assert len(corridor) == 3
    canonical = [a for a in corridor if a.duplicate_of_id is None]
    assert len(canonical) == 1 and canonical[0].coverage_count == 3


async def test_distinct_stories_are_not_merged(client, news, session):
    old = await find_article(session, "unveils Atlas-2")
    new = await find_article(session, "opens Atlas-2 registration")
    assert old.duplicate_of_id is None and new.duplicate_of_id is None


async def test_embedding_outage_still_stores_articles_and_backfills(client, session, monkeypatch):
    from app.ai.base import AIProviderError
    from app.ai.factory import get_embedder

    emb = get_embedder()

    async def boom(texts):
        raise AIProviderError("down")

    monkeypatch.setattr(emb, "embed", boom)
    async with get_sessionmaker()() as db:
        report = await ingest_all(db, emb)
    assert report.stored > 0 and report.embedding_failures == report.stored
    monkeypatch.undo()
    async with get_sessionmaker()() as db:
        assert await embed_missing(db, get_embedder(), batch=500) == report.stored


async def test_one_failing_source_does_not_stop_the_others(client, monkeypatch):
    from app.news import ingestion

    real = ingestion.get_provider
    calls = {"n": 0}

    def flaky(source):
        calls["n"] += 1
        if calls["n"] == 1:
            class Bad:
                async def fetch(self, s):
                    raise RuntimeError("feed down")
            return Bad()
        return real(source)

    monkeypatch.setattr(ingestion, "get_provider", flaky)
    async with get_sessionmaker()() as db:
        report = await ingest_all(db)
    assert report.sources_failed == 1 and report.sources_ok >= 1 and report.stored > 0


async def test_browse_and_detail(client, news):
    h = await register(client)
    page = (await client.get("/api/news?page_size=5", headers=h)).json()
    assert len(page["items"]) == 5 and page["has_more"]
    assert all(a["url"].startswith("http") for a in page["items"])  # always link to the original
    detail = (await client.get(f"/api/news/{page['items'][0]['id']}", headers=h)).json()
    assert detail["url"] and detail["ai_summary"] and detail["reasons"]
    assert detail["summary_is_ai"] is False  # no LLM configured => extractive, honestly labelled
    assert (await client.get("/api/news/00000000-0000-0000-0000-000000000000", headers=h)).status_code == 404
    assert (await client.get("/api/news/not-a-uuid", headers=h)).status_code == 422


async def test_detail_shows_related_and_other_coverage(client, news, session):
    h = await register(client)
    canonical = (await session.execute(select(Article).where(Article.title.contains("rade corridor"), Article.duplicate_of_id.is_(None)))).scalar_one()
    d = (await client.get(f"/api/news/{canonical.id}", headers=h)).json()
    assert len(d["other_coverage"]) == 2 and d["coverage_count"] == 3
    lumen = await find_article(session, "unveils Atlas-2")
    d = (await client.get(f"/api/news/{lumen.id}", headers=h)).json()
    assert any("Atlas-2" in r["title"] or "Lumen" in r["title"] for r in d["related"])


async def test_search_keyword_semantic_hybrid(client, news):
    h = await register(client)
    for mode in ("keyword", "semantic", "hybrid"):
        r = await client.get("/api/news/search", params={"q": "AI agents", "mode": mode}, headers=h)
        assert r.status_code == 200
        titles = " ".join(a["title"] for a in r.json()["items"])
        assert "Atlas-2" in titles, (mode, titles)
    cricket = (await client.get("/api/news/search", params={"q": "cricket"}, headers=h)).json()
    assert cricket["items"] and "cricket" in cricket["items"][0]["title"].lower()


async def test_search_empty_results_and_validation(client, news):
    h = await register(client)
    r = await client.get("/api/news/search", params={"q": "zzzxqv", "mode": "keyword"}, headers=h)
    assert r.status_code == 200 and r.json()["items"] == []
    assert (await client.get("/api/news/search", params={"q": ""}, headers=h)).status_code == 422
    assert (await client.get("/api/news/search", params={"q": "ai", "mode": "bogus"}, headers=h)).status_code == 422


async def test_search_pagination_and_recent_sort(client, news):
    h = await register(client)
    p1 = (await client.get("/api/news/search", params={"q": "the", "mode": "keyword", "page_size": 3}, headers=h)).json()
    p2 = (await client.get("/api/news/search", params={"q": "the", "mode": "keyword", "page_size": 3, "page": 2}, headers=h)).json()
    assert len(p1["items"]) == 3 and p1["has_more"]
    assert not {a["id"] for a in p1["items"]} & {a["id"] for a in p2["items"]}
    recent = (await client.get("/api/news/search", params={"q": "the", "mode": "keyword", "sort": "recent", "page_size": 10}, headers=h)).json()
    dates = [a["published_at"] for a in recent["items"]]
    assert dates == sorted(dates, reverse=True)


async def test_search_hides_duplicate_copies(client, news):
    h = await register(client)
    items = (await client.get("/api/news/search", params={"q": "trade corridor", "mode": "hybrid"}, headers=h)).json()["items"]
    assert sum("rade corridor" in a["title"] for a in items) == 1


async def test_demo_wire_is_kept_fresh_so_the_demo_never_goes_stale(client, news, session):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    # simulate a demo database seeded long ago: every sample article is now older than the 5-day window
    await session.execute(update(Article).values(published_at=datetime.now(timezone.utc) - timedelta(days=30)))
    await session.commit()
    h = await register(client)
    assert (await client.get("/api/editions/today", headers=h)).json()["story_count"] == 0  # stale: nothing to print
    async with get_sessionmaker()() as db:
        again = await ingest_all(db)  # re-running the mock wire (or the seed) revives it
    assert again.stored == 0
    session.expire_all()
    newest = (await session.execute(select(func.max(Article.published_at)))).scalar_one()
    assert datetime.now(timezone.utc).replace(tzinfo=None) - newest.replace(tzinfo=None) < timedelta(days=1)
    assert (await client.post("/api/editions/generate", headers=h, json={"force": True})).json()["story_count"] > 0


# ------------------------------------------------------------------ continuous ingestion


async def test_feeds_download_in_parallel_and_a_broken_one_keeps_the_rest(session, monkeypatch):
    import asyncio

    from app.news import ingestion

    running = peak = 0

    class Provider:
        async def fetch(self, source):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            if source.name == broken:
                raise RuntimeError("feed is down")
            return [ingestion.RawArticle(title=f"A story from {source.name} about {source.name}", url=f"https://news.test/{abs(hash(source.name))}",
                                         source_name=source.name, published_at=datetime.now(timezone.utc))]

    await ingestion.ensure_default_sources(session)
    await session.commit()
    names = list((await session.execute(select(NewsSource.name))).scalars())
    broken = names[3]
    monkeypatch.setattr(ingestion, "get_provider", lambda source: Provider())
    report = await ingestion.ingest_all(session)
    assert 1 < peak <= get_settings().ingest_fetch_concurrency
    assert report.sources_failed == 1 and report.sources_ok == len(names) - 1
    await session.rollback()  # whatever is visible now was committed feed by feed
    assert (await session.execute(select(func.count()).select_from(Article))).scalar_one() == len(names) - 1
    bad = (await session.execute(select(NewsSource).where(NewsSource.name == broken))).scalar_one()
    assert "feed is down" in bad.last_error
