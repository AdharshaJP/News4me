"""Public reader profiles, following and notifications. Nothing here ever carries an email, an account name or an internal id."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AvatarOut(BaseModel):
    initial: str
    color: str  # one of a few ink colours; the app draws the avatar, so there is no image to host or moderate


class ReaderCard(BaseModel):
    name: str
    avatar: AvatarOut
    bio: str | None = None
    is_you: bool = False
    i_follow: bool = False
    notify: bool | None = None  # my switch for this person; only when I follow them
    follows_me: bool = False


class ReaderPage(BaseModel):
    items: list[ReaderCard]
    next_cursor: str | None = None


class Mutual(BaseModel):
    count: int = 0
    names: list[str] = []  # up to three


class ProfileActivity(BaseModel):
    kind: str  # post | comment
    post_id: uuid.UUID
    comment_id: uuid.UUID | None = None
    text: str  # the post's title, or the start of the comment
    story_title: str
    created_at: datetime
    score: int
    replies: int = 0


class ProfileOut(BaseModel):
    name: str
    avatar: AvatarOut
    bio: str | None = None
    joined: datetime
    followers: int
    following: int
    posts: int  # public discussion posts
    is_you: bool = False
    i_follow: bool = False
    notify: bool | None = None
    follows_me: bool = False
    mutual: Mutual = Mutual()
    recent: list[ProfileActivity] = []


class FollowIn(BaseModel):
    notify: bool = True


class NotifyIn(BaseModel):
    notify: bool


class FollowState(BaseModel):
    name: str
    i_follow: bool
    notify: bool | None = None
    followers: int


class ProfileIn(BaseModel):
    bio: str | None = Field(default=None, max_length=400)
    avatar_color: str | None = None


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    actor: ReaderCard | None
    story_title: str
    post_id: uuid.UUID
    post_title: str
    comment_id: uuid.UUID | None = None
    created_at: datetime
    read: bool
    link: str  # where it opens, inside the app


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None = None
    unread: int = 0


class NotificationCategory(BaseModel):
    kind: str
    label: str
    description: str
    enabled: bool
    default: bool


class PreferenceIn(BaseModel):
    kind: str
    enabled: bool
