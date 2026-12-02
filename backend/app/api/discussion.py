import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, verified_user
from app.core.config import get_settings
from app.core.rate_limit import default_rate_limit, user_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.engagement import BookmarkIn, BookmarkOut, DiscussionFollowIn, DiscussionFollowOut, ReactionIn, ReactionOut, Reaction, SavedPage
from app.schemas.discussion import (
    CommentCreate,
    CommentEdit,
    CommentOut,
    CommentPage,
    ModerationItem,
    PostCreate,
    PostEdit,
    PostOut,
    PostPage,
    PostSort,
    ReportIn,
    ReportOut,
    Sort,
    VoteIn,
    VoteOut,
)
from app.services import discussion_service as svc
from app.services import engagement_service as eng
from app.services.engagement_service import EngagementError
from app.services.discussion_service import DiscussionError

router = APIRouter(prefix="/api/discussion", tags=["discussion"], dependencies=[Depends(default_rate_limit)])
admin = APIRouter(prefix="/api/admin/discussion", tags=["moderation"], dependencies=[Depends(default_rate_limit)])


async def writer(user: User = Depends(verified_user)) -> User:
    """A signed-in reader, within their writing allowance (posts, replies, edits, votes and reports share it)."""
    await user_rate_limit("discussion", user.id, get_settings().discussion_write_per_minute)
    return user


def fail(exc: DiscussionError):
    raise HTTPException(status_code=exc.status, detail=exc.message)


# ---------- reading
@router.get("/articles/{article_id}/posts", response_model=PostPage)
async def list_posts(article_id: uuid.UUID, sort: PostSort = "relevant", cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50),
                     user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.list_posts(db, user, article_id, sort, cursor, limit)
    except DiscussionError as exc:
        fail(exc)


@router.get("/posts/{post_id}", response_model=PostOut)
async def get_post(post_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.get_post(db, user, post_id)
    except DiscussionError as exc:
        fail(exc)


@router.get("/posts/{post_id}/comments", response_model=CommentPage)
async def list_comments(post_id: uuid.UUID, sort: Sort = "relevant", cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50),
                        focus: uuid.UUID | None = Query(default=None), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.list_comments(db, user, post_id, sort, cursor, limit, focus)
    except DiscussionError as exc:
        fail(exc)


# ---------- writing
@router.post("/articles/{article_id}/posts", response_model=PostOut, status_code=201)
async def create_post(article_id: uuid.UUID, body: PostCreate, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.create_post(db, user, article_id, body.title, body.body)
    except DiscussionError as exc:
        fail(exc)


@router.patch("/posts/{post_id}", response_model=PostOut)
async def edit_post(post_id: uuid.UUID, body: PostEdit, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.edit_post(db, user, post_id, body.title, body.body)
    except DiscussionError as exc:
        fail(exc)


@router.delete("/posts/{post_id}", status_code=204)
async def delete_post(post_id: uuid.UUID, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        await svc.delete_item(db, user, "post", post_id)
    except DiscussionError as exc:
        fail(exc)


@router.post("/posts/{post_id}/comments", response_model=CommentOut, status_code=201)
async def create_comment(post_id: uuid.UUID, body: CommentCreate, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.create_comment(db, user, post_id, body.body, body.parent_id)
    except DiscussionError as exc:
        fail(exc)


@router.patch("/comments/{comment_id}", response_model=CommentOut)
async def edit_comment(comment_id: uuid.UUID, body: CommentEdit, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.edit_comment(db, user, comment_id, body.body)
    except DiscussionError as exc:
        fail(exc)


@router.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: uuid.UUID, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        await svc.delete_item(db, user, "comment", comment_id)
    except DiscussionError as exc:
        fail(exc)


# ---------- votes and reports (the same for posts and comments)
@router.put("/{kind}s/{item_id}/vote", response_model=VoteOut)
async def vote(kind: Literal["post", "comment"], item_id: uuid.UUID, body: VoteIn, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.cast_vote(db, user, kind, item_id, body.value)
    except DiscussionError as exc:
        fail(exc)


@router.post("/{kind}s/{item_id}/report", response_model=ReportOut, status_code=201)
async def report(kind: Literal["post", "comment"], item_id: uuid.UUID, body: ReportIn, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        await svc.report_item(db, user, kind, item_id, body.reason, body.note)
    except DiscussionError as exc:
        fail(exc)
    return ReportOut()


# ---------- reactions, bookmarks and followed discussions
def refuse(exc: EngagementError):
    raise HTTPException(status_code=exc.status, detail=exc.message)


@router.put("/{kind}s/{item_id}/reactions/{reaction}", response_model=ReactionOut)
async def react(kind: Literal["post", "comment"], item_id: uuid.UUID, reaction: Reaction, body: ReactionIn, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return await eng.set_reaction(db, user, kind, item_id, reaction, body.on)
    except EngagementError as exc:
        refuse(exc)


@router.put("/{kind}s/{item_id}/bookmark", response_model=BookmarkOut)
async def bookmark(kind: Literal["post", "comment"], item_id: uuid.UUID, body: BookmarkIn, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return BookmarkOut(bookmarked=await eng.set_bookmark(db, user, kind, item_id, body.on))
    except EngagementError as exc:
        refuse(exc)


@router.get("/bookmarks", response_model=SavedPage)
async def bookmarks(cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await eng.list_bookmarks(db, user, cursor, limit)
    except EngagementError as exc:
        refuse(exc)


@router.put("/posts/{post_id}/follow", response_model=DiscussionFollowOut)
async def follow_discussion(post_id: uuid.UUID, body: DiscussionFollowIn, user: User = Depends(writer), db: AsyncSession = Depends(get_db)):
    try:
        return DiscussionFollowOut(follow_level=await eng.set_discussion_follow(db, user, post_id, body.level))
    except EngagementError as exc:
        refuse(exc)


# ---------- moderation: administrators only
async def moderator(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Moderators only.")
    return user


@admin.get("/reports", response_model=list[ModerationItem])
async def queue(_: User = Depends(moderator), db: AsyncSession = Depends(get_db)):
    return await svc.moderation_queue(db)


@admin.post("/{kind}s/{item_id}/{action}")
async def moderate(kind: Literal["post", "comment"], item_id: uuid.UUID, action: Literal["restore", "remove"], _: User = Depends(moderator), db: AsyncSession = Depends(get_db)):
    try:
        return {"status": await svc.moderate(db, kind, item_id, action)}
    except DiscussionError as exc:
        fail(exc)
