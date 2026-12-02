import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.db.types import Vector
from app.models.base import Base, created_col, updated_col, uuid_pk

EMBEDDING_DIM = get_settings().embedding_dim


class NewsSource(Base):
    """Configurable ingestion source. kind: rss | newsapi."""

    __tablename__ = "news_sources"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="rss")
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Where the outlet reports from. scope: global (world wire) | national (one country) | regional (one state/city)
    # | mixed (based in a country but publishes the world wire, so only places named in a story count).
    country: Mapped[str | None] = mapped_column(String(2), nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(40), nullable=True)
    scope: Mapped[str] = mapped_column(String(10), default="global", server_default="global")
    priority: Mapped[int] = mapped_column(Integer, default=5)  # 1 (low) .. 10 (high)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = created_col()


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str] = mapped_column(String(600))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)  # excerpt only; we link out to the original
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    source_name: Mapped[str] = mapped_column(String(160), index=True)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    author: Mapped[str | None] = mapped_column(String(300), nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fetched_at: Mapped[datetime] = created_col()
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    source_priority: Mapped[int] = mapped_column(Integer, default=5)
    # Story clustering: duplicate_of_id points at the canonical article of the same story.
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("articles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    coverage_count: Mapped[int] = mapped_column(Integer, default=1)  # canonical + duplicates
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = created_col()
    updated_at: Mapped[datetime] = updated_col()


class ArticleEmbedding(Base):
    __tablename__ = "article_embeddings"

    id: Mapped[uuid.UUID] = uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), unique=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = created_col()


class ArticleTopic(Base):
    __tablename__ = "article_topics"
    __table_args__ = (UniqueConstraint("article_id", "topic", name="uq_article_topic"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(64), index=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)


class ArticleCountry(Base):
    """Which country (and, for India, which state/city) a story is about. region '' means the country as a whole."""

    __tablename__ = "article_countries"
    __table_args__ = (
        UniqueConstraint("article_id", "country", "region", name="uq_article_country"),
        Index("ix_article_countries_place", "country", "region"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    country: Mapped[str] = mapped_column(String(2))
    region: Mapped[str] = mapped_column(String(40), default="", server_default="")
    basis: Mapped[str] = mapped_column(String(10), default="mentioned")  # outlet | mentioned
