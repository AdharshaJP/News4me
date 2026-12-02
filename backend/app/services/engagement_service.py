"""Reactions, bookmarks, followed discussions and @mentions on reader discussions.

Rules enforced here (the interface only mirrors them):
- a reader can give each reaction once to someone else's post or comment, never to their own, never to removed words
- bookmarks and followed discussions are private to their owner
- @mentions only ever name readers who chose a public display name; at most a few per post or reply
- a new reply tells each person at most once, by the most direct reason: you were mentioned, someone replied to you,
  or it is in a discussion you follow. Switching a category off, or following only "important" replies, quiets it.
- deleted, hidden or removed content never appears in a notification or a saved list
"""
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.models.article import Article
from app.models.discussion import DiscussionComment, DiscussionPost
from app.models.engagement import Bookmark, DiscussionFollow, Mention, Reaction
from app.models.social import Notification, UserFollow
from app.models.user import User
from app.schemas.engagement import ReactionOut, SavedItem, SavedPage
from app.services import discussion_rules as rules
from app.services import social_service, trending_service
from app.services.social_service import _dec, _enc, _open, _switched_off

logger = logging.getLogger(__name__)

MENTION, REPLY, THREAD = "mention", "reply", "thread_activity"


class EngagementError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _status(item) -> str:
    return rules.item_status(removed=item.removed, deleted_at=item.deleted_at, hidden_at=item.hidden_at)


async def _item(db: AsyncSession, kind: str, item_id: uuid.UUID):
    item = await db.get(DiscussionPost if kind == "post" else DiscussionComment, item_id)
    if item is None:
        raise EngagementError("We couldn't find that.", 404)
    return item


def _col(model, kind: str):
    return model.post_id if kind == "post" else model.comment_id


def _keys(kind: str, item_id: uuid.UUID) -> dict:
    return {"post_id": item_id} if kind == "post" else {"comment_id": item_id}


# ---------------------------------------------------------------- reading: everything a screen needs, in a few queries


@dataclass
class Extras:
    """Reactions, bookmarks, mentions and follow levels for a batch of posts and comments."""

    counts: dict = field(default_factory=dict)  # (kind, id) -> {reaction: n}
    mine: dict = field(default_factory=dict)  # (kind, id) -> [reactions I gave]
    marked: set = field(default_factory=set)  # {(kind, id)} I bookmarked
    mentions: dict = field(default_factory=dict)  # (kind, id) -> [display names]
    follows: dict = field(default_factory=dict)  # post_id -> level

    def reactions(self, kind: str, item_id) -> dict:
        got = self.counts.get((kind, item_id), {})
        return {r: got.get(r, 0) for r in rules.REACTIONS}

    def my(self, kind: str, item_id) -> list[str]:
        return sorted(self.mine.get((kind, item_id), []))


async def load_extras(db: AsyncSession, me: User, post_ids: list, comment_ids: list) -> Extras:
    ex = Extras()
    for kind, ids in (("post", post_ids), ("comment", comment_ids)):
        if not ids:
            continue
        rows = (await db.execute(select(_col(Reaction, kind), Reaction.kind, Reaction.user_id).where(_col(Reaction, kind).in_(ids)))).all()
        for item_id, r, uid in rows:
            ex.counts.setdefault((kind, item_id), {}).setdefault(r, 0)
            ex.counts[(kind, item_id)][r] += 1
            if uid == me.id:
                ex.mine.setdefault((kind, item_id), []).append(r)
        ex.marked |= {(kind, i) for i in (await db.execute(select(_col(Bookmark, kind)).where(Bookmark.user_id == me.id, _col(Bookmark, kind).in_(ids)))).scalars()}
        named = (await db.execute(
            select(_col(Mention, kind), User.display_name).join(User, User.id == Mention.user_id).where(_col(Mention, kind).in_(ids), User.display_name.is_not(None)))).all()
        for item_id, name in named:
            ex.mentions.setdefault((kind, item_id), []).append(name)
    if post_ids:
        ex.follows = dict((await db.execute(select(DiscussionFollow.post_id, DiscussionFollow.level).where(DiscussionFollow.user_id == me.id, DiscussionFollow.post_id.in_(post_ids)))).all())
    return ex


# ---------------------------------------------------------------- reactions


async def set_reaction(db: AsyncSession, me: User, kind: str, item_id: uuid.UUID, reaction: str, on: bool) -> ReactionOut:
    if reaction not in rules.REACTIONS:
        raise EngagementError("That isn't a reaction we have.", 422)
    item = await _item(db, kind, item_id)
    if item.author_id == me.id:
        raise EngagementError("You can't react to your own contribution.", 403)
    if _status(item) != "ok":
        raise EngagementError("This can no longer be reacted to.", 409)
    where = (Reaction.user_id == me.id, Reaction.kind == reaction, _col(Reaction, kind) == item_id)
    existing = (await db.execute(select(Reaction).where(*where))).scalar_one_or_none()
    if on and existing is None:
        try:
            async with db.begin_nested():
                db.add(Reaction(user_id=me.id, kind=reaction, **_keys(kind, item_id)))
                await db.flush()
        except IntegrityError:  # a double tap: the unique key already holds it
            pass
    elif not on and existing is not None:
        await db.delete(existing)
        await db.flush()
    await trending_service.retrend(db, item.id if kind == "post" else item.post_id)
    ex = await load_extras(db, me, [item_id] if kind == "post" else [], [item_id] if kind == "comment" else [])
    return ReactionOut(reactions=ex.reactions(kind, item_id), my_reactions=ex.my(kind, item_id))


# ---------------------------------------------------------------- bookmarks


async def set_bookmark(db: AsyncSession, me: User, kind: str, item_id: uuid.UUID, on: bool) -> bool:
    item = await _item(db, kind, item_id)
    if on and _status(item) != "ok":
        raise EngagementError("This can no longer be saved.", 409)
    existing = (await db.execute(select(Bookmark).where(Bookmark.user_id == me.id, _col(Bookmark, kind) == item_id))).scalar_one_or_none()
    if on and existing is None:
        try:
            async with db.begin_nested():
                db.add(Bookmark(user_id=me.id, **_keys(kind, item_id)))
                await db.flush()
        except IntegrityError:
            pass
    elif not on and existing is not None:
        await db.delete(existing)
        await db.flush()
    await trending_service.retrend(db, item.id if kind == "post" else item.post_id)
    return on


async def list_bookmarks(db: AsyncSession, me: User, cursor: str | None, limit: int | None) -> SavedPage:
    size = max(1, min(limit or get_settings().people_page_size, 50))
    comment = aliased(DiscussionComment)
    stmt = (
        select(Bookmark, DiscussionPost, comment, Article.title)
        .outerjoin(comment, comment.id == Bookmark.comment_id)
        .join(DiscussionPost, DiscussionPost.id == func.coalesce(Bookmark.post_id, comment.post_id))
        .join(Article, Article.id == DiscussionPost.article_id)
        .where(Bookmark.user_id == me.id, _open(DiscussionPost), or_(Bookmark.comment_id.is_(None), and_(comment.deleted_at.is_(None), comment.hidden_at.is_(None), comment.removed.is_(False))))
    )
    if cursor:
        try:
            ts, cid = _dec(cursor)
        except social_service.SocialError as exc:
            raise EngagementError(exc.message, 400)
        stmt = stmt.where(or_(Bookmark.created_at < ts, and_(Bookmark.created_at == ts, Bookmark.id < cid)))
    rows = (await db.execute(stmt.order_by(Bookmark.created_at.desc(), Bookmark.id.desc()).limit(size + 1))).all()
    more = len(rows) > size
    rows = rows[:size]
    author_ids = {(c.author_id if c is not None else p.author_id) for _, p, c, _ in rows}
    names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_([a for a in author_ids if a])))).all()) if author_ids else {}
    items = []
    for b, post, c, story in rows:
        text = (c.body if c is not None else post.body)
        who = c.author_id if c is not None else post.author_id
        items.append(SavedItem(
            id=b.id, kind="comment" if c is not None else "post", post_id=post.id, comment_id=c.id if c is not None else None, post_title=post.title, story_title=story,
            text=" ".join(text.split())[:200], author=names.get(who), created_at=b.created_at,
            link=f"/app/discussion/{post.id}" + (f"?comment={c.id}" if c is not None else "")))
    return SavedPage(items=items, next_cursor=_enc(rows[-1][0].created_at, rows[-1][0].id) if more and rows else None)


# ---------------------------------------------------------------- following one discussion


async def set_discussion_follow(db: AsyncSession, me: User, post_id: uuid.UUID, level: str | None) -> str | None:
    post = await db.get(DiscussionPost, post_id)
    if post is None:
        raise EngagementError("Post not found.", 404)
    existing = (await db.execute(select(DiscussionFollow).where(DiscussionFollow.user_id == me.id, DiscussionFollow.post_id == post_id))).scalar_one_or_none()
    if level is None:
        if existing is not None:
            await db.delete(existing)
            await db.flush()
        return None
    if _status(post) != "ok":
        raise EngagementError("This discussion is no longer open.", 409)
    if existing is None:
        have = (await db.execute(select(func.count()).select_from(DiscussionFollow).where(DiscussionFollow.user_id == me.id))).scalar_one()
        if have >= get_settings().max_followed_discussions:
            raise EngagementError("You're following a lot of discussions. Unfollow a few before adding more.", 409)
        try:
            async with db.begin_nested():
                db.add(DiscussionFollow(user_id=me.id, post_id=post_id, level=level))
                await db.flush()
        except IntegrityError:
            existing = (await db.execute(select(DiscussionFollow).where(DiscussionFollow.user_id == me.id, DiscussionFollow.post_id == post_id))).scalar_one()
            existing.level = level
    else:
        existing.level = level
    await db.flush()
    return level


# ---------------------------------------------------------------- mentions


async def sync_mentions(db: AsyncSession, author: User, text: str, *, post: DiscussionPost | None = None, comment: DiscussionComment | None = None) -> set[uuid.UUID]:
    """Record who `text` names. Returns the readers named for the first time (so an edit never notifies twice)."""
    kind, item_id = ("post", post.id) if post is not None else ("comment", comment.id)
    options = rules.mention_candidates(text)
    wanted: dict[uuid.UUID, str] = {}
    if options:
        keys = {k for opts in options for k in opts}
        found = {key: uid for key, uid in (await db.execute(select(User.display_name_key, User.id).where(User.display_name_key.in_(keys)))).all()}
        for opts in options:
            hit = next((found[k] for k in opts if k in found), None)  # longest real name wins
            if hit and hit != author.id and len(wanted) < rules.MAX_MENTIONS:
                wanted[hit] = ""
    have = set((await db.execute(select(Mention.user_id).where(_col(Mention, kind) == item_id))).scalars())
    stale = have - set(wanted)
    if stale:
        await db.execute(delete(Mention).where(_col(Mention, kind) == item_id, Mention.user_id.in_(stale)))
    fresh = set(wanted) - have
    for uid in fresh:
        db.add(Mention(user_id=uid, **_keys(kind, item_id)))
    if fresh or stale:
        await db.flush()
    return fresh


# ---------------------------------------------------------------- notifications for replies, mentions and followed discussions


async def _existing_keys(db: AsyncSession, user_ids: set, key: str) -> set:
    if not user_ids:
        return set()
    return set((await db.execute(select(Notification.user_id).where(Notification.dedupe_key == key, Notification.user_id.in_(user_ids)))).scalars())


async def notify_activity(db: AsyncSession, actor: User, post: DiscussionPost, comment: DiscussionComment | None, mentioned: set[uuid.UUID], *, mentions_only: bool = False) -> int:
    """Tell people about a new reply or a new @mention. Each person hears once per event, by the most direct reason."""
    if not actor.display_name:
        return 0
    s = get_settings()
    now = _now()
    key = f"act:{comment.id}" if comment is not None else f"act:post:{post.id}"
    reasons: dict[uuid.UUID, str] = {}

    # most direct first, so a later reason never overwrites an earlier one
    for uid in mentioned:
        reasons.setdefault(uid, MENTION)
    if comment is not None and not mentions_only:  # an edit only tells the newly named; it never re-sends reply news
        target = post.author_id
        if comment.parent_id:
            parent = await db.get(DiscussionComment, comment.parent_id)
            target = parent.author_id if parent else None
        if target:
            reasons.setdefault(target, REPLY)
        followers = (await db.execute(select(DiscussionFollow.user_id, DiscussionFollow.level).where(DiscussionFollow.post_id == post.id))).all()
        if followers:
            i_follow_actor = set((await db.execute(select(UserFollow.follower_id).where(UserFollow.followee_id == actor.id, UserFollow.follower_id.in_([u for u, _ in followers])))).scalars())
            for uid, level in followers:
                if level == "all" or uid in reasons or uid in i_follow_actor:  # "important": replies to me, mentions of me, or people I follow
                    reasons.setdefault(uid, THREAD)
    reasons.pop(actor.id, None)
    if not reasons:
        return 0

    # a reader already told about this same contribution by a person they follow doesn't hear it twice
    if comment is None or comment.parent_id is None:
        for uid in await _existing_keys(db, set(reasons), f"{social_service.FOLLOW_POST}:{post.id}:{comment.id if comment is not None else ''}"):
            reasons.pop(uid, None)
    for uid in await _existing_keys(db, set(reasons), key):
        reasons.pop(uid, None)
    for kind in (MENTION, REPLY, THREAD):
        off = await _switched_off(db, kind, {u for u, r in reasons.items() if r == kind})
        for uid in off:
            reasons.pop(uid, None)
    if not reasons:
        return 0

    # no spam: a person can only cause so many direct pings for one reader per hour, and a busy thread so many for each follower
    hour = now - timedelta(hours=1)
    direct = {u for u, r in reasons.items() if r in (MENTION, REPLY)}
    if direct:
        recent = dict((await db.execute(select(Notification.user_id, func.count()).where(
            Notification.actor_id == actor.id, Notification.kind.in_((MENTION, REPLY)), Notification.created_at >= hour, Notification.user_id.in_(direct)).group_by(Notification.user_id))).all())
        for uid in direct:
            if recent.get(uid, 0) >= s.notify_direct_per_hour:
                reasons.pop(uid, None)
    thread = {u for u, r in reasons.items() if r == THREAD}
    if thread:
        recent = dict((await db.execute(select(Notification.user_id, func.count()).where(
            Notification.post_id == post.id, Notification.kind == THREAD, Notification.created_at >= hour, Notification.user_id.in_(thread)).group_by(Notification.user_id))).all())
        for uid in thread:
            if recent.get(uid, 0) >= s.notify_thread_per_hour:
                reasons.pop(uid, None)

    for uid, kind in reasons.items():
        db.add(Notification(user_id=uid, kind=kind, actor_id=actor.id, post_id=post.id, comment_id=comment.id if comment is not None else None, dedupe_key=key, created_at=now))
    await db.flush()
    return len(reasons)
