"""User preferences: explicit interests + gradually-learned behaviour. All reads are user-scoped."""
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.activity import InteractionType, UserInteraction
from app.models.article import Article, ArticleTopic
from app.models.user import PreferenceSource, User, UserPreference
from app.news.topics import TOPICS
from app.personalization.keyphrases import extract_keyphrases
from app.personalization.learning import apply_interaction, effective_score

POSITIVE_KINDS = (InteractionType.OPEN, InteractionType.READ, InteractionType.LIKE, InteractionType.SAVE, InteractionType.SHARE, InteractionType.FOLLOW)
DEDUPE_WINDOW = timedelta(minutes=10)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class EffPref:
    topic: str
    score: float
    base: float
    delta: float
    source: str


async def effective_prefs(db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None) -> dict[str, EffPref]:
    now, s = now or utcnow(), get_settings()
    rows = (await db.execute(select(UserPreference).where(UserPreference.user_id == user_id))).scalars().all()
    out: dict[str, EffPref] = {}
    for r in rows:
        score = effective_score(r.preference_score, r.learned_delta, r.learned_updated_at, now, s)
        out[r.topic] = EffPref(r.topic, score, r.preference_score, r.learned_delta, r.source.value)
    return out


async def score_map(db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None) -> dict[str, float]:
    return {t: p.score for t, p in (await effective_prefs(db, user_id, now)).items() if p.score > 0.02}


async def set_explicit_topics(db: AsyncSession, user: User, topics: list[str], reading_budget: int | None, complete_onboarding: bool) -> None:
    """Replace the user's explicit interests. Learned-only topics are left alone unless re-selected."""
    s = get_settings()
    source = PreferenceSource.ONBOARDING if (complete_onboarding and not user.onboarded) else PreferenceSource.MANUAL
    rows = {r.topic: r for r in (await db.execute(select(UserPreference).where(UserPreference.user_id == user.id))).scalars()}
    for topic, row in rows.items():
        if topic not in topics and row.source in (PreferenceSource.ONBOARDING, PreferenceSource.MANUAL):
            await db.delete(row)
    for topic in topics:
        row = rows.get(topic)
        if row is None:
            db.add(UserPreference(user_id=user.id, topic=topic, preference_score=s.pref_onboarding_score, source=source))
        elif row.source == PreferenceSource.BEHAVIOR:  # promoting a learned topic to an explicit one
            row.source, row.preference_score = PreferenceSource.MANUAL, max(row.preference_score, s.pref_onboarding_score)
    if reading_budget:
        user.default_reading_budget = reading_budget
    if complete_onboarding:
        user.onboarded = True


async def add_topic(db: AsyncSession, user: User, topic: str) -> None:
    s = get_settings()
    row = (await db.execute(select(UserPreference).where(UserPreference.user_id == user.id, UserPreference.topic == topic))).scalar_one_or_none()
    if row is None:
        db.add(UserPreference(user_id=user.id, topic=topic, preference_score=s.pref_onboarding_score, source=PreferenceSource.MANUAL))
    else:
        row.source, row.preference_score = PreferenceSource.MANUAL, max(row.preference_score, s.pref_onboarding_score)
        row.learned_delta = max(row.learned_delta, 0.0)


async def remove_topic(db: AsyncSession, user: User, topic: str) -> None:
    await db.execute(delete(UserPreference).where(UserPreference.user_id == user.id, UserPreference.topic == topic))


async def reset_learned(db: AsyncSession, user: User) -> None:
    """Forget behaviour only: drop learned-only topics, zero out learned deltas on explicit ones."""
    await db.execute(delete(UserPreference).where(UserPreference.user_id == user.id, UserPreference.source == PreferenceSource.BEHAVIOR))
    rows = (await db.execute(select(UserPreference).where(UserPreference.user_id == user.id))).scalars().all()
    for r in rows:
        r.learned_delta, r.learned_updated_at = 0.0, None


async def record_interaction(
    db: AsyncSession, user: User, article: Article, kind: InteractionType, duration: int | None = None
) -> UserInteraction | None:
    """Store the interaction and nudge topic preferences. Returns None for ignored repeats."""
    now, s = utcnow(), get_settings()
    if kind in (InteractionType.OPEN, InteractionType.READ, InteractionType.SKIP, InteractionType.SAVE, InteractionType.SHARE, InteractionType.FOLLOW):
        dup = await db.execute(
            select(UserInteraction.id).where(
                UserInteraction.user_id == user.id, UserInteraction.article_id == article.id,
                UserInteraction.interaction_type == kind, UserInteraction.created_at >= now - DEDUPE_WINDOW,
            ).limit(1)
        )
        if dup.first():
            return None
    elif kind in (InteractionType.LIKE, InteractionType.DISLIKE):
        last = (await db.execute(
            select(UserInteraction.interaction_type).where(
                UserInteraction.user_id == user.id, UserInteraction.article_id == article.id,
                UserInteraction.interaction_type.in_([InteractionType.LIKE, InteractionType.DISLIKE]),
            ).order_by(UserInteraction.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        if last == kind:
            return None

    it = UserInteraction(user_id=user.id, article_id=article.id, interaction_type=kind, reading_duration=duration)
    db.add(it)

    topics = (await db.execute(select(ArticleTopic).where(ArticleTopic.article_id == article.id))).scalars().all()
    rows = {r.topic: r for r in (await db.execute(select(UserPreference).where(UserPreference.user_id == user.id))).scalars()}
    for t in topics:
        row = rows.get(t.topic)
        if row is None:
            row = UserPreference(user_id=user.id, topic=t.topic, preference_score=0.0, learned_delta=0.0, source=PreferenceSource.BEHAVIOR)
            db.add(row)
        row.learned_delta = apply_interaction(row.learned_delta or 0.0, row.learned_updated_at, now, kind, t.confidence, s)
        row.learned_updated_at = now
    await db.flush()
    return it


async def recent_interacted_articles(db: AsyncSession, user_id: uuid.UUID, days: int, kinds=POSITIVE_KINDS, limit: int = 40) -> list[tuple[Article, datetime]]:
    """Distinct articles the user engaged with, most recent first."""
    since = utcnow() - timedelta(days=days)
    rows = await db.execute(
        select(Article, func.max(UserInteraction.created_at).label("last"))
        .join(UserInteraction, UserInteraction.article_id == Article.id)
        .where(UserInteraction.user_id == user_id, UserInteraction.interaction_type.in_(kinds), UserInteraction.created_at >= since)
        .group_by(Article.id).order_by(func.max(UserInteraction.created_at).desc()).limit(limit)
    )
    return [(a, last) for a, last in rows.all()]


async def recent_topic_counts(db: AsyncSession, user_id: uuid.UUID, days: int = 14) -> Counter:
    since = utcnow() - timedelta(days=days)
    rows = await db.execute(
        select(ArticleTopic.topic, func.count(func.distinct(UserInteraction.article_id)))
        .join(UserInteraction, UserInteraction.article_id == ArticleTopic.article_id)
        .where(UserInteraction.user_id == user_id, UserInteraction.created_at >= since,
               UserInteraction.interaction_type.in_([InteractionType.READ, InteractionType.OPEN, InteractionType.LIKE, InteractionType.SAVE]))
        .group_by(ArticleTopic.topic)
    )
    return Counter({t: c for t, c in rows.all()})


async def recently_explored(db: AsyncSession, user_id: uuid.UUID, n: int = 8) -> list[str]:
    arts = await recent_interacted_articles(db, user_id, days=14, kinds=(InteractionType.READ, InteractionType.OPEN, InteractionType.LIKE, InteractionType.SAVE))
    return extract_keyphrases([a.title for a, _ in arts], n)


async def interaction_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    return (await db.execute(select(func.count()).select_from(UserInteraction).where(UserInteraction.user_id == user_id))).scalar_one()


def available_topics() -> list[str]:
    return list(TOPICS)
