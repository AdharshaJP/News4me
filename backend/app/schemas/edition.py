import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.news import ArticleBrief
from app.schemas.personalization import Budget


class WhatChanged(BaseModel):
    previous_article_id: uuid.UUID | None = None
    previous_title: str | None = None
    yesterday: str = ""
    today: str = ""
    new: str = ""
    still_unclear: str = ""
    ai_generated: bool = False
    thread_id: uuid.UUID | None = None  # set when this update comes from a thread the reader follows
    thread_title: str | None = None
    language: str = "en"  # language the four texts are shown in


class StoryOut(BaseModel):
    id: uuid.UUID
    section: str
    position: int
    story_type: str | None = None
    summary: str | None = None
    why_it_matters: str | None = None
    why_recommended: str | None = None
    summary_source: str | None = None  # publisher | ai | None (unknown: older editions)
    summary_language: str = "en"  # language the summary / why-it-matters are shown in
    translated_by: str | None = None  # ai | sample (demo) | None (original English)
    translation_failed: bool = False  # the reader asked for another language but this card is shown in English
    reasons: list[str] = []
    what_changed: WhatChanged | None = None
    article: ArticleBrief
    related: list[ArticleBrief] = []


class SectionOut(BaseModel):
    section: str
    title: str
    stories: list[StoryOut]


class EditionOut(BaseModel):
    id: uuid.UUID
    edition_date: date
    reading_budget: int
    generated_at: datetime
    version: int
    is_fallback: bool = False
    notice: str | None = None
    scope: str = ""  # '' Global | 'IN' | 'IN:tamil-nadu' -- the place this paper was built for
    language: str = "en"  # the reader's requested summary language
    translation_status: str = "off"  # off | ok | partial | unavailable
    story_count: int
    sections: list[SectionOut]


class GenerateEditionIn(BaseModel):
    budget: Budget | None = None
    force: bool = Field(default=False, description="Regenerate even if today's edition exists")
