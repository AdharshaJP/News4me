"""Cache of validated translations, keyed by the English text so identical sentences are translated once
and shared across users. Only translations that passed validation are ever stored."""
import uuid
from datetime import datetime

from sqlalchemy import String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_col, uuid_pk


class TranslationCache(Base):
    __tablename__ = "translation_cache"
    __table_args__ = (UniqueConstraint("source_hash", "language", name="uq_translation"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    source_hash: Mapped[str] = mapped_column(String(64), index=True)  # sha256 of the English text
    language: Mapped[str] = mapped_column(String(2))
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = created_col()
