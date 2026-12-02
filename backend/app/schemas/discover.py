from typing import Literal

from pydantic import BaseModel

from app.schemas.discussion import PostOut

Mode = Literal["trending", "top", "active", "discussed"]
Period = Literal["day", "week", "month"]
FeedSort = Literal["latest", "active", "relevant"]


class DiscoverItem(BaseModel):
    post: PostOut
    story_title: str
    category: str | None
    why: list[str] = []  # in the Following feed: display names of the people you follow who took part


class DiscoverPage(BaseModel):
    items: list[DiscoverItem]
    next_cursor: str | None
