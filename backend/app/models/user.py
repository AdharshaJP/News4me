import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, StrEnum, created_col, updated_col, uuid_pk


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # null for OAuth-only accounts
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    onboarded: Mapped[bool] = mapped_column(Boolean, default=False)
    default_reading_budget: Mapped[int] = mapped_column(Integer, default=10)
    appearance: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # newspaper theme/layout/text size
    language: Mapped[str] = mapped_column(String(2), default="en", server_default="en")  # summary language: en | ta | hi
    display_name: Mapped[str | None] = mapped_column(String(40), nullable=True)  # the only name shown in discussions
    display_name_key: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True, index=True)  # case-folded, so names are unique
    bio: Mapped[str | None] = mapped_column(String(160), nullable=True)  # shown on the public profile
    avatar_color: Mapped[str | None] = mapped_column(String(12), nullable=True)  # one of a few ink colours; null = chosen from the name
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)  # null = Global (no country filter)
    region: Mapped[str | None] = mapped_column(String(40), nullable=True)  # state/city slug within the country
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # may review reported discussion items
    created_at: Mapped[datetime] = created_col()
    updated_at: Mapped[datetime] = updated_col()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def google_only(self) -> bool:
        """No password of ours: they sign in with Google."""
        return self.password_hash is None


class PreferenceSource(StrEnum):
    ONBOARDING = "ONBOARDING"
    BEHAVIOR = "BEHAVIOR"
    MANUAL = "MANUAL"


class UserPreference(Base):
    """effective score = clamp(preference_score + decayed learned_delta, 0, 1)."""

    __tablename__ = "user_preferences"
    __table_args__ = (UniqueConstraint("user_id", "topic", name="uq_user_topic"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(64))
    preference_score: Mapped[float] = mapped_column(Float, default=0.0)
    learned_delta: Mapped[float] = mapped_column(Float, default=0.0)
    learned_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[PreferenceSource] = mapped_column(Enum(PreferenceSource, native_enum=False, length=16))
    created_at: Mapped[datetime] = created_col()
    updated_at: Mapped[datetime] = updated_col()


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    jti_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created_col()


class AuthTokenPurpose(StrEnum):
    VERIFY_EMAIL = "VERIFY_EMAIL"
    RESET_PASSWORD = "RESET_PASSWORD"


class AuthToken(Base):
    """One-time tokens for email verification and password reset (stored hashed)."""

    __tablename__ = "auth_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[AuthTokenPurpose] = mapped_column(Enum(AuthTokenPurpose, native_enum=False, length=24))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created_col()
