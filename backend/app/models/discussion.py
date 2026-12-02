"""Reader discussions, attached to a story.

Integrity lives in the database, not only in the code:
- one vote per reader per post or comment (unique key), and only +1 or -1 (check constraint)
- one report per reader per post or comment (unique key)
- a reply's parent must be a comment on the same post (composite foreign key)
- votes and reports are tied to real posts and comments by foreign keys, so none can be orphaned
Deleting a contribution removes its text but keeps the row, so replies below it keep their place.
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, uuid_pk


class DiscussionPost(Base):
    __tablename__ = "discussion_posts"
    __table_args__ = (
        Index("ix_dpost_article_created", "article_id", "created_at"),
        Index("ix_dpost_article_score", "article_id", "score"),
        Index("ix_dpost_article_relevance", "article_id", "relevance"),
        Index("ix_dpost_article_replies", "article_id", "reply_count"),
        Index("ix_dpost_article_activity", "article_id", "last_activity_at"),
        Index("ix_dpost_trend", "trend_score"),
        Index("ix_dpost_top", "top_score"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_col()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # auto-hidden after reports
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # a moderator looked; reports can't re-hide it
    removed: Mapped[bool] = mapped_column(Boolean, default=False)  # removed by a moderator
    up_count: Mapped[int] = mapped_column(Integer, default=0)
    down_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int] = mapped_column(Integer, default=0)  # up_count - down_count, kept in step atomically
    relevance: Mapped[float] = mapped_column(Float, default=0.0)  # votes blended with recency; independent of "now", so paging is stable
    reply_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # visible replies, kept in step when replies are added, deleted or hidden
    trend_score: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # "trending now": distinct readers' engagement, decayed by time; set by the ranking service
    top_score: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # the same engagement without time decay, for Top of a day / week / month
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # newest visible reply, or the post itself


class DiscussionComment(Base):
    __tablename__ = "discussion_comments"
    __table_args__ = (
        UniqueConstraint("id", "post_id", name="uq_dcomment_id_post"),
        ForeignKeyConstraint(["parent_id", "post_id"], ["discussion_comments.id", "discussion_comments.post_id"], ondelete="CASCADE", name="fk_dcomment_parent_same_post"),
        CheckConstraint("depth >= 1", name="ck_dcomment_depth"),
        Index("ix_dcomment_post_top_created", "post_id", "parent_id", "created_at"),
        Index("ix_dcomment_post_top_score", "post_id", "parent_id", "score"),
        Index("ix_dcomment_post_top_relevance", "post_id", "parent_id", "relevance"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # None = a reply to the post itself
    root_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)  # the top-level comment this one sits under (its own id if top-level)
    depth: Mapped[int] = mapped_column(Integer, default=1)
    author_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_col()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed: Mapped[bool] = mapped_column(Boolean, default=False)
    up_count: Mapped[int] = mapped_column(Integer, default=0)
    down_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int] = mapped_column(Integer, default=0)
    relevance: Mapped[float] = mapped_column(Float, default=0.0)


class PostVote(Base):
    __tablename__ = "discussion_post_votes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_post_vote"), CheckConstraint("value IN (-1, 1)", name="ck_post_vote_value"))

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    value: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = created_col()


class CommentVote(Base):
    __tablename__ = "discussion_comment_votes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_comment_vote"), CheckConstraint("value IN (-1, 1)", name="ck_comment_vote_value"))

    id: Mapped[uuid.UUID] = uuid_pk()
    comment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_comments.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    value: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = created_col()


class PostReport(Base):
    __tablename__ = "discussion_post_reports"
    __table_args__ = (UniqueConstraint("post_id", "reporter_id", name="uq_post_report"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = created_col()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommentReport(Base):
    __tablename__ = "discussion_comment_reports"
    __table_args__ = (UniqueConstraint("comment_id", "reporter_id", name="uq_comment_report"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    comment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_comments.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = created_col()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
