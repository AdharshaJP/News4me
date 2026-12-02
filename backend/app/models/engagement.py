"""Reactions, bookmarks, followed discussions and @mentions on reader discussions (stage B).

Each row points at exactly one post OR one comment (check constraint), and each pair of reader and target is unique,
so the database itself refuses a double reaction, a double bookmark or a double follow.
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, uuid_pk

ONE_TARGET = "(post_id IS NOT NULL AND comment_id IS NULL) OR (post_id IS NULL AND comment_id IS NOT NULL)"


def _target_cols():
    return (
        mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=True, index=True),
        mapped_column(Uuid, ForeignKey("discussion_comments.id", ondelete="CASCADE"), nullable=True, index=True),
    )


class Reaction(Base):
    """A lightweight "this was insightful / helpful / interesting". Counted, never ranked per person."""

    __tablename__ = "discussion_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "post_id", "kind", name="uq_reaction_post"),
        UniqueConstraint("user_id", "comment_id", "kind", name="uq_reaction_comment"),
        CheckConstraint(ONE_TARGET, name="ck_reaction_one_target"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[uuid.UUID | None] = _target_cols()[0]
    comment_id: Mapped[uuid.UUID | None] = _target_cols()[1]
    kind: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = created_col()


class Bookmark(Base):
    __tablename__ = "discussion_bookmarks"
    __table_args__ = (
        UniqueConstraint("user_id", "post_id", name="uq_bookmark_post"),
        UniqueConstraint("user_id", "comment_id", name="uq_bookmark_comment"),
        CheckConstraint(ONE_TARGET, name="ck_bookmark_one_target"),
        Index("ix_bookmark_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    post_id: Mapped[uuid.UUID | None] = _target_cols()[0]
    comment_id: Mapped[uuid.UUID | None] = _target_cols()[1]
    created_at: Mapped[datetime] = created_col()


class DiscussionFollow(Base):
    """A reader following one discussion. No row means not following; `level` is 'all' replies or only 'important' ones."""

    __tablename__ = "discussion_follows"
    __table_args__ = (
        UniqueConstraint("user_id", "post_id", name="uq_discussion_follow"),
        CheckConstraint("level IN ('all', 'important')", name="ck_discussion_follow_level"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(10), default="all")
    created_at: Mapped[datetime] = created_col()


class Mention(Base):
    """Readers named with @ in a post or comment. Kept so the screen links only real readers and edits can tell who is new."""

    __tablename__ = "discussion_mentions"
    __table_args__ = (
        UniqueConstraint("user_id", "post_id", name="uq_mention_post"),
        UniqueConstraint("user_id", "comment_id", name="uq_mention_comment"),
        CheckConstraint(ONE_TARGET, name="ck_mention_one_target"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)  # the reader who was named
    post_id: Mapped[uuid.UUID | None] = _target_cols()[0]
    comment_id: Mapped[uuid.UUID | None] = _target_cols()[1]
