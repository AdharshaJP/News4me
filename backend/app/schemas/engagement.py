import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Reaction = Literal["insightful", "helpful", "interesting"]
FollowLevel = Literal["all", "important"]


class ReactionIn(BaseModel):
    on: bool


class ReactionOut(BaseModel):
    reactions: dict[str, int]  # how many readers gave each reaction; never who, and never totals per person
    my_reactions: list[str]


class BookmarkIn(BaseModel):
    on: bool


class BookmarkOut(BaseModel):
    bookmarked: bool


class DiscussionFollowIn(BaseModel):
    level: FollowLevel | None  # None stops following


class DiscussionFollowOut(BaseModel):
    follow_level: FollowLevel | None


class SavedItem(BaseModel):
    id: uuid.UUID
    kind: Literal["post", "comment"]
    post_id: uuid.UUID
    comment_id: uuid.UUID | None
    post_title: str
    story_title: str
    text: str  # the start of the saved words
    author: str | None  # public display name only
    created_at: datetime  # when it was saved
    link: str


class SavedPage(BaseModel):
    items: list[SavedItem]
    next_cursor: str | None
