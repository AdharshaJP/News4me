"""Story threads: follow an ongoing story and watch it develop.

Threads are shared (one set of developments for everyone); follows are per-user. Only threads that
have at least one follower are maintained. When the last follower leaves we simply stop updating the
thread but keep everything stored, so history is intact if someone follows it again.

Every development note comes from edition_copy.what_changed_for(), so it inherits the fact-safety
rules: schema validation, number grounding, and a publisher-text fallback.
"""
import asyncio
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.factory import get_embedder, get_llm
from app.core.config import get_settings
from app.core.logging import log_event
from app.models.activity import InteractionType
from app.models.article import Article
from app.models.base import as_utc
from app.models.thread import Thread, ThreadArticle, ThreadDevelopment, UserThreadFollow
from app.models.user import User
from app.news.dedup import title_similarity
from app.personalization.keyphrases import extract_keyphrases
from app.repositories import article_repo
from app.schemas.news import ArticleBrief
from app.schemas.threads import ThreadDetailOut, ThreadHeader, ThreadNote, ThreadSummaryOut, TimelineItem
from app.services import edition_copy, preference_service

logger = logging.getLogger(__name__)

FOLLOW_CONFIRMATION = "Added to your next edition."
LLM_TIMEOUT_SECONDS = 25


class ThreadError(Exception):
    def __init__(self, message: str, status: int = 404):
        super().__init__(message)
        self.message, self.status = message, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- membership

async def _members(db: AsyncSession, thread_id: uuid.UUID) -> list[Article]:
    rows = await db.execute(
        select(Article).join(ThreadArticle, ThreadArticle.article_id == Article.id)
        .where(ThreadArticle.thread_id == thread_id).order_by(Article.published_at.asc(), Article.id)
    )
    return list(rows.scalars())


async def _add_member(db: AsyncSession, thread: Thread, article: Article, similarity: float) -> bool:
    exists = (await db.execute(select(ThreadArticle.id).where(ThreadArticle.thread_id == thread.id, ThreadArticle.article_id == article.id))).first()
    if exists:
        return False
    count = (await db.execute(select(func.count()).select_from(ThreadArticle).where(ThreadArticle.thread_id == thread.id))).scalar_one()
    if count >= get_settings().thread_max_articles:
        return False
    # Two threads covering one story are tolerated for now (no merging yet), but we record it.
    others = (await db.execute(select(ThreadArticle.thread_id).where(ThreadArticle.article_id == article.id, ThreadArticle.thread_id != thread.id))).scalars().all()
    if others:
        log_event(logger, "thread_overlap", logging.WARNING, thread_id=str(thread.id), other_thread_ids=[str(o) for o in others], article_id=str(article.id))
    db.add(ThreadArticle(thread_id=thread.id, article_id=article.id, similarity=similarity))
    await db.flush()
    return True


async def _find_existing_thread(db: AsyncSession, article: Article, emb: list[float] | None, now: datetime) -> tuple[Thread, float] | None:
    own = (await db.execute(select(ThreadArticle.thread_id).where(ThreadArticle.article_id == article.id).order_by(ThreadArticle.added_at).limit(1))).scalar_one_or_none()
    if own:
        return await db.get(Thread, own), 1.0
    if emb is None:
        return None
    s, embedder = get_settings(), get_embedder()
    hits = await article_repo.nearest(db, emb, since=now - timedelta(days=s.article_max_age_days), limit=12, exclude_ids={article.id}, canonical_only=True)
    sims = {a.id: sim for a, sim in hits if sim >= embedder.story_similarity}
    if not sims:
        return None
    rows = (await db.execute(select(ThreadArticle.thread_id, ThreadArticle.article_id).where(ThreadArticle.article_id.in_(list(sims))))).all()
    if not rows:
        return None
    best_thread, best_sim = max(((tid, sims[aid]) for tid, aid in rows), key=lambda t: t[1])
    return await db.get(Thread, best_thread), best_sim


def thread_title(article: Article) -> str:
    phrases = extract_keyphrases([article.title], 1)
    title = phrases[0] if phrases else article.title
    return title[:120]


# ---------------------------------------------------------------- developments

def _change_dict(res: edition_copy.ChangeResult | None) -> dict | None:
    return asdict(res) if res else None


async def _make_development(db: AsyncSession, thread: Thread, prev: Article, cur: Article, use_llm: bool) -> ThreadDevelopment:
    pd, cd = edition_copy.article_dict(prev), edition_copy.article_dict(cur)
    if use_llm and not get_llm().is_mock:
        try:
            res = await asyncio.wait_for(edition_copy.what_changed_for(pd, cd), LLM_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            log_event(logger, "thread_development_timeout", logging.WARNING, thread_id=str(thread.id))
            res = edition_copy.extractive_change(pd, cd)
    else:
        res = edition_copy.extractive_change(pd, cd)
    dev = ThreadDevelopment(thread_id=thread.id, article_id=cur.id, previous_article_id=prev.id, has_change=res is not None, what_changed=_change_dict(res))
    db.add(dev)
    await db.flush()
    return dev


async def refresh_thread(db: AsyncSession, thread: Thread, now: datetime | None = None) -> int:
    """Pull in newly related articles and write missing development notes. Idempotent.
    Returns how many articles were added."""
    now, s, embedder = now or _now(), get_settings(), get_embedder()
    members = await _members(db, thread.id)
    if not members:
        return 0
    known = {m.id for m in members}
    embs = await article_repo.embeddings_for(db, [m.id for m in members])
    added = 0
    for anchor in members[-3:]:  # the most recent members define "the story now"
        emb = embs.get(anchor.id)
        if emb is None:
            continue
        hits = await article_repo.nearest(db, emb, since=now - timedelta(days=s.article_max_age_days), limit=10, exclude_ids=known, canonical_only=True)
        for cand, sim in hits:
            if sim < embedder.story_similarity or sim >= embedder.duplicate_similarity:
                continue  # unrelated, or just another outlet's copy of an article we have
            if any(title_similarity(cand.title, m.title) >= s.duplicate_title_threshold for m in members):
                continue
            if await _add_member(db, thread, cand, sim):
                known.add(cand.id)
                added += 1

    members = await _members(db, thread.id)
    have = {d for (d,) in (await db.execute(select(ThreadDevelopment.article_id).where(ThreadDevelopment.thread_id == thread.id))).all()}
    for i in range(1, len(members)):
        if members[i].id not in have:
            # Only the newest development gets the model; older back-fill is extractive (cheap, still grounded).
            await _make_development(db, thread, members[i - 1], members[i], use_llm=i == len(members) - 1)
    latest = max(as_utc(m.published_at) for m in members)
    if thread.last_development_at is None or as_utc(thread.last_development_at) != latest:
        thread.last_development_at = latest
    await db.flush()
    return added


# ---------------------------------------------------------------- follow / unfollow

async def _resolve_article(db: AsyncSession, article_id: uuid.UUID | None, query: str | None, now: datetime) -> Article:
    if article_id is not None:
        art = await db.get(Article, article_id)
        if art is None:
            raise ThreadError("Article not found")
    else:
        # Following is a commitment, so it needs stronger evidence than a search: exact words first,
        # then only a "same story"-strength semantic match (never a loose nearest neighbour).
        embedder, since = get_embedder(), now - timedelta(days=get_settings().article_max_age_days)
        hits = await article_repo.keyword_search(db, query or "", since=since, limit=1)
        art = hits[0][0] if hits else None
        if art is None:
            try:
                vec = await embedder.embed_one(query or "")
                near = await article_repo.nearest(db, vec, since=since, limit=3, canonical_only=True)
                art = next((a for a, sim in near if sim >= embedder.story_similarity), None)
            except Exception as exc:  # noqa: BLE001 - embedding outage: keyword match only
                log_event(logger, "thread_query_embedding_failed", logging.WARNING, error=type(exc).__name__)
        if art is None:
            raise ThreadError("We couldn't find a recent story matching that.")
    if art.duplicate_of_id:  # follow the story, not one outlet's copy of it
        art = await db.get(Article, art.duplicate_of_id) or art
    return art


async def follow(db: AsyncSession, user: User, *, article_id: uuid.UUID | None = None, query: str | None = None) -> tuple[ThreadSummaryOut, bool]:
    now = _now()
    article = await _resolve_article(db, article_id, query, now)
    emb = (await article_repo.embeddings_for(db, [article.id])).get(article.id)

    found = await _find_existing_thread(db, article, emb, now)
    if found:
        thread, sim = found
        await _add_member(db, thread, article, sim)
    else:
        thread = Thread(title=thread_title(article), seed_article_id=article.id, last_development_at=as_utc(article.published_at))
        db.add(thread)
        await db.flush()
        await _add_member(db, thread, article, 1.0)
        log_event(logger, "thread_created", thread_id=str(thread.id), seed_article_id=str(article.id))

    row = (await db.execute(select(UserThreadFollow).where(UserThreadFollow.user_id == user.id, UserThreadFollow.thread_id == thread.id))).scalar_one_or_none()
    newly = row is None
    if newly:
        db.add(UserThreadFollow(user_id=user.id, thread_id=thread.id))
        await db.flush()
        # Following is a positive signal like Save: same weight, per-action cap, 10-minute dedupe, fades with time.
        await preference_service.record_interaction(db, user, article, InteractionType.FOLLOW)
    # Catch up (also covers re-following a thread nobody had been maintaining).
    await refresh_thread(db, thread, now)
    log_event(logger, "thread_followed", user_id=str(user.id), thread_id=str(thread.id), newly=newly)
    return await _summary(db, user.id, thread.id), newly


async def unfollow(db: AsyncSession, user: User, thread_id: uuid.UUID) -> None:
    """No learning signal; the thread just stops getting priority. Stored history is kept."""
    row = (await db.execute(select(UserThreadFollow).where(UserThreadFollow.user_id == user.id, UserThreadFollow.thread_id == thread_id))).scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await db.flush()


async def followed_article_map(db: AsyncSession, user_id: uuid.UUID) -> dict[str, str]:
    """article_id -> thread_id for every article in a thread this user follows."""
    rows = await db.execute(
        select(ThreadArticle.article_id, ThreadArticle.thread_id)
        .join(UserThreadFollow, UserThreadFollow.thread_id == ThreadArticle.thread_id).where(UserThreadFollow.user_id == user_id)
    )
    return {str(a): str(t) for a, t in rows.all()}


async def thread_ref_for_article(db: AsyncSession, user_id: uuid.UUID, article_id: uuid.UUID) -> tuple[uuid.UUID, str] | None:
    row = (await db.execute(
        select(Thread.id, Thread.title).join(ThreadArticle, ThreadArticle.thread_id == Thread.id)
        .join(UserThreadFollow, UserThreadFollow.thread_id == Thread.id)
        .where(UserThreadFollow.user_id == user_id, ThreadArticle.article_id == article_id).limit(1)
    )).first()
    return (row[0], row[1]) if row else None


# ---------------------------------------------------------------- reading

def _note(d: dict | None) -> ThreadNote | None:
    if not d:
        return None
    return ThreadNote(yesterday=d.get("yesterday", ""), today=d.get("today", ""), new=d.get("new", ""),
                      still_unclear=d.get("still_unclear", ""), ai_generated=bool(d.get("ai_generated")))


def is_significant(article: Article) -> bool:
    s = get_settings()
    return article.coverage_count >= s.thread_min_coverage or article.source_priority >= s.thread_min_priority


async def _summary(db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> ThreadSummaryOut:
    thread = await db.get(Thread, thread_id)
    follow_row = (await db.execute(select(UserThreadFollow).where(UserThreadFollow.user_id == user_id, UserThreadFollow.thread_id == thread_id))).scalar_one()
    members = await _members(db, thread_id)
    latest = members[-1]
    devs = {d.article_id: d for d in (await db.execute(select(ThreadDevelopment).where(ThreadDevelopment.thread_id == thread_id))).scalars()}
    open_q: list[str] = []
    for m in reversed(members):
        d = devs.get(m.id)
        if d and d.has_change:
            q = (d.what_changed or {}).get("still_unclear", "")
            if q:
                open_q.append(q)
            break  # only the latest development's open question: older ones may be resolved
    baseline = as_utc(follow_row.last_viewed_at or follow_row.followed_at)
    added = (await db.execute(select(func.max(ThreadArticle.added_at)).where(ThreadArticle.thread_id == thread_id))).scalar_one()
    return ThreadSummaryOut(
        id=thread.id, title=thread.title, last_updated=as_utc(thread.last_development_at or latest.published_at), article_count=len(members),
        latest_article=ArticleBrief.model_validate(latest), open_questions=open_q,
        has_new=bool(added and as_utc(added) > baseline), followed_at=as_utc(follow_row.followed_at),
    )


async def list_followed(db: AsyncSession, user: User) -> list[ThreadSummaryOut]:
    ids = (await db.execute(
        select(UserThreadFollow.thread_id).join(Thread, Thread.id == UserThreadFollow.thread_id)
        .where(UserThreadFollow.user_id == user.id).order_by(Thread.last_development_at.desc())
    )).scalars().all()
    return [await _summary(db, user.id, tid) for tid in ids]


async def get_detail(db: AsyncSession, user: User, thread_id: uuid.UUID) -> ThreadDetailOut | None:
    """Only visible to followers, even though thread content is public news."""
    follow_row = (await db.execute(select(UserThreadFollow).where(UserThreadFollow.user_id == user.id, UserThreadFollow.thread_id == thread_id))).scalar_one_or_none()
    if follow_row is None:
        return None
    summary = await _summary(db, user.id, thread_id)
    members = await _members(db, thread_id)
    devs = {d.article_id: d for d in (await db.execute(select(ThreadDevelopment).where(ThreadDevelopment.thread_id == thread_id))).scalars()}
    added = {a: as_utc(t) for a, t in (await db.execute(select(ThreadArticle.article_id, ThreadArticle.added_at).where(ThreadArticle.thread_id == thread_id))).all()}
    baseline = as_utc(follow_row.last_viewed_at or follow_row.followed_at)

    timeline: list[TimelineItem] = []
    header: ThreadHeader | None = None
    for m in reversed(members):  # newest first
        d = devs.get(m.id)
        note = _note(d.what_changed) if d and d.has_change else None
        if header is None and note is not None:
            header = ThreadHeader(article=ArticleBrief.model_validate(m), note=note)
        timeline.append(TimelineItem(article=ArticleBrief.model_validate(m), note=note, significant=note is not None and is_significant(m),
                                     is_new=added.get(m.id, baseline) > baseline))
    follow_row.last_viewed_at = _now()
    await db.flush()
    return ThreadDetailOut(**summary.model_dump(), header=header, timeline=timeline)


# ---------------------------------------------------------------- edition feed

@dataclass
class ThreadUpdate:
    thread: Thread
    article: Article
    previous: Article
    change: edition_copy.ChangeResult


async def updates_for_user(db: AsyncSession, user_id: uuid.UUID, now: datetime, exclude_ids: set[uuid.UUID]) -> list[ThreadUpdate]:
    """Significant, fresh, unread developments in threads the user follows, most important first."""
    s = get_settings()
    since = now - timedelta(hours=s.thread_recent_hours)
    rows = (await db.execute(
        select(Thread, ThreadDevelopment, Article).join(UserThreadFollow, UserThreadFollow.thread_id == Thread.id)
        .join(ThreadDevelopment, ThreadDevelopment.thread_id == Thread.id).join(Article, Article.id == ThreadDevelopment.article_id)
        .where(UserThreadFollow.user_id == user_id, ThreadDevelopment.has_change.is_(True), Article.published_at >= since, Article.published_at <= now)
    )).all()
    picked: dict[uuid.UUID, tuple[Thread, ThreadDevelopment, Article]] = {}
    for thread, dev, art in rows:
        if art.id in exclude_ids or not is_significant(art):
            continue
        if art.id not in picked:  # the same article can sit in two followed threads; show it once
            picked[art.id] = (thread, dev, art)
    prevs = await article_repo.get_many(db, [d.previous_article_id for _, d, _ in picked.values()])
    out: list[ThreadUpdate] = []
    used_threads: set[uuid.UUID] = set()  # one update per thread per edition: the most important one
    for thread, dev, art in sorted(picked.values(), key=lambda t: (t[2].coverage_count, t[2].source_priority, as_utc(t[2].published_at)), reverse=True):
        prev = prevs.get(dev.previous_article_id)
        w = dev.what_changed or {}
        if prev is None or thread.id in used_threads:
            continue
        used_threads.add(thread.id)
        out.append(ThreadUpdate(thread, art, prev, edition_copy.ChangeResult(
            w.get("yesterday", ""), w.get("today", ""), w.get("new", ""), w.get("still_unclear", ""), bool(w.get("ai_generated")))))
    return out


async def followed_thread_ids() -> list[uuid.UUID]:
    """Used by the worker: only threads someone follows are maintained."""
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as db:
        return list((await db.execute(select(UserThreadFollow.thread_id).distinct())).scalars().all())
