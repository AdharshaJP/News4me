"""story threads (additive: new tables only, no changes to existing ones)

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "threads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("seed_article_id", sa.Uuid(), nullable=False),
        sa.Column("last_development_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["seed_article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_threads_last_development_at", "threads", ["last_development_at"])
    op.create_table(
        "thread_articles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["thread_id"], ["threads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", "article_id", name="uq_thread_article"),
    )
    op.create_index("ix_thread_articles_thread_id", "thread_articles", ["thread_id"])
    op.create_index("ix_thread_articles_article_id", "thread_articles", ["article_id"])
    op.create_table(
        "thread_developments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("previous_article_id", sa.Uuid(), nullable=False),
        sa.Column("has_change", sa.Boolean(), nullable=False),
        sa.Column("what_changed", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["thread_id"], ["threads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["previous_article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", "article_id", name="uq_thread_development"),
    )
    op.create_index("ix_thread_developments_thread_id", "thread_developments", ["thread_id"])
    op.create_index("ix_thread_developments_article_id", "thread_developments", ["article_id"])
    op.create_table(
        "user_thread_follows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("followed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "thread_id", name="uq_user_thread"),
    )
    op.create_index("ix_user_thread_follows_user_id", "user_thread_follows", ["user_id"])
    op.create_index("ix_user_thread_follows_thread_id", "user_thread_follows", ["thread_id"])


def downgrade() -> None:
    op.drop_table("user_thread_follows")
    op.drop_table("thread_developments")
    op.drop_table("thread_articles")
    op.drop_table("threads")
