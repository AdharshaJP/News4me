"""Keeps each discussion's trending and top scores up to date. The rules are in `trending_rules`.

Scores are stored on the post, so listing is a plain indexed query and paging stays stable. They are refreshed in two ways:
right after something happens to a discussion (a reply, reaction, save, vote, deletion), and by the worker every few minutes,
which also lets quiet discussions cool down.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select

from app.core.config import get_settings
from app.core.logging import log_event
from app.models.base import as_utc
from app.models.discussion import DiscussionComment, DiscussionPost, PostReport
from app.models.engagement import Bookmark, Reaction
from app.services import trending_rules as rules

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _visible(model):
    return and_(model.deleted_at.is_(None), model.hidden_at.is_(None), model.removed.is_(False))


async def compute_many(db, posts: list[DiscussionPost]) -> int:
    """Recompute the scores of these posts with a handful of grouped queries. Returns how many changed."""
    if not posts:
        return 0
    s = get_settings()
    now = _now()
    ids = [p.id for p in posts]
    authors = {p.id: p.author_id for p in posts}
    eng = {p.id: rules.Engagement() for p in posts}

    for pid, uid, n in (await db.execute(
        select(DiscussionComment.post_id, DiscussionComment.author_id, func.count()).where(DiscussionComment.post_id.in_(ids), _visible(DiscussionComment), DiscussionComment.author_id.is_not(None))
        .group_by(DiscussionComment.post_id, DiscussionComment.author_id))).all():
        if uid != authors[pid]:
            eng[pid].replies[uid] = n

    for pid, uid in (await db.execute(select(Reaction.post_id, Reaction.user_id).where(Reaction.post_id.in_(ids)))).all():
        if uid != authors[pid]:
            eng[pid].reactors.add(uid)
    for pid, uid in (await db.execute(
        select(DiscussionComment.post_id, Reaction.user_id).join(DiscussionComment, DiscussionComment.id == Reaction.comment_id).where(DiscussionComment.post_id.in_(ids), _visible(DiscussionComment)))).all():
        if uid != authors[pid]:
            eng[pid].reactors.add(uid)

    for pid, uid in (await db.execute(select(Bookmark.post_id, Bookmark.user_id).where(Bookmark.post_id.in_(ids)))).all():
        if uid != authors[pid]:
            eng[pid].savers.add(uid)

    for pid, n in (await db.execute(select(PostReport.post_id, func.count()).where(PostReport.post_id.in_(ids), PostReport.resolved_at.is_(None)).group_by(PostReport.post_id))).all():
        eng[pid].open_reports = n

    # votes: the post's own net votes plus its replies', never below zero, and never from the author's own account (authors can't vote on themselves)
    for p in posts:
        eng[p.id].net_up = max(0, p.up_count - p.down_count)
    for pid, net in (await db.execute(
        select(DiscussionComment.post_id, func.coalesce(func.sum(DiscussionComment.up_count - DiscussionComment.down_count), 0)).where(DiscussionComment.post_id.in_(ids), _visible(DiscussionComment)).group_by(DiscussionComment.post_id))).all():
        eng[pid].net_up = max(0, eng[pid].net_up + int(net))

    changed = 0
    for p in posts:
        if p.deleted_at is not None or p.hidden_at is not None or p.removed:
            top = trend = 0.0
        else:
            top = rules.top_score(eng[p.id], s.trend_min_readers)
            trend = rules.trend_score(eng[p.id], as_utc(p.last_activity_at or p.created_at), now, s.trend_half_life_hours, s.trend_min_readers)
        if (p.top_score, p.trend_score) != (top, trend):
            p.top_score, p.trend_score = top, trend
            changed += 1
    await db.flush()
    return changed


async def retrend(db, post_id: uuid.UUID) -> None:
    """Refresh one discussion right after something happened to it. A courtesy: it never blocks the reader's action."""
    try:
        async with db.begin_nested():
            post = await db.get(DiscussionPost, post_id)
            if post is not None:
                await compute_many(db, [post])
    except Exception as exc:  # noqa: BLE001
        log_event(logger, "retrend_failed", logging.WARNING, error=type(exc).__name__)


async def refresh_recent(db, days: int = 30) -> int:
    """Worker job: refresh every discussion that is recent or still carries a score, so quiet ones cool down."""
    cutoff = _now() - timedelta(days=days)
    posts = list((await db.execute(select(DiscussionPost).where(or_(DiscussionPost.created_at >= cutoff, DiscussionPost.last_activity_at >= cutoff, DiscussionPost.trend_score > 0, DiscussionPost.top_score > 0)))).scalars())
    changed = 0
    for i in range(0, len(posts), 100):
        changed += await compute_many(db, posts[i:i + 100])
    return changed
