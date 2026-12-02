"""summary language, summary source, translation cache (additive)

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("language", sa.String(length=2), nullable=False, server_default="en"))
    op.add_column("edition_stories", sa.Column("summary_source", sa.String(length=12), nullable=True))
    op.create_table(
        "translation_cache",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_hash", "language", name="uq_translation"),
    )
    op.create_index("ix_translation_cache_source_hash", "translation_cache", ["source_hash"])


def downgrade() -> None:
    op.drop_table("translation_cache")
    op.drop_column("edition_stories", "summary_source")
    op.drop_column("users", "language")
