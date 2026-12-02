"""Community discovery: Trending, Top, Most active, Most discussed, and the feed from people you follow.

This is separate from Today's Edition on purpose: the edition is a finite paper chosen from the news; this is where
readers' conversations are browsed. Nothing here changes what goes into a reader's edition.

Every list shows only public discussions (not deleted, hidden or removed) and only display names.
Raw scores are never returned; the order is the answer.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select, union_all

from app.core.config import get_settings
from app.models.article import Article
from app.models.base import as_utc
from app.models.discussion import DiscussionComment, DiscussionPost
from app.models.social import UserFollow
from app.models.user import User
from app.schemas.discover import DiscoverItem, DiscoverPage
from app.services import discussion_rules as drules
from app.services import trending_rules as rules
from app.services.discussion_rules import RuleError
from app.services.discussion_service import DiscussionError, _serialize_posts

MODES = ("trending", "top", "active", "discussed")
CURSOR_KIND = {"trending": "relevant", "top": "relevant", "active": "active", "discussed": "replied",
               "feed-latest": "active", "feed-active": "active", "feed-relevant": "relevant"}  # how each cursor's values are shaped


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _open(model):
    return and_(model.deleted_at.is_(None), model.hidden_at.is_(None), model.removed.is_(False))


def _page_size(limit: int | None) -> int:
    return max(1, min(limit or get_settings().discover_page_size, 50))


def _after(stmt, cols: list, name: str, cursor: str | None):
    """Keyset paging: everything strictly after the cursor in descending order of `cols`."""
    if not cursor:
        return stmt
    try:
        vals = drules.parse_cursor_values(CURSOR_KIND[name], drules.decode_cursor(cursor, name))
    except RuleError as exc:
        raise DiscussionError(str(exc), 422)
    return stmt.where(or_(*[and_(*([cols[j] == vals[j] for j in range(i)] + [cols[i] < vals[i]])) for i in range(len(cols))]))


def _cursor(name: str, post: DiscussionPost, extra=None) -> str:
    created = as_utc(post.created_at).isoformat()
    last = as_utc(post.last_activity_at or post.created_at).isoformat()
    vals = {
        "trending": [post.trend_score, str(post.id)], "top": [post.top_score, str(post.id)], "active": [last, str(post.id)],
        "discussed": [post.reply_count, created, str(post.id)], "feed-active": [last, str(post.id)], "feed-relevant": [post.relevance, str(post.id)],
        "feed-latest": [as_utc(extra).isoformat() if extra else last, str(post.id)],
    }
    return drules.encode_cursor(name, vals[name])


async def categories(db) -> list[str]:
    """Categories that currently have a public discussion, for the filter."""
    rows = (await db.execute(
        select(Article.category).join(DiscussionPost, DiscussionPost.article_id == Article.id).where(_open(DiscussionPost), Article.category.is_not(None)).group_by(Article.category).order_by(Article.category))).scalars()
    return [c for c in rows if c]


async def _items(db, me: User, rows: list, why: dict | None = None) -> list[DiscoverItem]:
    posts = [r[0] for r in rows]
    out = await _serialize_posts(db, me, posts)
    return [DiscoverItem(post=o, story_title=r[2], category=r[1], why=(why or {}).get(r[0].id, [])) for o, r in zip(out, rows)]


async def discover(db, me: User, mode: str, period: str, category: str | None, cursor: str | None, limit: int | None) -> DiscoverPage:
    n = _page_size(limit)
    now = _now()
    since = rules.since(period, now)
    P = DiscussionPost
    stmt = select(P, Article.category, Article.title).join(Article, Article.id == P.article_id).where(_open(P))
    if category:
        stmt = stmt.where(Article.category == category)
    last = func.coalesce(P.last_activity_at, P.created_at)
    if mode == "trending":
        cols = [P.trend_score, P.id]
        stmt = stmt.where(P.trend_score > 0)  # only discussions that earned it: enough different readers, recently
    elif mode == "top":
        cols = [P.top_score, P.id]
        stmt = stmt.where(P.top_score > 0, P.created_at >= since)
    elif mode == "active":
        cols = [last, P.id]
        stmt = stmt.where(P.reply_count > 0, last >= since)
    elif mode == "discussed":
        cols = [P.reply_count, P.created_at, P.id]
        stmt = stmt.where(P.reply_count > 0, last >= since)
    else:
        raise DiscussionError("Unknown view.", 422)
    stmt = _after(stmt, cols, mode, cursor).order_by(*[c.desc() for c in cols]).limit(n + 1)
    rows = (await db.execute(stmt)).all()
    more = len(rows) > n
    rows = rows[:n]
    return DiscoverPage(items=await _items(db, me, rows), next_cursor=_cursor(mode, rows[-1][0]) if more and rows else None)


def _followed_activity(me: User):
    """(post id, when, who) for every public post or top-level-or-reply written by someone I follow."""
    followed = select(UserFollow.followee_id).where(UserFollow.follower_id == me.id)
    P, C = DiscussionPost, DiscussionComment
    posts = select(P.id.label("post_id"), P.created_at.label("at"), P.author_id.label("who")).where(P.author_id.in_(followed), _open(P))
    comments = (select(C.post_id.label("post_id"), C.created_at.label("at"), C.author_id.label("who"))
                .join(P, P.id == C.post_id).where(C.author_id.in_(followed), _open(C), _open(P)))
    return union_all(posts, comments).subquery()


async def following_feed(db, me: User, sort: str, cursor: str | None, limit: int | None) -> DiscoverPage:
    n = _page_size(limit)
    act_all = _followed_activity(me)
    act = select(act_all.c.post_id, func.max(act_all.c.at).label("at")).group_by(act_all.c.post_id).subquery()
    P = DiscussionPost
    last = func.coalesce(P.last_activity_at, P.created_at)
    name = f"feed-{sort}"
    if sort == "latest":
        cols = [act.c.at, P.id]
    elif sort == "active":
        cols = [last, P.id]
    elif sort == "relevant":
        cols = [P.relevance, P.id]
    else:
        raise DiscussionError("Unknown sort.", 422)
    stmt = (select(P, Article.category, Article.title, act.c.at).join(act, act.c.post_id == P.id).join(Article, Article.id == P.article_id).where(_open(P)))
    stmt = _after(stmt, cols, name, cursor).order_by(*[c.desc() for c in cols]).limit(n + 1)
    rows = (await db.execute(stmt)).all()
    more = len(rows) > n
    rows = rows[:n]
    why: dict = {}
    if rows:
        who = _followed_activity(me)
        pairs = (await db.execute(select(who.c.post_id, User.display_name).join(User, User.id == who.c.who).where(who.c.post_id.in_([r[0].id for r in rows]), User.display_name.is_not(None)).group_by(who.c.post_id, User.display_name))).all()
        for pid, nm in pairs:
            why.setdefault(pid, []).append(nm)
        for names in why.values():
            names.sort(key=str.lower)
    nxt = _cursor(name, rows[-1][0], rows[-1][3]) if more and rows else None
    return DiscoverPage(items=await _items(db, me, rows, why), next_cursor=nxt)
