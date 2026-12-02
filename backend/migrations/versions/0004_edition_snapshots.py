"""edition archive snapshots (additive: one new table)

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "edition_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("edition_date", sa.Date(), nullable=False),
        sa.Column("reading_budget", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "edition_date", "reading_budget", "version", name="uq_edition_snapshot"),
    )
    op.create_index("ix_edition_snapshots_user_id", "edition_snapshots", ["user_id"])
    op.create_index("ix_edition_snapshots_edition_date", "edition_snapshots", ["edition_date"])


def downgrade() -> None:
    op.drop_table("edition_snapshots")
