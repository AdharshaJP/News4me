from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.activity import InteractionType
from app.news.topics import TOPICS

Budget = Literal[2, 5, 10, 20]


def normalize_topic(t: str) -> str:
    match = next((x for x in TOPICS if x.lower() == t.strip().lower()), None)
    if match is None:
        raise ValueError(f"Unknown topic '{t}'.")
    return match


class PreferencesPut(BaseModel):
    topics: list[str] = Field(max_length=len(TOPICS))
    reading_budget: Budget | None = None
    complete_onboarding: bool = False

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(normalize_topic(t) for t in v))


class TopicIn(BaseModel):
    topic: str

    @field_validator("topic")
    @classmethod
    def _topic(cls, v: str) -> str:
        return normalize_topic(v)


class ReadingBudgetIn(BaseModel):
    reading_budget: Budget


class InterestOut(BaseModel):
    topic: str
    score: float  # 0..1 effective strength
    source: str  # ONBOARDING | MANUAL | BEHAVIOR
    trending_up: bool = False


class PreferencesOut(BaseModel):
    interests: list[InterestOut]
    available_topics: list[str]
    reading_budget: int
    onboarded: bool


class PersonalizationOut(PreferencesOut):
    recently_explored: list[str]
    interactions_count: int


class InteractionIn(BaseModel):
    article_id: str
    interaction_type: InteractionType
    reading_duration: int | None = Field(default=None, ge=0, le=86400)
