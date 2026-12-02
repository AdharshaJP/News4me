"""Article persistence and retrieval. The only module that knows about pgvector SQL vs the SQLite fallback."""
import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy import Float, String, Text, and_, bindparam, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import cosine
from app.core.config import get_settings
from app.db.types import _PGVector, to_pg_literal
from app.models.article import Article, ArticleCountry, ArticleEmbedding, ArticleTopic


Place = tuple[str, str] | None  # (country, region) -- region '' = the whole country; None = Global (no filter)


def about_place(place: Place):
    """SQL condition: the story is about this country (or state/city). None for Global."""
    if place is None:
        return None
    country, region = place
    return Article.id.in_(select(ArticleCountry.article_id).where(ArticleCountry.country == country, ArticleCountry.region == region))


def _is_pg(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def _pg_vec(vec: list[float]):
    return cast(cast(bindparam("q", value=to_pg_literal(vec), type_=String), Text), _PGVector(get_settings().embedding_dim))


async def nearest(
    db: AsyncSession,
    vec: list[float],
    *,
    since: datetime | None = None,
    limit: int = 50,
    exclude_ids: set[uuid.UUID] | None = None,
    canonical_only: bool = False,
    place: Place = None,
) -> list[tuple[Article, float]]:
    """Top-k articles by cosine similarity to `vec` (similarity in [-1, 1], higher = closer)."""
    conds = []
    if since is not None:
        conds.append(Article.published_at >= since)
    if exclude_ids:
        conds.append(Article.id.not_in(exclude_ids))
    if canonical_only:
        conds.append(Article.duplicate_of_id.is_(None))
    if (cond := about_place(place)) is not None:
        conds.append(cond)

    if _is_pg(db):
        dist = ArticleEmbedding.embedding.op("<=>", return_type=Float)(_pg_vec(vec))
        stmt = (
            select(Article, (1 - dist).label("sim"))
            .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
            .where(*conds)
            .order_by(dist)
            .limit(limit)
        )
        return [(a, float(sim)) for a, sim in (await db.execute(stmt)).all()]

    stmt = (
        select(Article, ArticleEmbedding.embedding)
        .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .where(*conds)
        .order_by(Article.published_at.desc())
        .limit(2000)
    )
    scored = [(a, cosine(vec, emb)) for a, emb in (await db.execute(stmt)).all()]
    scored.sort(key=lambda t: t[1], reverse=True)
    return scored[:limit]


async def keyword_search(
    db: AsyncSession, query: str, *, since: datetime | None = None, limit: int = 50, place: Place = None
) -> list[tuple[Article, float]]:
    conds = [Article.duplicate_of_id.is_(None)]
    if (cond := about_place(place)) is not None:
        conds.append(cond)
    if since is not None:
        conds.append(Article.published_at >= since)
    if _is_pg(db):
        doc = func.to_tsvector("english", Article.title + " " + func.coalesce(Article.description, ""))
        tsq = func.websearch_to_tsquery("english", query)
        rank = func.ts_rank_cd(doc, tsq)
        stmt = select(Article, rank.label("rank")).where(doc.op("@@")(tsq), *conds).order_by(rank.desc()).limit(limit)
        return [(a, float(r)) for a, r in (await db.execute(stmt)).all()]
    terms = [t for t in query.lower().split() if t][:6]
    if not terms:
        return []
    like = [or_(func.lower(Article.title).contains(t), func.lower(func.coalesce(Article.description, "")).contains(t)) for t in terms]
    stmt = select(Article).where(and_(*like), *conds).order_by(Article.published_at.desc()).limit(limit)
    arts = (await db.execute(stmt)).scalars().all()
    return [(a, 1.0 / (i + 1)) for i, a in enumerate(arts)]


async def topics_for(db: AsyncSession, article_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, float]]:
    out: dict[uuid.UUID, dict[str, float]] = defaultdict(dict)
    if not article_ids:
        return out
    rows = await db.execute(select(ArticleTopic).where(ArticleTopic.article_id.in_(article_ids)))
    for t in rows.scalars():
        out[t.article_id][t.topic] = t.confidence
    return out


async def embeddings_for(db: AsyncSession, article_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[float]]:
    if not article_ids:
        return {}
    rows = await db.execute(
        select(ArticleEmbedding.article_id, ArticleEmbedding.embedding).where(ArticleEmbedding.article_id.in_(article_ids))
    )
    return {aid: emb for aid, emb in rows.all()}


async def get_many(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Article]:
    if not ids:
        return {}
    rows = await db.execute(select(Article).where(Article.id.in_(ids)))
    return {a.id: a for a in rows.scalars()}
