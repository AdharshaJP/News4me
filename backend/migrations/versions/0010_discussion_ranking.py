"""trending and top scores on discussion posts (additive)

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("discussion_posts", sa.Column("trend_score", sa.Float(), nullable=False, server_default="0"))
    op.add_column("discussion_posts", sa.Column("top_score", sa.Float(), nullable=False, server_default="0"))
    op.create_index("ix_dpost_trend", "discussion_posts", ["trend_score"])
    op.create_index("ix_dpost_top", "discussion_posts", ["top_score"])


def downgrade() -> None:
    op.drop_index("ix_dpost_top", table_name="discussion_posts")
    op.drop_index("ix_dpost_trend", table_name="discussion_posts")
    op.drop_column("discussion_posts", "top_score")
    op.drop_column("discussion_posts", "trend_score")
