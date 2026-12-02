import uuid
from datetime import datetime

from pydantic import BaseModel


class ArticleBrief(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    title: str
    description: str | None = None
    source_name: str
    url: str
    image_url: str | None = None
    category: str | None = None
    published_at: datetime
    coverage_count: int = 1
    title_language: str = "en"  # language the headline is shown in
    original_title: str | None = None  # the publisher's wording, set only when the headline was translated


class OtherCoverage(BaseModel):
    source_name: str
    title: str
    url: str


class ThreadRef(BaseModel):
    id: uuid.UUID
    title: str


class ArticleDetail(ArticleBrief):
    author: str | None = None
    ai_summary: str | None = None
    summary_is_ai: bool = False
    topics: list[str] = []
    reasons: list[str] = []
    related: list[ArticleBrief] = []
    other_coverage: list[OtherCoverage] = []
    is_saved: bool = False
    reaction: str | None = None  # LIKE | DISLIKE | None
    thread: ThreadRef | None = None  # a thread you follow that contains this article
    summary_language: str = "en"
    summary_translated_by: str | None = None  # ai | sample | None
    summary_translation_failed: bool = False


class ArticlePage(BaseModel):
    items: list[ArticleBrief]
    page: int
    page_size: int
    has_more: bool
    query: str | None = None
    mode: str | None = None
