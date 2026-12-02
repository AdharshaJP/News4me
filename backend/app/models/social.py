"""Following other readers, and the notifications that follow from it.

- One follow per pair of readers (unique key); nobody can follow themselves (check constraint).
- The per-person "notify me" switch lives on the follow row itself, so unfollowing someone removes it automatically.
- A notification only points at a post or comment; its text is built when it is shown, so deleted, hidden or removed
  content simply stops appearing. One notification per reader per event (unique dedupe key).
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, uuid_pk


class UserFollow(Base):
    __tablename__ = "user_follows"
    __table_args__ = (
        UniqueConstraint("follower_id", "followee_id", name="uq_user_follow"),
        CheckConstraint("follower_id <> followee_id", name="ck_no_self_follow"),
        Index("ix_follow_followee_created", "followee_id", "created_at"),
        Index("ix_follow_follower_created", "follower_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    follower_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    followee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    notify: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")  # this person's activity -> my notifications
    created_at: Mapped[datetime] = created_col()


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_notification_event"),
        Index("ix_notification_user_created", "user_id", "created_at"),
        Index("ix_notification_user_unread", "user_id", "read_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))  # the recipient
    kind: Mapped[str] = mapped_column(String(24))  # follow_post | (later) mention, reply, ...
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    post_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=True, index=True)
    comment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("discussion_comments.id", ondelete="CASCADE"), nullable=True, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = created_col()
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationPreference(Base):
    """A reader's switch for one kind of notification. No row means the default for that kind."""

    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("user_id", "kind", name="uq_notification_pref"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    enabled: Mapped[bool] = mapped_column(Boolean)
