import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, StrEnum, created_col, uuid_pk


class InteractionType(StrEnum):
    OPEN = "OPEN"
    READ = "READ"
    SAVE = "SAVE"
    LIKE = "LIKE"
    DISLIKE = "DISLIKE"
    SKIP = "SKIP"
    SHARE = "SHARE"
    FOLLOW = "FOLLOW"  # following a story thread


class UserInteraction(Base):
    __tablename__ = "user_interactions"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    interaction_type: Mapped[InteractionType] = mapped_column(Enum(InteractionType, native_enum=False, length=16))
    reading_duration: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    created_at: Mapped[datetime] = created_col()


class SavedArticle(Base):
    __tablename__ = "saved_articles"
    __table_args__ = (UniqueConstraint("user_id", "article_id", name="uq_saved"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = created_col()


class Section(StrEnum):
    MAIN_STORY = "MAIN_STORY"
    YOUR_INTERESTS = "YOUR_INTERESTS"
    WHAT_CHANGED = "WHAT_CHANGED"
    QUICK_READS = "QUICK_READS"
    BEYOND_YOUR_BUBBLE = "BEYOND_YOUR_BUBBLE"


class DailyEdition(Base):
    __tablename__ = "daily_editions"
    __table_args__ = (UniqueConstraint("user_id", "edition_date", "reading_budget", name="uq_edition"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    edition_date: Mapped[date] = mapped_column(Date, index=True)
    reading_budget: Mapped[int] = mapped_column(Integer, default=10)
    generated_at: Mapped[datetime] = created_col()
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    notice: Mapped[str | None] = mapped_column(String(300), nullable=True)
    scope: Mapped[str] = mapped_column(String(50), default="", server_default="")  # '' Global | 'IN' | 'IN:tamil-nadu'


class EditionStory(Base):
    __tablename__ = "edition_stories"

    id: Mapped[uuid.UUID] = uuid_pk()
    edition_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("daily_editions.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"))
    section: Mapped[Section] = mapped_column(Enum(Section, native_enum=False, length=24))
    position: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    why_it_matters: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_source: Mapped[str | None] = mapped_column(String(12), nullable=True)  # publisher | ai | NULL (unknown, older rows)
    why_recommended: Mapped[str | None] = mapped_column(Text, nullable=True)  # one human-readable sentence
    reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)  # ["You follow AI", ...]
    story_type: Mapped[str | None] = mapped_column(String(32), nullable=True)  # lead | standard | brief | update | outside
    what_changed: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    related_article_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = created_col()

