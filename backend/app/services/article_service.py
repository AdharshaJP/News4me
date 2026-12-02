"""Article reads: detail page, browse listing, lazily generated summaries."""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProviderError
from app.ai.factory import get_llm
from app.ai.grounding import extractive_summary, numbers_grounded
from app.core.config import get_settings
from app.core.logging import log_event
from app.models.activity import InteractionType, SavedArticle, UserInteraction
from app.models.article import Article
from app.models.user import User
from app.prompts import summarize_article
from app.repositories import article_repo
from app.schemas.llm import SummaryLLM
from app.schemas.news import ArticleBrief, ArticleDetail, ArticlePage, OtherCoverage, ThreadRef
from app.services import explain, preference_service, thread_service

logger = logging.getLogger(__name__)


def source_text(a: Article) -> str:
    return f"{a.title} {a.description or ''} {a.content or ''}"


async def ensure_summary(db: AsyncSession, a: Article, sentences: int = 3) -> tuple[str, bool]:
    """Returns (summary, is_ai). AI summaries are generated once, validated, and persisted."""
    if a.ai_summary:
        return a.ai_summary, True
    fallback = extractive_summary(a.title, a.description, a.content, sentences)
    llm = get_llm()
    if llm.is_mock:
        return fallback, False
    try:
        sys_p, user_p = summarize_article.build({"id": str(a.id), "title": a.title, "description": a.description,
                                                 "content": a.content, "source_name": a.source_name,
                                                 "published_at": a.published_at.isoformat()}, sentences)
        data = SummaryLLM.model_validate(await asyncio.wait_for(llm.generate_json(sys_p, user_p, max_tokens=400), 20))
        if not numbers_grounded(data.summary, source_text(a)):
            log_event(logger, "summary_ungrounded", logging.WARNING, article_id=str(a.id))
            return fallback, False
        a.ai_summary = data.summary
        return data.summary, True
    except (AIProviderError, ValidationError, asyncio.TimeoutError) as exc:
        log_event(logger, "summary_failed", logging.WARNING, article_id=str(a.id), error=type(exc).__name__)
        return fallback, False


async def get_detail(db: AsyncSession, user: User, article_id: uuid.UUID) -> ArticleDetail | None:
    a = await db.get(Article, article_id)
    if a is None:
        return None
    now = datetime.now(timezone.utc)
    canonical_id = a.duplicate_of_id or a.id

    topics = (await article_repo.topics_for(db, [a.id])).get(a.id, {})
    prefs = await preference_service.effective_prefs(db, user.id, now)
    counts = await preference_service.recent_topic_counts(db, user.id)
    reasons = explain.build_reasons(topics, prefs, counts, a.published_at, a.coverage_count, now)

    summary, is_ai = await ensure_summary(db, a)

    cluster = (await db.execute(
        select(Article).where((Article.duplicate_of_id == canonical_id) | (Article.id == canonical_id), Article.id != a.id).limit(8)
    )).scalars().all()
    other_cov = [OtherCoverage(source_name=c.source_name, title=c.title, url=c.url) for c in cluster]
    cluster_ids = {c.id for c in cluster} | {a.id}

    related: list[ArticleBrief] = []
    emb = (await article_repo.embeddings_for(db, [a.id])).get(a.id)
    if emb:
        floor = _embedder_floor()
        hits = await article_repo.nearest(db, emb, since=now - timedelta(days=get_settings().article_max_age_days),
                                          limit=8, exclude_ids=cluster_ids, canonical_only=True)
        related = [ArticleBrief.model_validate(r) for r, sim in hits if sim >= floor][:4]

    saved = (await db.execute(select(SavedArticle.id).where(SavedArticle.user_id == user.id, SavedArticle.article_id == a.id))).first() is not None
    reaction = (await db.execute(
        select(UserInteraction.interaction_type).where(
            UserInteraction.user_id == user.id, UserInteraction.article_id == a.id,
            UserInteraction.interaction_type.in_([InteractionType.LIKE, InteractionType.DISLIKE]),
        ).order_by(UserInteraction.created_at.desc()).limit(1)
    )).scalar_one_or_none()

    ref = await thread_service.thread_ref_for_article(db, user.id, a.id)
    base = ArticleBrief.model_validate(a).model_dump()
    return ArticleDetail(
        **base, author=a.author, ai_summary=summary, summary_is_ai=is_ai, topics=list(topics), reasons=reasons,
        related=related, other_coverage=other_cov, is_saved=saved, reaction=reaction.value if reaction else None,
        thread=ThreadRef(id=ref[0], title=ref[1]) if ref else None,
    )


def _embedder_floor() -> float:
    from app.ai.factory import get_embedder

    return get_embedder().min_similarity


async def list_news(db: AsyncSession, *, category: str | None, page: int, size: int, place: article_repo.Place = None) -> ArticlePage:
    since = datetime.now(timezone.utc) - timedelta(days=get_settings().article_max_age_days)
    conds = [Article.duplicate_of_id.is_(None), Article.published_at >= since]
    if category:
        conds.append(func.lower(Article.category) == category.lower())
    if (cond := article_repo.about_place(place)) is not None:
        conds.append(cond)
    rows = (await db.execute(
        select(Article).where(*conds).order_by(Article.published_at.desc()).offset((page - 1) * size).limit(size + 1)
    )).scalars().all()
    return ArticlePage(items=[ArticleBrief.model_validate(r) for r in rows[:size]], page=page, page_size=size, has_more=len(rows) > size)
