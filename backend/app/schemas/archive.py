from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.edition import EditionOut


class ArchiveVersion(BaseModel):
    version: int
    kind: str  # "printed" (first copy that day) | "reprint"
    generated_at: datetime  # the client renders this as "Printed 8:00 AM" / "Reprint 2:15 PM" in local time


class ArchiveLength(BaseModel):
    budget: int
    label: str  # "10-minute edition"
    versions: list[ArchiveVersion]  # oldest first


class ArchiveDayEntry(BaseModel):
    date: date
    budgets: list[int]
    story_count: int  # of the reader's default length when available
    versions: int  # total snapshots that day


class ArchiveMonth(BaseModel):
    month: str  # YYYY-MM
    today: date  # server edition date, so the client can offer "Yesterday's paper" without timezone guesswork
    retention_days: int
    days: list[ArchiveDayEntry]


class ArchiveDay(BaseModel):
    date: date
    budget: int
    version: int
    kind: str
    retention_days: int
    available: list[ArchiveLength]
    edition: EditionOut
