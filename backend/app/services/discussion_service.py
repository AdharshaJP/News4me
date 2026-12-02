"""Reader discussions: posts on a story, nested replies, votes, edits, deletes and reports.

All rules are enforced here, on the server. The interface hides buttons for convenience, but nothing relies on that:
only an author can change their own words, a reader can hold one vote per item, and every limit is checked again.
"""
import logging
import uuid
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import log_event
from app.models.article import Article
from app.models.base import as_utc
from app.models.social import UserFollow
from app.models.discussion import CommentReport, CommentVote, DiscussionComment, DiscussionPost, PostReport, PostVote
from app.models.user import User
from app.schemas.discussion import AuthorOut, CommentOut, CommentPage, ModerationItem, PostOut, PostPage, VoteOut
from app.services import discussion_rules as rules
from app.services import engagement_service, social_service, trending_service
from app.services.discussion_rules import RuleError

logger = logging.getLogger(__name__)

KINDS = {
    "post": (DiscussionPost, PostVote, PostReport, "post_id"),
    "comment": (DiscussionComment, CommentVote, CommentReport, "comment_id"),
}


class DiscussionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _rule(exc: RuleError) -> DiscussionError:
    return DiscussionError(str(exc), 422)


def status_of(item) -> str:
    return rules.item_status(removed=item.removed, deleted_at=item.deleted_at, hidden_at=item.hidden_at)


# ---------------------------------------------------------------- identity


async def set_display_name(db: AsyncSession, user: User, raw: str) -> User:
    try:
        name, key = rules.validate_display_name(raw)
    except RuleError as exc:
        raise _rule(exc)
    taken = (await db.execute(select(User.id).where(User.display_name_key == key, User.id != user.id))).first()
    if taken:
        raise DiscussionError("That display name is already taken. Please pick another.", 409)
    user.display_name, user.display_name_key = name, key
    try:
        await db.flush()
    except IntegrityError:  # two readers chose it at the same moment; the database constraint decides
        await db.rollback()
        raise DiscussionError("That display name is already taken. Please pick another.", 409)
    return user


def _require_name(user: User) -> None:
    if not user.display_name:
        raise DiscussionError("Choose a display name before you join the discussion.", 409)


# ---------------------------------------------------------------- lookups


async def _canonical_article(db: AsyncSession, article_id: uuid.UUID) -> Article:
    art = await db.get(Article, article_id)
    if art is None:
        raise DiscussionError("Story not found.", 404)
    if art.duplicate_of_id:  # one conversation per story, not one per outlet's copy
        art = await db.get(Article, art.duplicate_of_id) or art
    return art


async def _post(db: AsyncSession, post_id: uuid.UUID) -> DiscussionPost:
    post = await db.get(DiscussionPost, post_id)
    if post is None:
        raise DiscussionError("Post not found.", 404)
    return post


async def _comment(db: AsyncSession, comment_id: uuid.UUID) -> DiscussionComment:
    c = await db.get(DiscussionComment, comment_id)
    if c is None:
        raise DiscussionError("Comment not found.", 404)
    return c


async def _target(db: AsyncSession, kind: str, item_id: uuid.UUID):
    return await (_post(db, item_id) if kind == "post" else _comment(db, item_id))


# ---------------------------------------------------------------- keyset paging


def _sort_cols(model, sort: str) -> list:
    if sort == "new":
        return [model.created_at, model.id]
    if sort == "top":
        return [model.score, model.created_at, model.id]
    if sort == "replied":
        return [model.reply_count, model.created_at, model.id]
    if sort == "active":
        return [func.coalesce(model.last_activity_at, model.created_at), model.id]
    return [model.relevance, model.id]


def _cursor_values(item, sort: str) -> list:
    created = as_utc(item.created_at).isoformat()
    if sort == "new":
        return [created, str(item.id)]
    if sort == "top":
        return [item.score, created, str(item.id)]
    if sort == "replied":
        return [item.reply_count, created, str(item.id)]
    if sort == "active":
        return [as_utc(item.last_activity_at or item.created_at).isoformat(), str(item.id)]
    return [item.relevance, str(item.id)]


def _page_query(stmt, model, sort: str, cursor: str | None, limit: int):
    """Newest / highest first. The cursor is the last item's sort key, so pages stay correct while new items arrive."""
    cols = _sort_cols(model, sort)
    if cursor:
        try:
            vals = rules.parse_cursor_values(sort, rules.decode_cursor(cursor, sort))
        except RuleError as exc:
            raise _rule(exc)
        stmt = stmt.where(or_(*[and_(*([cols[j] == vals[j] for j in range(i)] + [cols[i] < vals[i]])) for i in range(len(cols))]))
    return stmt.order_by(*[c.desc() for c in cols]).limit(limit + 1)


def _limit(limit: int | None) -> int:
    return max(1, min(limit or get_settings().discussion_page_size, 50))


# ---------------------------------------------------------------- serialising


async def _names(db: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {uid: name for uid, name in (await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all()}


async def _authors(db: AsyncSession, me: User, ids: set) -> dict:
    """author id -> (public display name, avatar, whether I follow them). The avatar is drawn from the name, so no image is ever stored."""
    ids = {i for i in ids if i}
    if not ids:
        return {}
    users = (await db.execute(select(User).where(User.id.in_(ids), User.display_name.is_not(None)))).scalars().all()
    followed = set((await db.execute(select(UserFollow.followee_id).where(UserFollow.follower_id == me.id, UserFollow.followee_id.in_(ids)))).scalars())
    return {u.id: (u.display_name, social_service.avatar_of(u), u.id in followed) for u in users}


def _author(item, names: dict, me: User) -> AuthorOut | None:
    if status_of(item) != "ok" or not item.author_id or not names.get(item.author_id):
        return None  # deleted, hidden or removed items show no author
    name, avatar, i_follow = names[item.author_id]
    return AuthorOut(name=name, avatar=avatar, is_you=item.author_id == me.id, i_follow=i_follow)


async def _my_votes(db: AsyncSession, me: User, kind: str, ids: list) -> dict:
    if not ids:
        return {}
    _, vote_model, _, fk = KINDS[kind]
    rows = await db.execute(select(getattr(vote_model, fk), vote_model.value).where(vote_model.user_id == me.id, getattr(vote_model, fk).in_(ids)))
    return {i: v for i, v in rows.all()}


async def _serialize_posts(db: AsyncSession, me: User, posts: list[DiscussionPost]) -> list[PostOut]:
    if not posts:
        return []
    ids = [p.id for p in posts]
    names = await _authors(db, me, {p.author_id for p in posts})
    votes = await _my_votes(db, me, "post", ids)
    counts = dict((await db.execute(
        select(DiscussionComment.post_id, func.count()).where(DiscussionComment.post_id.in_(ids), DiscussionComment.deleted_at.is_(None), DiscussionComment.hidden_at.is_(None))
        .group_by(DiscussionComment.post_id))).all())
    ex = await engagement_service.load_extras(db, me, ids, [])
    out = []
    for p in posts:
        ok = status_of(p) == "ok"
        out.append(PostOut(
            reactions=ex.reactions("post", p.id) if ok else {}, my_reactions=ex.my("post", p.id), bookmarked=("post", p.id) in ex.marked,
            mentions=ex.mentions.get(("post", p.id), []) if ok else [], follow_level=ex.follows.get(p.id),
            last_activity_at=as_utc(p.last_activity_at or p.created_at),
            id=p.id, article_id=p.article_id, title=p.title if ok else None, body=p.body if ok else None, author=_author(p, names, me),
            created_at=as_utc(p.created_at), edited_at=as_utc(p.edited_at) if p.edited_at else None, status=status_of(p), score=p.score,
            my_vote=votes.get(p.id, 0), comment_count=counts.get(p.id, 0), is_mine=bool(p.author_id and p.author_id == me.id)))
    return out


def _child_key(sort: str):
    if sort == "new":
        return lambda c: (as_utc(c.created_at), str(c.id))
    if sort == "top":
        return lambda c: (c.score, as_utc(c.created_at), str(c.id))
    return lambda c: (c.relevance, str(c.id))


def _build_tree(roots: list[DiscussionComment], rows: list[DiscussionComment], sort: str, names: dict, votes: dict, me: User, ex: engagement_service.Extras | None = None) -> list[CommentOut]:
    ex = ex or engagement_service.Extras()
    max_depth = get_settings().discussion_max_depth
    children: dict = {}
    for c in rows:
        if c.parent_id:
            children.setdefault(c.parent_id, []).append(c)
    key = _child_key(sort)

    def build(c: DiscussionComment) -> CommentOut | None:
        replies = [r for r in (build(k) for k in sorted(children.get(c.id, []), key=key, reverse=True)) if r is not None]
        st = status_of(c)
        if st != "ok" and not replies:
            return None  # a removed comment with nothing under it just disappears; with replies it stays as a placeholder
        return CommentOut(
            reactions=ex.reactions("comment", c.id) if st == "ok" else {}, my_reactions=ex.my("comment", c.id), bookmarked=("comment", c.id) in ex.marked,
            mentions=ex.mentions.get(("comment", c.id), []) if st == "ok" else [],
            id=c.id, post_id=c.post_id, parent_id=c.parent_id, depth=c.depth, body=c.body if st == "ok" else None, author=_author(c, names, me),
            created_at=as_utc(c.created_at), edited_at=as_utc(c.edited_at) if c.edited_at else None, status=st, score=c.score, my_vote=votes.get(c.id, 0),
            is_mine=bool(c.author_id and c.author_id == me.id), can_reply=st == "ok" and c.depth < max_depth, replies=replies)

    return [t for t in (build(r) for r in roots) if t is not None]


# ---------------------------------------------------------------- reading


async def list_posts(db: AsyncSession, me: User, article_id: uuid.UUID, sort: str, cursor: str | None, limit: int | None) -> PostPage:
    art = await _canonical_article(db, article_id)
    n = _limit(limit)
    visible = and_(DiscussionPost.article_id == art.id, DiscussionPost.deleted_at.is_(None), DiscussionPost.hidden_at.is_(None))
    rows = list((await db.execute(_page_query(select(DiscussionPost).where(visible), DiscussionPost, sort, cursor, n))).scalars())
    more = len(rows) > n
    rows = rows[:n]
    total = (await db.execute(select(func.count()).select_from(DiscussionPost).where(visible))).scalar_one()
    return PostPage(items=await _serialize_posts(db, me, rows), next_cursor=rules.encode_cursor(sort, _cursor_values(rows[-1], sort)) if more and rows else None, total=total)


async def get_post(db: AsyncSession, me: User, post_id: uuid.UUID) -> PostOut:
    return (await _serialize_posts(db, me, [await _post(db, post_id)]))[0]


async def list_comments(db: AsyncSession, me: User, post_id: uuid.UUID, sort: str, cursor: str | None, limit: int | None, focus: uuid.UUID | None = None) -> CommentPage:
    await _post(db, post_id)
    n = _limit(limit)
    top = and_(DiscussionComment.post_id == post_id, DiscussionComment.parent_id.is_(None))
    roots = list((await db.execute(_page_query(select(DiscussionComment).where(top), DiscussionComment, sort, cursor, n))).scalars())
    more = len(roots) > n
    roots = roots[:n]
    if focus and not cursor:  # a link to one reply: bring its whole thread to the top of the first page, wherever it would have been
        target = await db.get(DiscussionComment, focus)
        if target is not None and target.post_id == post_id and target.root_id not in {r.id for r in roots}:
            root = await db.get(DiscussionComment, target.root_id)
            if root is not None:
                roots.insert(0, root)
    rows = list(roots)
    if roots:
        rows += list((await db.execute(select(DiscussionComment).where(DiscussionComment.root_id.in_([r.id for r in roots]), DiscussionComment.parent_id.is_not(None)))).scalars())
    names = await _authors(db, me, {c.author_id for c in rows})
    votes = await _my_votes(db, me, "comment", [c.id for c in rows])
    ex = await engagement_service.load_extras(db, me, [], [c.id for c in rows])
    total = (await db.execute(select(func.count()).select_from(DiscussionComment).where(
        DiscussionComment.post_id == post_id, DiscussionComment.deleted_at.is_(None), DiscussionComment.hidden_at.is_(None)))).scalar_one()
    return CommentPage(items=_build_tree(roots, rows, sort, names, votes, me, ex), total=total,
                       next_cursor=rules.encode_cursor(sort, _cursor_values(roots[-1], sort)) if more and roots else None)


# ---------------------------------------------------------------- writing


def _limits():
    s = get_settings()
    return s.discussion_post_title_max, s.discussion_post_body_max, s.discussion_comment_max


async def _tell_followers(db: AsyncSession, me: User, post: DiscussionPost, comment: DiscussionComment | None) -> None:
    """Notifying is a courtesy: if it fails, the reader's post is still posted."""
    try:
        async with db.begin_nested():
            await social_service.notify_followers(db, me, post, comment)
    except Exception as exc:  # noqa: BLE001
        log_event(logger, "follower_notification_failed", logging.WARNING, error=type(exc).__name__)


async def refresh_activity(db: AsyncSession, post_id: uuid.UUID) -> None:
    """Keep a post's reply count and last-activity time in step with the replies that are still visible."""
    visible = and_(DiscussionComment.post_id == post_id, DiscussionComment.deleted_at.is_(None), DiscussionComment.hidden_at.is_(None), DiscussionComment.removed.is_(False))
    n, last = (await db.execute(select(func.count(), func.max(DiscussionComment.created_at)).where(visible))).one()
    post = await db.get(DiscussionPost, post_id)
    if post is not None:
        post.reply_count = n
        post.last_activity_at = last or post.created_at
        await db.flush()
        await trending_service.retrend(db, post_id)


async def _tell(db: AsyncSession, me: User, post: DiscussionPost, comment: DiscussionComment | None, mentioned: set, *, mentions_only: bool = False) -> None:
    """Replies, mentions and followed-discussion news. A courtesy, like follower notices: failure never blocks the post."""
    try:
        async with db.begin_nested():
            await engagement_service.notify_activity(db, me, post, comment, mentioned, mentions_only=mentions_only)
    except Exception as exc:  # noqa: BLE001
        log_event(logger, "activity_notification_failed", logging.WARNING, error=type(exc).__name__)


async def _mentions(db: AsyncSession, me: User, text: str, *, post: DiscussionPost | None = None, comment: DiscussionComment | None = None) -> set:
    try:
        async with db.begin_nested():
            return await engagement_service.sync_mentions(db, me, text, post=post, comment=comment)
    except Exception as exc:  # noqa: BLE001
        log_event(logger, "mention_sync_failed", logging.WARNING, error=type(exc).__name__)
        return set()


async def create_post(db: AsyncSession, me: User, article_id: uuid.UUID, title: str, body: str) -> PostOut:
    _require_name(me)
    art = await _canonical_article(db, article_id)
    t_max, b_max, _ = _limits()
    try:
        title, body = rules.clean_text(title, t_max, "The title"), rules.clean_text(body, b_max, "The post")
    except RuleError as exc:
        raise _rule(exc)
    now = _now()
    post = DiscussionPost(article_id=art.id, author_id=me.id, title=title.replace("\n", " "), body=body, created_at=now, relevance=rules.hot(0, now), last_activity_at=now)
    db.add(post)
    await db.flush()
    log_event(logger, "discussion_post_created", user_id=str(me.id), post_id=str(post.id))
    await _tell_followers(db, me, post, None)
    await _tell(db, me, post, None, await _mentions(db, me, title + " " + body, post=post))
    return (await _serialize_posts(db, me, [post]))[0]


async def create_comment(db: AsyncSession, me: User, post_id: uuid.UUID, body: str, parent_id: uuid.UUID | None) -> CommentOut:
    _require_name(me)
    s = get_settings()
    post = await _post(db, post_id)
    if status_of(post) != "ok":
        raise DiscussionError("This post is no longer open for replies.", 409)
    try:
        text = rules.clean_text(body, s.discussion_comment_max, "Your reply")
    except RuleError as exc:
        raise _rule(exc)
    cid = uuid.uuid4()
    if parent_id is None:
        depth, root = 1, cid
    else:
        parent = await db.get(DiscussionComment, parent_id)
        if parent is None or parent.post_id != post_id:
            raise DiscussionError("That comment isn't part of this post.", 404)
        if status_of(parent) != "ok":
            raise DiscussionError("You can't reply to a comment that was removed.", 409)
        depth, root = parent.depth + 1, parent.root_id
        if depth > s.discussion_max_depth:
            raise DiscussionError(f"Replies go {s.discussion_max_depth} levels deep. Reply to a higher comment, or to the post, instead.", 422)
    size = (await db.execute(select(func.count()).select_from(DiscussionComment).where(DiscussionComment.root_id == root))).scalar_one()
    if size >= s.discussion_max_thread_size:
        raise DiscussionError("This thread is full. Please start a new reply to the post instead.", 409)
    now = _now()
    c = DiscussionComment(id=cid, post_id=post_id, parent_id=parent_id, root_id=root, depth=depth, author_id=me.id, body=text, created_at=now, relevance=rules.hot(0, now))
    db.add(c)
    await db.flush()
    await refresh_activity(db, post_id)
    if parent_id is None:  # people you follow are told about top-level contributions only
        await _tell_followers(db, me, post, c)
    await _tell(db, me, post, c, await _mentions(db, me, text, comment=c))
    names = {me.id: (me.display_name, social_service.avatar_of(me), False)}
    ex = await engagement_service.load_extras(db, me, [], [c.id])
    return _build_tree([c], [c], "new", names, {}, me, ex)[0]


def _own_and_open(item, me: User, noun: str) -> None:
    if item.author_id is None or item.author_id != me.id:
        raise DiscussionError(f"You can only change your own {noun}.", 403)
    if status_of(item) != "ok":
        raise DiscussionError(f"This {noun} can no longer be changed.", 409)


async def edit_post(db: AsyncSession, me: User, post_id: uuid.UUID, title: str | None, body: str | None) -> PostOut:
    post = await _post(db, post_id)
    _own_and_open(post, me, "post")
    t_max, b_max, _ = _limits()
    try:
        new_title = rules.clean_text(title, t_max, "The title").replace("\n", " ") if title is not None else post.title
        new_body = rules.clean_text(body, b_max, "The post") if body is not None else post.body
    except RuleError as exc:
        raise _rule(exc)
    if title is None and body is None:
        raise DiscussionError("Nothing to change.", 422)
    if (new_title, new_body) != (post.title, post.body):
        post.title, post.body, post.edited_at = new_title, new_body, _now()
        await db.flush()
        fresh = await _mentions(db, me, new_title + " " + new_body, post=post)
        if fresh:  # only people named for the first time are told
            await _tell(db, me, post, None, fresh, mentions_only=True)
    return (await _serialize_posts(db, me, [post]))[0]


async def edit_comment(db: AsyncSession, me: User, comment_id: uuid.UUID, body: str) -> CommentOut:
    c = await _comment(db, comment_id)
    _own_and_open(c, me, "comment")
    try:
        text = rules.clean_text(body, get_settings().discussion_comment_max, "Your reply")
    except RuleError as exc:
        raise _rule(exc)
    if text != c.body:
        c.body, c.edited_at = text, _now()
        await db.flush()
        fresh = await _mentions(db, me, text, comment=c)
        if fresh:
            await _tell(db, me, await _post(db, c.post_id), c, fresh, mentions_only=True)
    ex = await engagement_service.load_extras(db, me, [], [c.id])
    return _build_tree([c], [c], "new", {me.id: (me.display_name, social_service.avatar_of(me), False)}, {}, me, ex)[0]


async def delete_item(db: AsyncSession, me: User, kind: str, item_id: uuid.UUID) -> None:
    """The author withdraws their words. The text is erased, the row stays so replies keep their place. Idempotent."""
    item = await _target(db, kind, item_id)
    if item.author_id is None or item.author_id != me.id:
        raise DiscussionError(f"You can only delete your own {kind}.", 403)
    if item.deleted_at is None:
        item.deleted_at = _now()
        item.body = ""
        if kind == "post":
            item.title = ""
        await db.flush()
        if kind == "comment":
            await refresh_activity(db, item.post_id)


# ---------------------------------------------------------------- votes


async def cast_vote(db: AsyncSession, me: User, kind: str, item_id: uuid.UUID, value: int) -> VoteOut:
    model, vote_model, _, fk = KINDS[kind]
    item = await _target(db, kind, item_id)
    if item.author_id == me.id:
        raise DiscussionError("You can't vote on your own contribution.", 403)
    if status_of(item) != "ok":
        raise DiscussionError("This can no longer be voted on.", 409)
    existing = (await db.execute(select(vote_model).where(getattr(vote_model, fk) == item_id, vote_model.user_id == me.id))).scalar_one_or_none()
    old = existing.value if existing else 0
    if value != old:
        if value == 0:
            await db.delete(existing)
        elif existing is not None:
            existing.value = value
        else:
            try:
                async with db.begin_nested():
                    db.add(vote_model(**{fk: item_id}, user_id=me.id, value=value))
                    await db.flush()
            except IntegrityError:  # the same reader voted twice at once: the unique key refused the second
                existing = (await db.execute(select(vote_model).where(getattr(vote_model, fk) == item_id, vote_model.user_id == me.id))).scalar_one()
                old = existing.value
                existing.value = value
        await db.flush()
        du, dd = int(value == 1) - int(old == 1), int(value == -1) - int(old == -1)
        # one atomic UPDATE, so concurrent votes from different readers cannot overwrite each other
        await db.execute(update(model).where(model.id == item_id).values(up_count=model.up_count + du, down_count=model.down_count + dd, score=model.score + du - dd))
        await db.refresh(item)
        item.relevance = rules.hot(item.score, as_utc(item.created_at))
        await db.flush()
        await trending_service.retrend(db, item.id if kind == "post" else item.post_id)
    return VoteOut(score=item.score, my_vote=value)


# ---------------------------------------------------------------- reports


async def report_item(db: AsyncSession, me: User, kind: str, item_id: uuid.UUID, reason: str, note: str | None) -> bool:
    """Returns True if this report tipped the item into 'hidden pending review'."""
    model, _, report_model, fk = KINDS[kind]
    item = await _target(db, kind, item_id)
    if item.author_id == me.id:
        raise DiscussionError("You can't report your own contribution. You can delete it instead.", 400)
    if status_of(item) in ("deleted", "removed"):
        raise DiscussionError("This was already removed.", 409)
    try:
        clean_note = rules.clean_text(note, 300, "The note", allow_empty=True) if note else None
    except RuleError as exc:
        raise _rule(exc)
    try:
        async with db.begin_nested():
            db.add(report_model(**{fk: item_id}, reporter_id=me.id, reason=reason, note=clean_note or None))
            await db.flush()
    except IntegrityError:
        raise DiscussionError("You've already reported this. Thank you; it's waiting for review.", 409)
    await trending_service.retrend(db, item.id if kind == "post" else item.post_id)  # an open report cools a discussion straight away
    distinct = (await db.execute(select(func.count()).select_from(report_model).where(getattr(report_model, fk) == item_id, report_model.resolved_at.is_(None)))).scalar_one()
    hid = False
    if distinct >= get_settings().discussion_hide_after_reports and item.hidden_at is None and item.reviewed_at is None:
        item.hidden_at = _now()
        hid = True
        log_event(logger, "discussion_item_hidden", kind=kind, item_id=str(item_id), reports=distinct)
        await db.flush()
        if kind == "comment":
            await refresh_activity(db, item.post_id)
    return hid


# ---------------------------------------------------------------- moderation (admins only; the API enforces who)


async def moderation_queue(db: AsyncSession) -> list[ModerationItem]:
    out: list[ModerationItem] = []
    for kind, (model, _, report_model, fk) in KINDS.items():
        open_reports = (await db.execute(select(getattr(report_model, fk), report_model.reason).where(report_model.resolved_at.is_(None)))).all()
        if not open_reports:
            continue
        by_item: dict = {}
        for iid, reason in open_reports:
            by_item.setdefault(iid, Counter())[reason] += 1
        items = (await db.execute(select(model).where(model.id.in_(list(by_item))))).scalars().all()
        names = await _names(db, {i.author_id for i in items})
        for it in items:
            out.append(ModerationItem(
                kind=kind, id=it.id, post_id=it.id if kind == "post" else it.post_id,
                article_id=it.article_id if kind == "post" else (await _post(db, it.post_id)).article_id,
                text=(it.title + "\n\n" + it.body) if kind == "post" else it.body, author=names.get(it.author_id), status=status_of(it),
                reports=sum(by_item[it.id].values()), reasons=dict(by_item[it.id]), created_at=as_utc(it.created_at)))
    return sorted(out, key=lambda m: (-m.reports, m.created_at))


async def moderate(db: AsyncSession, kind: str, item_id: uuid.UUID, action: str) -> str:
    model, _, report_model, fk = KINDS[kind]
    item = await _target(db, kind, item_id)
    now = _now()
    if action == "restore":
        item.hidden_at, item.reviewed_at = None, now  # reviewed: later reports can no longer hide it again
    elif action == "remove":
        item.removed, item.deleted_at, item.body = True, item.deleted_at or now, ""
        if kind == "post":
            item.title = ""
    else:
        raise DiscussionError("Unknown action.", 422)
    await db.execute(update(report_model).where(getattr(report_model, fk) == item_id, report_model.resolved_at.is_(None)).values(resolved_at=now))
    await db.flush()
    if kind == "comment":
        await refresh_activity(db, item.post_id)
    log_event(logger, "discussion_moderated", kind=kind, item_id=str(item_id), action=action)
    return status_of(item)
