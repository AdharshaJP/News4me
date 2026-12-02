import uuid
from datetime import date

from pydantic import BaseModel


class TopicReading(BaseModel):
    topic: str
    count: int  # stories opened this week (a plain count, not a score)
    amount: str  # most | a good share | some | a little


class ReadingSection(BaseModel):
    headline: str
    topics: list[TopicReading]


class Shift(BaseModel):
    topic: str
    direction: str  # more | less | new | dropped
    this_week: int
    last_week: int
    text: str


class ShiftSection(BaseModel):
    headline: str
    items: list[Shift]


class Driver(BaseModel):
    kind: str  # followed_story | follow_up | beyond_bubble | followed_topic | learned_interest | widely_reported
    count: int
    text: str


class EditionSection(BaseModel):
    headline: str
    editions: int
    stories: int
    drivers: list[Driver]
    followed_topics: list[str]


class SourceCount(BaseModel):
    name: str
    count: int


class SourceSection(BaseModel):
    headline: str
    outlets: int
    verdict: str  # wide | balanced | narrow
    top: list[SourceCount]


class BlindSpotStory(BaseModel):
    id: uuid.UUID
    title: str
    source_name: str


class BlindSpot(BaseModel):
    topic: str
    shown: int  # big stories about the topic in your editions
    opened: int
    text: str
    examples: list[BlindSpotStory]


class BlindSpotSection(BaseModel):
    headline: str
    note: str
    items: list[BlindSpot]


class WeeklyReport(BaseModel):
    period_start: date
    period_end: date
    status: str  # ok | not_enough
    opened: int  # stories opened in the period
    min_required: int
    message: str | None = None  # plain explanation when there is not enough reading yet
    reading: ReadingSection | None = None
    shifts: ShiftSection | None = None
    edition: EditionSection | None = None
    sources: SourceSection | None = None
    blind_spots: BlindSpotSection | None = None
