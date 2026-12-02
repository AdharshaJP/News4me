"""Immutable archive of editions a reader actually opened.

A snapshot is a frozen copy of the edition exactly as it was shown (headlines, summaries, reasons, links),
so it never changes when articles are later updated or deleted. There is no update path for this table.
"""
import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Date, ForeignKey, Integer, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, uuid_pk


class EditionSnapshot(Base):
    __tablename__ = "edition_snapshots"
    __table_args__ = (UniqueConstraint("user_id", "edition_date", "reading_budget", "version", name="uq_edition_snapshot"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    edition_date: Mapped[date] = mapped_column(Date, index=True)
    reading_budget: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSON)  # the serialized EditionOut, frozen
    created_at: Mapped[datetime] = created_col()  # when it was first opened
