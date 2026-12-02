"""Hybrid search: PostgreSQL full-text (keyword) + pgvector (semantic), fused with reciprocal rank fusion."""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProviderError
from app.ai.factory import get_embedder
from app.core.cache import get_cache, search_key
from app.core.logging import log_event
from app.models.article import Article
from app.repositories import article_repo
from app.schemas.news import ArticleBrief, ArticlePage

logger = logging.getLogger(__name__)
RRF_K = 60
FETCH = 100


def _rrf(*ranked_lists: list[Article]) -> list[Article]:
    scores: dict[uuid.UUID, float] = {}
    by_id: dict[uuid.UUID, Article] = {}
    for lst in ranked_lists:
        for rank, art in enumerate(lst):
            by_id[art.id] = art
            scores[art.id] = scores.get(art.id, 0.0) + 1.0 / (RRF_K + rank + 1)
    return [by_id[i] for i in sorted(scores, key=scores.get, reverse=True)]


async def search(
    db: AsyncSession, q: str, *, mode: str = "hybrid", page: int = 1, size: int = 12, days: int = 14, sort: str = "relevance",
    place: article_repo.Place = None,
) -> ArticlePage:
    q = q.strip()
    cache = get_cache()
    key = search_key(f"{q}|{days}|{sort}|{place or 'global'}", mode, page, size)
    if (hit := await cache.get_json(key)) is not None:
        return ArticlePage.model_validate(hit)

    since = datetime.now(timezone.utc) - timedelta(days=days)
    keyword: list[Article] = []
    semantic: list[Article] = []

    if mode in ("hybrid", "keyword"):
        keyword = [a for a, _ in await article_repo.keyword_search(db, q, since=since, limit=FETCH, place=place)]
    if mode in ("hybrid", "semantic"):
        try:
            emb = get_embedder()
            vec = await emb.embed_one(q)
            semantic = [a for a, sim in await article_repo.nearest(db, vec, since=since, limit=FETCH, canonical_only=True, place=place)
                        if sim >= emb.min_similarity]
        except AIProviderError as exc:  # degrade to keyword-only
            log_event(logger, "search_embedding_failed", logging.WARNING, error=str(exc))

    fused = _rrf(keyword, semantic)
    if sort == "recent":
        fused.sort(key=lambda a: a.published_at, reverse=True)
    start = (page - 1) * size
    window = fused[start : start + size + 1]
    result = ArticlePage(
        items=[ArticleBrief.model_validate(a) for a in window[:size]], page=page, page_size=size,
        has_more=len(window) > size, query=q, mode=mode,
    )
    await cache.set_json(key, result.model_dump(mode="json"), ttl=120)
    return result
