"""Story threads: shared, public records of an ongoing story. Follows are per-user.

Additive by design: a future `merged_into_thread_id` column (with a redirect) can be added
without rewriting any of these tables.
"""
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, updated_col, uuid_pk


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str] = mapped_column(String(120))  # system-generated only; never user-editable
    seed_article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"))
    last_development_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = created_col()
    updated_at: Mapped[datetime] = updated_col()


class ThreadArticle(Base):
    __tablename__ = "thread_articles"
    __table_args__ = (UniqueConstraint("thread_id", "article_id", name="uq_thread_article"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    thread_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    similarity: Mapped[float] = mapped_column(Float, default=1.0)
    added_at: Mapped[datetime] = created_col()


class ThreadDevelopment(Base):
    """What changed between the previous member article and this one. Generated once, then cached."""

    __tablename__ = "thread_developments"
    __table_args__ = (UniqueConstraint("thread_id", "article_id", name="uq_thread_development"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    thread_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    previous_article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"))
    has_change: Mapped[bool] = mapped_column(Boolean, default=False)  # False => nothing materially new
    what_changed: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = created_col()


class UserThreadFollow(Base):
    __tablename__ = "user_thread_follows"
    __table_args__ = (UniqueConstraint("user_id", "thread_id", name="uq_user_thread"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    thread_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    followed_at: Mapped[datetime] = created_col()
    last_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
