import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.schemas.news import ArticleBrief


class ThreadNote(BaseModel):
    yesterday: str = ""  # what was previously known
    today: str = ""
    new: str = ""  # what is genuinely new
    still_unclear: str = ""
    ai_generated: bool = False


class TimelineItem(BaseModel):
    article: ArticleBrief
    note: ThreadNote | None = None  # None => nothing materially new, or the first article
    significant: bool = False
    is_new: bool = False  # added since you last looked (shown as quiet text, never a badge)


class ThreadHeader(BaseModel):
    article: ArticleBrief
    note: ThreadNote


class ThreadSummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    last_updated: datetime
    article_count: int
    latest_article: ArticleBrief
    open_questions: list[str] = []
    has_new: bool = False
    followed_at: datetime


class ThreadDetailOut(ThreadSummaryOut):
    header: ThreadHeader | None = None
    timeline: list[TimelineItem]


class FollowIn(BaseModel):
    article_id: uuid.UUID | None = None
    query: str | None = Field(default=None, min_length=2, max_length=200)

    @model_validator(mode="after")
    def _one_of(self):
        if (self.article_id is None) == (self.query is None):
            raise ValueError("Provide either article_id or query.")
        return self


class FollowOut(BaseModel):
    thread: ThreadSummaryOut
    newly_followed: bool
    message: str
