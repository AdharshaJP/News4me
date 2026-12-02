"""Reader profiles, following other readers, and the notifications that follow from it.

Rules enforced here (the interface only mirrors them):
- only readers who chose a public display name can follow or be followed; the name is the only identity shown
- you cannot follow yourself, and one follow exists per pair (also enforced by the database)
- each followed person has their own notification switch; unfollowing removes it
- a person's activity reaches a follower only if that follower follows them, has that person's switch on and has that
  category on; replies, votes and other small things never notify, and one person cannot cause more than a few
  notifications for one reader per hour
- deleted, hidden or removed content never appears in a notification
"""
import hashlib
import logging
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.logging import log_event
from app.models.article import Article
from app.models.base import as_utc
from app.models.discussion import DiscussionComment, DiscussionPost
from app.models.social import Notification, NotificationPreference, UserFollow
from app.models.user import User
from app.schemas.social import (
    AvatarOut,
    FollowState,
    Mutual,
    NotificationCategory,
    NotificationOut,
    NotificationPage,
    ProfileActivity,
    ProfileOut,
    ReaderCard,
    ReaderPage,
)
from app.services import discussion_rules as rules
from app.services.discussion_rules import RuleError

logger = logging.getLogger(__name__)

AVATAR_COLORS = ("ink", "vermilion", "forest", "plum", "ochre", "slate")
BIO_MAX = 160
FOLLOW_POST = "follow_post"

# kind -> (label, description, on by default).
CATEGORIES: dict[str, tuple[str, str, bool]] = {
    FOLLOW_POST: ("New discussions from people you follow", "When someone you follow, with their bell on, starts a discussion or adds a top-level contribution. Votes and reactions never notify.", True),
    "mention": ("Mentions", "When someone names you with @ in a post or a reply.", True),
    "reply": ("Replies to you", "When someone replies to your post or your comment.", True),
    "thread_activity": ("Discussions you follow", "New replies in discussions you follow, at the level you chose for each one.", True),
}


class SocialError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def name_key(name: str) -> str:
    """The same case-folded key display names are made unique by."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFC", " ".join((name or "").split()))).casefold()


def avatar_of(user: User) -> AvatarOut:
    name = user.display_name or "?"
    color = user.avatar_color if user.avatar_color in AVATAR_COLORS else AVATAR_COLORS[int(hashlib.sha1(name_key(name).encode()).hexdigest()[:6], 16) % len(AVATAR_COLORS)]
    return AvatarOut(initial=name[:1].upper(), color=color)


def _open(model):
    """SQL condition: a post or comment that is still public."""
    return and_(model.deleted_at.is_(None), model.hidden_at.is_(None), model.removed.is_(False))


def _require_name(user: User) -> None:
    if not user.display_name:
        raise SocialError("Choose a display name first. It's the only name other readers will see.", 409)


async def _reader(db: AsyncSession, name: str) -> User:
    key = name_key(name)
    user = (await db.execute(select(User).where(User.display_name_key == key))).scalar_one_or_none() if key else None
    if user is None:
        raise SocialError("We couldn't find a reader with that name.", 404)
    return user


# ---------------------------------------------------------------- pages (cursor = created time + id, newest first)


def _enc(ts: datetime, item_id: uuid.UUID) -> str:
    return rules.encode_cursor("people", [as_utc(ts).isoformat(), str(item_id)])


def _dec(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        values = rules.decode_cursor(cursor, "people")
        return datetime.fromisoformat(values[0]), uuid.UUID(values[1])
    except (RuleError, ValueError, TypeError, IndexError):
        raise SocialError("That page link is no longer valid. Reload the page.")


def _limit(limit: int | None, default: int) -> int:
    return max(1, min(limit or default, 50))


# ---------------------------------------------------------------- profiles


async def _count(db: AsyncSession, stmt) -> int:
    return (await db.execute(stmt)).scalar_one()


async def _recent_activity(db: AsyncSession, target: User) -> list[ProfileActivity]:
    posts = (await db.execute(
        select(DiscussionPost, Article.title).join(Article, Article.id == DiscussionPost.article_id)
        .where(DiscussionPost.author_id == target.id, _open(DiscussionPost)).order_by(DiscussionPost.created_at.desc()).limit(5))).all()
    top = (await db.execute(
        select(DiscussionComment, DiscussionPost.title, Article.title)
        .join(DiscussionPost, DiscussionPost.id == DiscussionComment.post_id).join(Article, Article.id == DiscussionPost.article_id)
        .where(DiscussionComment.author_id == target.id, DiscussionComment.parent_id.is_(None), _open(DiscussionComment), _open(DiscussionPost))
        .order_by(DiscussionComment.created_at.desc()).limit(5))).all()
    counts = {}
    if posts:
        counts = dict((await db.execute(
            select(DiscussionComment.post_id, func.count()).where(DiscussionComment.post_id.in_([p.id for p, _ in posts]), _open(DiscussionComment))
            .group_by(DiscussionComment.post_id))).all())
    items = [ProfileActivity(kind="post", post_id=p.id, text=p.title, story_title=story, created_at=p.created_at, score=p.score, replies=counts.get(p.id, 0)) for p, story in posts]
    items += [ProfileActivity(kind="comment", post_id=c.post_id, comment_id=c.id, text=c.body[:160], story_title=story, created_at=c.created_at, score=c.score) for c, _, story in top]
    items.sort(key=lambda a: as_utc(a.created_at), reverse=True)
    return items[:6]


async def _relation(db: AsyncSession, me: User, target_id: uuid.UUID) -> tuple[bool | None, bool]:
    """(my notify switch if I follow them, whether they follow me)."""
    mine = (await db.execute(select(UserFollow.notify).where(UserFollow.follower_id == me.id, UserFollow.followee_id == target_id))).first()
    theirs = (await db.execute(select(UserFollow.id).where(UserFollow.follower_id == target_id, UserFollow.followee_id == me.id))).first()
    return (mine[0] if mine else None), theirs is not None


async def profile(db: AsyncSession, me: User, name: str) -> ProfileOut:
    target = await _reader(db, name)
    followers = await _count(db, select(func.count()).select_from(UserFollow).where(UserFollow.followee_id == target.id))
    following = await _count(db, select(func.count()).select_from(UserFollow).where(UserFollow.follower_id == target.id))
    posts = await _count(db, select(func.count()).select_from(DiscussionPost).where(DiscussionPost.author_id == target.id, _open(DiscussionPost)))
    notify, follows_me = await _relation(db, me, target.id)
    mutual = Mutual()
    if target.id != me.id:
        mine, theirs = aliased(UserFollow), aliased(UserFollow)
        base = (select(User.display_name).join(mine, mine.followee_id == User.id).join(theirs, theirs.follower_id == User.id)
                .where(mine.follower_id == me.id, theirs.followee_id == target.id, User.display_name.is_not(None)))
        total = await _count(db, select(func.count()).select_from(base.subquery()))
        names = list((await db.execute(base.order_by(User.display_name_key).limit(3))).scalars())
        mutual = Mutual(count=total, names=names)
    return ProfileOut(
        name=target.display_name, avatar=avatar_of(target), bio=target.bio, joined=target.created_at, followers=followers, following=following,
        posts=posts, is_you=target.id == me.id, i_follow=notify is not None, notify=notify, follows_me=follows_me, mutual=mutual,
        recent=await _recent_activity(db, target),
    )


async def set_profile(db: AsyncSession, me: User, bio: str | None, avatar_color: str | None) -> User:
    if avatar_color is not None and avatar_color != "" and avatar_color not in AVATAR_COLORS:
        raise SocialError("Pick one of the colours offered.", 422)
    try:
        text = rules.clean_text(bio or "", BIO_MAX, "Your bio", allow_empty=True).replace("\n", " ")
    except RuleError as exc:
        raise SocialError(str(exc), 422)
    me.bio, me.avatar_color = (text or None), (avatar_color or None)
    await db.flush()
    return me


# ---------------------------------------------------------------- following


async def _cards(db: AsyncSession, me: User, users: list[User]) -> list[ReaderCard]:
    ids = [u.id for u in users]
    mine = dict((await db.execute(select(UserFollow.followee_id, UserFollow.notify).where(UserFollow.follower_id == me.id, UserFollow.followee_id.in_(ids)))).all()) if ids else {}
    theirs = set((await db.execute(select(UserFollow.follower_id).where(UserFollow.followee_id == me.id, UserFollow.follower_id.in_(ids)))).scalars()) if ids else set()
    return [ReaderCard(name=u.display_name, avatar=avatar_of(u), bio=u.bio, is_you=u.id == me.id, i_follow=u.id in mine, notify=mine.get(u.id), follows_me=u.id in theirs) for u in users]


async def _state(db: AsyncSession, target: User, notify: bool | None) -> FollowState:
    followers = await _count(db, select(func.count()).select_from(UserFollow).where(UserFollow.followee_id == target.id))
    return FollowState(name=target.display_name, i_follow=notify is not None, notify=notify, followers=followers)


async def follow(db: AsyncSession, me: User, name: str, notify: bool = True) -> FollowState:
    _require_name(me)
    target = await _reader(db, name)
    if target.id == me.id:
        raise SocialError("You can't follow yourself.", 422)
    existing = (await db.execute(select(UserFollow).where(UserFollow.follower_id == me.id, UserFollow.followee_id == target.id))).scalar_one_or_none()
    if existing is None:
        cap = get_settings().max_following
        if await _count(db, select(func.count()).select_from(UserFollow).where(UserFollow.follower_id == me.id)) >= cap:
            raise SocialError(f"You can follow up to {cap} readers. Unfollow someone to follow someone new.", 409)
        try:
            async with db.begin_nested():
                db.add(UserFollow(follower_id=me.id, followee_id=target.id, notify=notify))
                await db.flush()
        except IntegrityError:  # two requests at once: the database's unique key decided, so just read the winner
            pass
        existing = (await db.execute(select(UserFollow).where(UserFollow.follower_id == me.id, UserFollow.followee_id == target.id))).scalar_one()
        log_event(logger, "reader_followed", user_id=str(me.id))
    return await _state(db, target, existing.notify)


async def unfollow(db: AsyncSession, me: User, name: str) -> FollowState:
    target = await _reader(db, name)
    await db.execute(delete(UserFollow).where(UserFollow.follower_id == me.id, UserFollow.followee_id == target.id))
    # Their switch goes with the follow row. Anything of theirs I hadn't read yet goes too: I asked not to hear from them.
    await db.execute(delete(Notification).where(Notification.user_id == me.id, Notification.actor_id == target.id, Notification.read_at.is_(None)))
    return await _state(db, target, None)


async def set_notify(db: AsyncSession, me: User, name: str, notify: bool) -> FollowState:
    target = await _reader(db, name)
    row = (await db.execute(select(UserFollow).where(UserFollow.follower_id == me.id, UserFollow.followee_id == target.id))).scalar_one_or_none()
    if row is None:
        raise SocialError(f"You don't follow {target.display_name}. Follow them first to choose notifications.", 404)
    row.notify = notify
    await db.flush()
    return await _state(db, target, notify)


async def _page_of_follows(db: AsyncSession, me: User, *, mine_as_follower: bool, cursor: str | None, limit: int | None, q: str | None) -> ReaderPage:
    size = _limit(limit, get_settings().people_page_size)
    other_col, my_col = (UserFollow.followee_id, UserFollow.follower_id) if mine_as_follower else (UserFollow.follower_id, UserFollow.followee_id)
    stmt = select(UserFollow, User).join(User, User.id == other_col).where(my_col == me.id, User.display_name.is_not(None))
    if q and (key := name_key(q)):
        stmt = stmt.where(User.display_name_key.contains(key, autoescape=True))
    if cursor:
        ts, cid = _dec(cursor)
        stmt = stmt.where(or_(UserFollow.created_at < ts, and_(UserFollow.created_at == ts, UserFollow.id < cid)))
    rows = (await db.execute(stmt.order_by(UserFollow.created_at.desc(), UserFollow.id.desc()).limit(size + 1))).all()
    more = len(rows) > size
    rows = rows[:size]
    cards = await _cards(db, me, [u for _, u in rows])
    return ReaderPage(items=cards, next_cursor=_enc(rows[-1][0].created_at, rows[-1][0].id) if more and rows else None)


async def list_following(db: AsyncSession, me: User, cursor: str | None, limit: int | None, q: str | None = None) -> ReaderPage:
    return await _page_of_follows(db, me, mine_as_follower=True, cursor=cursor, limit=limit, q=q)


async def list_followers(db: AsyncSession, me: User, cursor: str | None, limit: int | None, q: str | None = None) -> ReaderPage:
    return await _page_of_follows(db, me, mine_as_follower=False, cursor=cursor, limit=limit, q=q)


async def search_readers(db: AsyncSession, me: User, q: str, limit: int | None = None) -> list[ReaderCard]:
    key = name_key(q)
    if len(key) < 2:
        return []
    starts = case((User.display_name_key.startswith(key, autoescape=True), 0), else_=1)
    users = (await db.execute(
        select(User).where(User.display_name_key.contains(key, autoescape=True), User.id != me.id)
        .order_by(starts, User.display_name_key).limit(_limit(limit, get_settings().people_page_size)))).scalars().all()
    return await _cards(db, me, list(users))


# ---------------------------------------------------------------- notifications


async def _switched_off(db: AsyncSession, kind: str, user_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not user_ids:
        return set()
    return set((await db.execute(select(NotificationPreference.user_id).where(
        NotificationPreference.kind == kind, NotificationPreference.enabled.is_(False), NotificationPreference.user_id.in_(user_ids)))).scalars())


async def notify_followers(db: AsyncSession, actor: User, post: DiscussionPost, comment: DiscussionComment | None = None) -> int:
    """Tell the people who follow `actor` (with their bell on) about a new post or top-level contribution. Returns how many."""
    if not actor.display_name:
        return 0
    s = get_settings()
    recipients = set((await db.execute(select(UserFollow.follower_id).where(UserFollow.followee_id == actor.id, UserFollow.notify.is_(True)))).scalars())
    recipients -= await _switched_off(db, FOLLOW_POST, recipients)
    if not recipients:
        return 0
    now = _now()
    recent = dict((await db.execute(
        select(Notification.user_id, func.count()).where(
            Notification.actor_id == actor.id, Notification.kind == FOLLOW_POST, Notification.created_at >= now - timedelta(hours=1), Notification.user_id.in_(recipients))
        .group_by(Notification.user_id))).all())
    recipients = {r for r in recipients if recent.get(r, 0) < s.notify_burst_per_hour}  # no spam: the Following page still shows everything
    key = f"{FOLLOW_POST}:{post.id}:{comment.id if comment else ''}"
    for uid in recipients:
        db.add(Notification(user_id=uid, kind=FOLLOW_POST, actor_id=actor.id, post_id=post.id, comment_id=comment.id if comment else None, dedupe_key=key, created_at=now))
    await db.flush()
    return len(recipients)


def _visible_notifications(me: User):
    """Notifications whose post, comment and author are all still public."""
    comment = aliased(DiscussionComment)
    return (
        select(Notification, DiscussionPost.title, Article.title, User)
        .join(DiscussionPost, DiscussionPost.id == Notification.post_id)
        .join(Article, Article.id == DiscussionPost.article_id)
        .join(User, User.id == Notification.actor_id)
        .outerjoin(comment, comment.id == Notification.comment_id)
        .where(Notification.user_id == me.id, _open(DiscussionPost), User.display_name.is_not(None),
               or_(Notification.comment_id.is_(None), and_(comment.deleted_at.is_(None), comment.hidden_at.is_(None), comment.removed.is_(False))))
    )


async def unread_count(db: AsyncSession, me: User) -> int:
    return await _count(db, select(func.count()).select_from(_visible_notifications(me).where(Notification.read_at.is_(None)).subquery()))


async def list_notifications(db: AsyncSession, me: User, cursor: str | None, limit: int | None, unread_only: bool = False) -> NotificationPage:
    size = _limit(limit, get_settings().notification_page_size)
    stmt = _visible_notifications(me)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    if cursor:
        ts, cid = _dec(cursor)
        stmt = stmt.where(or_(Notification.created_at < ts, and_(Notification.created_at == ts, Notification.id < cid)))
    rows = (await db.execute(stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(size + 1))).all()
    more = len(rows) > size
    rows = rows[:size]
    items = []
    for n, post_title, story_title, actor in rows:
        link = f"/app/discussion/{n.post_id}" + (f"?comment={n.comment_id}" if n.comment_id else "")
        card = ReaderCard(name=actor.display_name, avatar=avatar_of(actor), bio=actor.bio)
        items.append(NotificationOut(id=n.id, kind=n.kind, actor=card, story_title=story_title, post_id=n.post_id, post_title=post_title, comment_id=n.comment_id,
                                     created_at=n.created_at, read=n.read_at is not None, link=link))
    return NotificationPage(items=items, next_cursor=_enc(rows[-1][0].created_at, rows[-1][0].id) if more and rows else None, unread=await unread_count(db, me))


async def mark_read(db: AsyncSession, me: User, notification_id: uuid.UUID) -> None:
    res = await db.execute(update(Notification).where(Notification.id == notification_id, Notification.user_id == me.id).values(read_at=func.coalesce(Notification.read_at, _now())))
    if not res.rowcount:
        raise SocialError("We couldn't find that notification.", 404)


async def mark_all_read(db: AsyncSession, me: User) -> None:
    await db.execute(update(Notification).where(Notification.user_id == me.id, Notification.read_at.is_(None)).values(read_at=_now()))


async def preferences(db: AsyncSession, me: User) -> list[NotificationCategory]:
    rows = dict((await db.execute(select(NotificationPreference.kind, NotificationPreference.enabled).where(NotificationPreference.user_id == me.id))).all())
    return [NotificationCategory(kind=k, label=label, description=desc, enabled=rows.get(k, default), default=default) for k, (label, desc, default) in CATEGORIES.items()]


async def set_preference(db: AsyncSession, me: User, kind: str, enabled: bool) -> list[NotificationCategory]:
    if kind not in CATEGORIES:
        raise SocialError("That isn't a notification setting we have.", 422)
    row = (await db.execute(select(NotificationPreference).where(NotificationPreference.user_id == me.id, NotificationPreference.kind == kind))).scalar_one_or_none()
    if row is None:
        db.add(NotificationPreference(user_id=me.id, kind=kind, enabled=enabled))
    else:
        row.enabled = enabled
    await db.flush()
    return await preferences(db, me)


async def prune_notifications(db: AsyncSession) -> int:
    cutoff = _now() - timedelta(days=get_settings().notification_retention_days)
    return (await db.execute(delete(Notification).where(Notification.created_at < cutoff))).rowcount or 0
