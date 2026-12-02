"""Closing an account: everything that is the reader's goes; other people's conversations stay readable.

- Their words in discussions are erased (the empty row keeps replies from others in place) and are no longer tied to anyone.
- Their votes are removed and the affected totals recounted.
- Everything else that belongs to them (preferences, reading history, saved stories, editions, followed stories, follows in both
  directions, notifications, reactions, bookmarks, mentions, reports, sign-in tokens) is removed with the account row.
"""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import log_event
from app.models.base import as_utc
from app.models.discussion import CommentVote, DiscussionComment, DiscussionPost, PostVote
from app.models.engagement import Mention
from app.models.user import User
from app.services import discussion_rules as rules
from app.services import discussion_service

logger = logging.getLogger(__name__)


async def _withdraw_votes(db: AsyncSession, user_id: uuid.UUID) -> set[uuid.UUID]:
    """Remove their votes and recount what they had voted on. Returns the discussions touched."""
    touched: set[uuid.UUID] = set()
    for model, vote, fk in ((DiscussionPost, PostVote, PostVote.post_id), (DiscussionComment, CommentVote, CommentVote.comment_id)):
        ids = list((await db.execute(select(fk).where(vote.user_id == user_id))).scalars())
        if not ids:
            continue
        await db.execute(delete(vote).where(vote.user_id == user_id))
        for item in (await db.execute(select(model).where(model.id.in_(ids)))).scalars():
            tally = dict((await db.execute(select(vote.value, func.count()).where(fk == item.id).group_by(vote.value))).all())
            item.up_count, item.down_count = tally.get(1, 0), tally.get(-1, 0)
            item.score = item.up_count - item.down_count
            item.relevance = rules.hot(item.score, as_utc(item.created_at))
            touched.add(item.id if model is DiscussionPost else item.post_id)
    await db.flush()
    return touched


async def erase_account(db: AsyncSession, user: User) -> None:
    uid = user.id
    now = datetime.now(timezone.utc)
    P, C = DiscussionPost, DiscussionComment
    touched = await _withdraw_votes(db, uid)
    my_posts = set((await db.execute(select(P.id).where(P.author_id == uid))).scalars())
    my_comments = list((await db.execute(select(C.id, C.post_id).where(C.author_id == uid))).all())
    touched |= my_posts | {post_id for _, post_id in my_comments}

    if my_posts or my_comments:  # names their words had mentioned are no longer linked to anything
        await db.execute(delete(Mention).where(or_(Mention.post_id.in_(my_posts), Mention.comment_id.in_([c for c, _ in my_comments]))))
    await db.execute(update(C).where(C.author_id == uid).values(body="", deleted_at=func.coalesce(C.deleted_at, now), edited_at=None, author_id=None))
    await db.execute(update(P).where(P.author_id == uid).values(title="", body="", deleted_at=func.coalesce(P.deleted_at, now), edited_at=None, author_id=None))
    await db.flush()

    await db.execute(delete(User).where(User.id == uid))  # the database removes everything else that belongs to them
    db.expire_all()
    for post_id in touched:
        await discussion_service.refresh_activity(db, post_id)
    log_event(logger, "account_deleted", user_id=str(uid))
