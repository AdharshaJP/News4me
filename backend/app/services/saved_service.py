"""Saved articles and reading history. Every query is scoped to the calling user."""
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import InteractionType, SavedArticle, UserInteraction
from app.models.article import Article
from app.models.user import User
from app.schemas.news import ArticleBrief, ArticlePage
from app.services import preference_service


async def save(db: AsyncSession, user: User, article: Article) -> bool:
    """Idempotent. Returns True if newly saved."""
    exists = (await db.execute(select(SavedArticle.id).where(SavedArticle.user_id == user.id, SavedArticle.article_id == article.id))).first()
    if exists:
        return False
    db.add(SavedArticle(user_id=user.id, article_id=article.id))
    await preference_service.record_interaction(db, user, article, InteractionType.SAVE)
    await db.flush()
    return True


async def unsave(db: AsyncSession, user: User, article_id: uuid.UUID) -> None:
    await db.execute(delete(SavedArticle).where(SavedArticle.user_id == user.id, SavedArticle.article_id == article_id))


async def saved_ids(db: AsyncSession, user: User) -> list[str]:
    rows = await db.execute(select(SavedArticle.article_id).where(SavedArticle.user_id == user.id))
    return [str(i) for (i,) in rows.all()]


async def list_saved(db: AsyncSession, user: User, q: str | None, page: int, size: int) -> ArticlePage:
    stmt = select(Article).join(SavedArticle, SavedArticle.article_id == Article.id).where(SavedArticle.user_id == user.id)
    if q and q.strip():
        for term in q.lower().split()[:6]:
            stmt = stmt.where(or_(func.lower(Article.title).contains(term), func.lower(func.coalesce(Article.description, "")).contains(term),
                                  func.lower(Article.source_name).contains(term)))
    rows = (await db.execute(stmt.order_by(SavedArticle.created_at.desc()).offset((page - 1) * size).limit(size + 1))).scalars().all()
    return ArticlePage(items=[ArticleBrief.model_validate(r) for r in rows[:size]], page=page, page_size=size, has_more=len(rows) > size, query=q)


async def history(db: AsyncSession, user: User, page: int, size: int) -> list[dict]:
    rows = (await db.execute(
        select(UserInteraction, Article).join(Article, Article.id == UserInteraction.article_id)
        .where(UserInteraction.user_id == user.id).order_by(UserInteraction.created_at.desc()).offset((page - 1) * size).limit(size)
    )).all()
    return [
        {"id": str(i.id), "interaction_type": i.interaction_type.value, "reading_duration": i.reading_duration,
         "created_at": i.created_at, "article": ArticleBrief.model_validate(a)}
        for i, a in rows
    ]
