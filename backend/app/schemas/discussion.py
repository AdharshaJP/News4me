import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Sort = Literal["relevant", "new", "top"]
PostSort = Literal["relevant", "new", "top", "replied", "active"]
Reason = Literal["spam", "abusive", "misleading", "off_topic", "other"]


class DisplayNameIn(BaseModel):
    display_name: str = Field(max_length=100)


class PostCreate(BaseModel):
    title: str = Field(max_length=1000)  # real limits come from settings; this only stops absurd payloads
    body: str = Field(max_length=20000)


class PostEdit(BaseModel):
    title: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=20000)


class CommentCreate(BaseModel):
    body: str = Field(max_length=20000)
    parent_id: uuid.UUID | None = None


class CommentEdit(BaseModel):
    body: str = Field(max_length=20000)


class VoteIn(BaseModel):
    value: Literal[-1, 0, 1]  # 0 takes your vote back


class ReportIn(BaseModel):
    reason: Reason
    note: str | None = Field(default=None, max_length=1000)


from app.schemas.social import AvatarOut  # noqa: E402


class AuthorOut(BaseModel):
    name: str  # the public display name; never the account name or email
    avatar: AvatarOut | None = None
    i_follow: bool = False  # whether the signed-in reader follows this author
    is_you: bool = False


class Engagement(BaseModel):
    """What readers have done with a post or comment, beyond voting. Counts only: never who, and never a total per person."""

    reactions: dict[str, int] = {}
    my_reactions: list[str] = []
    bookmarked: bool = False
    mentions: list[str] = []  # public display names of readers named with @


class PostOut(Engagement):
    id: uuid.UUID
    article_id: uuid.UUID
    title: str | None  # None when deleted, hidden or removed
    body: str | None
    author: AuthorOut | None
    created_at: datetime
    edited_at: datetime | None = None
    status: Literal["ok", "deleted", "hidden", "removed"]
    score: int
    my_vote: int = 0
    comment_count: int = 0
    is_mine: bool = False
    follow_level: Literal["all", "important"] | None = None  # how I follow this discussion, if I do
    last_activity_at: datetime | None = None


class CommentOut(Engagement):
    id: uuid.UUID
    post_id: uuid.UUID
    parent_id: uuid.UUID | None
    depth: int
    body: str | None
    author: AuthorOut | None
    created_at: datetime
    edited_at: datetime | None = None
    status: Literal["ok", "deleted", "hidden", "removed"]
    score: int
    my_vote: int = 0
    is_mine: bool = False
    can_reply: bool = False
    replies: list["CommentOut"] = []


class PostPage(BaseModel):
    items: list[PostOut]
    next_cursor: str | None
    total: int


class CommentPage(BaseModel):
    items: list[CommentOut]  # top-level comments, each with its replies
    next_cursor: str | None
    total: int  # comments on the post that are still visible


class VoteOut(BaseModel):
    score: int
    my_vote: int


class ReportOut(BaseModel):
    reported: bool = True


class ModerationItem(BaseModel):
    kind: Literal["post", "comment"]
    id: uuid.UUID
    post_id: uuid.UUID
    article_id: uuid.UUID
    text: str  # the original text, visible to moderators even while hidden
    author: str | None
    status: str
    reports: int
    reasons: dict[str, int]
    created_at: datetime


CommentOut.model_rebuild()
