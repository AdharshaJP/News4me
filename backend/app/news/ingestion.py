"""News ingestion: fetch -> normalise -> dedupe -> embed -> store -> topic-tag.

Failure isolation: one broken source (or an embedding outage) never aborts the run.
Articles stored without an embedding are picked up later by `embed_missing`.
"""
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProviderError, EmbeddingProvider
from app.ai.factory import get_embedder
from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.logging import log_event
from app.models.article import Article, ArticleCountry, ArticleEmbedding, ArticleTopic, NewsSource
from app.news import geo
from app.news.dedup import content_hash, is_same_story, normalize_text, normalize_url
from app.news.providers import RawArticle, get_provider
from app.news.sources import ensure_default_sources
from app.news.topics import classify
from app.repositories import article_repo

logger = logging.getLogger(__name__)


@dataclass
class IngestReport:
    sources_ok: int = 0
    sources_failed: int = 0
    fetched: int = 0
    stored: int = 0
    skipped_known: int = 0
    duplicates_linked: int = 0
    embedding_failures: int = 0
    errors: list[str] = field(default_factory=list)


def places_for(source: NewsSource | None) -> dict[tuple[str, str], str]:
    """(country, region) -> 'outlet'. Only a local outlet (national or regional) ties its stories to a place."""
    if source is None or source.scope not in ("national", "regional") or not geo.is_country(source.country):
        return {}
    places = {(str(source.country), ""): "outlet"}
    if source.scope == "regional" and geo.is_region(source.country, source.region):
        places[(str(source.country), str(source.region))] = "outlet"
    return places


def embedding_text(title: str, description: str | None, content: str | None = None) -> str:
    return f"{title}. {description or ''} {(content or '')[:600]}".strip()


async def _countries_of(db: AsyncSession, article_id) -> set[str]:
    return {c for (c,) in (await db.execute(select(ArticleCountry.country).where(ArticleCountry.article_id == article_id))).all()}


async def _same_country_or_global(db: AsyncSession, art: Article, canonical: Article) -> bool:
    """A local outlet's copy of a story stays its own story unless the original is from the same country.

    Otherwise a country filter would hide the local outlet's version behind a world-wire copy of the same event.
    """
    mine = await _countries_of(db, art.id)
    return not mine or bool(mine & await _countries_of(db, canonical.id))


async def _link_duplicate(db: AsyncSession, art: Article, vec: list[float]) -> bool:
    """If `art` reports an already-stored story, point it at the canonical article."""
    s, threshold = get_settings(), get_embedder().duplicate_similarity
    window = art.published_at - timedelta(days=3)
    for other, sim in await article_repo.nearest(db, vec, since=window, limit=6, exclude_ids={art.id}):
        if not is_same_story(art.title, other.title, sim, threshold, s.duplicate_title_threshold):
            continue
        canonical_id = other.duplicate_of_id or other.id
        canonical = other if other.duplicate_of_id is None else await db.get(Article, canonical_id)
        if canonical is None or canonical.id == art.id:
            continue
        if not await _same_country_or_global(db, art, canonical):
            continue
        if canonical.source_name != art.source_name:  # same outlet re-posting is not extra coverage
            canonical.coverage_count += 1
        art.duplicate_of_id = canonical.id
        return True
    return False


async def store_articles(
    db: AsyncSession, raws: list[RawArticle], source_priority: int, embedder: EmbeddingProvider, report: IngestReport,
    max_age_days: int | None = None, source: NewsSource | None = None,
) -> None:
    s = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days or s.article_max_age_days)
    prepared: list[tuple[RawArticle, str, str]] = []
    seen_urls: set[str] = set()
    for raw in raws:
        raw.title = normalize_text(raw.title)
        raw.description = normalize_text(raw.description or "") or None
        pub = raw.published_at if raw.published_at.tzinfo else raw.published_at.replace(tzinfo=timezone.utc)
        raw.published_at = min(pub, datetime.now(timezone.utc))  # never trust future dates
        if not raw.title or raw.published_at < cutoff:
            continue
        url = normalize_url(raw.url)
        if url in seen_urls:
            continue
        seen_urls.add(url)
        prepared.append((raw, url, content_hash(raw.title, raw.description)))
    report.fetched += len(prepared)
    if not prepared:
        return

    # Known URLs / content hashes are skipped *before* paying for embeddings.
    known = await db.execute(
        select(Article.url, Article.content_hash).where(
            Article.url.in_([u for _, u, _ in prepared]) | Article.content_hash.in_([h for _, _, h in prepared])
        )
    )
    known_urls, known_hashes = set(), set()
    for u, h in known.all():
        known_urls.add(u)
        known_hashes.add(h)
    if s.use_mock_news and known_urls:
        # The fictional demo wire is stamped relative to "now" on every run. Without this, articles stored days ago
        # would age out of the 5-day window and the demo would quietly go empty.
        by_url = {u: r.published_at for r, u, _ in prepared}
        for art in (await db.execute(select(Article).where(Article.url.in_(known_urls)))).scalars():
            if art.url in by_url:  # a hash match can belong to a different URL
                art.published_at = by_url[art.url]
    fresh = [(r, u, h) for r, u, h in prepared if u not in known_urls and h not in known_hashes]
    report.skipped_known += len(prepared) - len(fresh)
    if not fresh:
        return

    vectors: list[list[float]] | None
    try:
        vectors = await embedder.embed([embedding_text(r.title, r.description, r.content) for r, _, _ in fresh])
    except AIProviderError as exc:
        vectors = None
        report.embedding_failures += len(fresh)
        log_event(logger, "embedding_failed", logging.WARNING, count=len(fresh), error=str(exc))

    for i, (raw, url, chash) in enumerate(fresh):
        art = Article(
            title=raw.title[:600], description=raw.description, content=raw.content, url=url,
            source_name=raw.source_name[:160], source_url=raw.source_url, author=(raw.author or None),
            image_url=raw.image_url, category=raw.category, published_at=raw.published_at,
            content_hash=chash, source_priority=source_priority,
        )
        db.add(art)
        await db.flush()
        for topic, conf in classify(raw.title, raw.description, raw.category).items():
            db.add(ArticleTopic(article_id=art.id, topic=topic, confidence=conf))
        for (country, region), basis in places_for(source).items():
            db.add(ArticleCountry(article_id=art.id, country=country, region=region, basis=basis))
        if vectors is not None:
            db.add(ArticleEmbedding(article_id=art.id, embedding=vectors[i], embedding_model=embedder.model))
            await db.flush()
            if await _link_duplicate(db, art, vectors[i]):
                report.duplicates_linked += 1
        report.stored += 1
    await db.flush()


async def _fetch_all(sources: list[NewsSource]) -> list[asyncio.Task]:
    """Start downloading every feed, a few at a time. Each task gives (articles, None) or (None, the error)."""
    gate = asyncio.Semaphore(max(1, get_settings().ingest_fetch_concurrency))

    async def one(source):
        async with gate:
            try:
                return await get_provider(source).fetch(source), None
            except Exception as exc:  # noqa: BLE001 - reported below, per source
                return None, exc

    # plain copies: the downloads must not touch database objects while results are being saved
    return [asyncio.create_task(one(SimpleNamespace(url=s.url, name=s.name, kind=s.kind, category=s.category))) for s in sources]


async def ingest_all(db: AsyncSession, embedder: EmbeddingProvider | None = None) -> IngestReport:
    """Download feeds in parallel and save them one at a time, committing after each, so new stories are readable at once
    and one broken feed or a stopped worker never loses the others."""
    embedder = embedder or get_embedder()
    report = IngestReport()
    await ensure_default_sources(db)
    await db.commit()
    sources = list((await db.execute(select(NewsSource).where(NewsSource.enabled.is_(True)))).scalars())
    ids, names = [s.id for s in sources], [s.name for s in sources]
    for source_id, name, task in zip(ids, names, await _fetch_all(sources)):
        raws, error = await task
        try:
            if error is not None:
                raise error
            source = await db.get(NewsSource, source_id)
            await store_articles(db, raws, source.priority, embedder, report, source=source)
            source.last_fetched_at, source.last_error = datetime.now(timezone.utc), None
            await db.commit()
            report.sources_ok += 1
        except Exception as exc:  # noqa: BLE001 - a bad feed must not stop the others
            await db.rollback()
            source = await db.get(NewsSource, source_id)
            source.last_error = f"{type(exc).__name__}: {exc}"[:500]
            await db.commit()
            report.sources_failed += 1
            report.errors.append(f"{name}: {type(exc).__name__}")
            log_event(logger, "source_fetch_failed", logging.WARNING, source=name, error=type(exc).__name__)
    await get_cache().delete("news:popular")
    log_event(logger, "ingestion_complete", **{k: v for k, v in report.__dict__.items() if k != "errors"})
    return report


async def embed_missing(db: AsyncSession, embedder: EmbeddingProvider | None = None, batch: int = 100) -> int:
    """Backfill embeddings (and duplicate links) for articles stored while the embedder was down."""
    embedder = embedder or get_embedder()
    rows = await db.execute(
        select(Article).outerjoin(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .where(ArticleEmbedding.id.is_(None)).order_by(Article.published_at.desc()).limit(batch)
    )
    arts = list(rows.scalars())
    if not arts:
        return 0
    try:
        vecs = await embedder.embed([embedding_text(a.title, a.description, a.content) for a in arts])
    except AIProviderError as exc:
        log_event(logger, "embedding_backfill_failed", logging.WARNING, error=str(exc))
        return 0
    for art, vec in zip(arts, vecs):
        db.add(ArticleEmbedding(article_id=art.id, embedding=vec, embedding_model=embedder.model))
        await db.flush()
        await _link_duplicate(db, art, vec)
    await db.commit()
    return len(arts)



async def backfill_places(db: AsyncSession, batch: int = 2000) -> int:
    """Tag stories stored before country filters existed. Safe to run repeatedly; returns how many stories got a place."""
    sources = {s.name: s for s in (await db.execute(select(NewsSource))).scalars()}
    tagged_ids = select(ArticleCountry.article_id)
    arts = (await db.execute(
        select(Article).where(Article.id.not_in(tagged_ids)).order_by(Article.published_at.desc()).limit(batch)
    )).scalars().all()
    done = 0
    for art in arts:
        places = places_for(sources.get(art.source_name))
        for (country, region), basis in places.items():
            db.add(ArticleCountry(article_id=art.id, country=country, region=region, basis=basis))
        done += bool(places)
    await db.commit()
    return done
