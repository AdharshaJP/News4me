"""reactions, bookmarks, followed discussions, mentions, post activity (additive)

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

ONE_TARGET = "(post_id IS NOT NULL AND comment_id IS NULL) OR (post_id IS NULL AND comment_id IS NOT NULL)"


def _target(table: str):
    return [
        sa.Column("post_id", sa.Uuid(), nullable=True),
        sa.Column("comment_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["post_id"], ["discussion_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["comment_id"], ["discussion_comments.id"], ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.add_column("discussion_posts", sa.Column("reply_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("discussion_posts", sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True))
    # backfill from what already exists
    op.execute(
        "UPDATE discussion_posts SET reply_count = (SELECT COUNT(*) FROM discussion_comments c WHERE c.post_id = discussion_posts.id "
        "AND c.deleted_at IS NULL AND c.hidden_at IS NULL AND c.removed = false)"
    )
    op.execute(
        "UPDATE discussion_posts SET last_activity_at = COALESCE((SELECT MAX(c.created_at) FROM discussion_comments c WHERE c.post_id = discussion_posts.id "
        "AND c.deleted_at IS NULL AND c.hidden_at IS NULL AND c.removed = false), created_at)"
    )
    op.create_index("ix_dpost_article_replies", "discussion_posts", ["article_id", "reply_count"])
    op.create_index("ix_dpost_article_activity", "discussion_posts", ["article_id", "last_activity_at"])

    op.create_table(
        "discussion_reactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *_target("r"),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "post_id", "kind", name="uq_reaction_post"),
        sa.UniqueConstraint("user_id", "comment_id", "kind", name="uq_reaction_comment"),
        sa.CheckConstraint(ONE_TARGET, name="ck_reaction_one_target"),
    )
    op.create_index("ix_discussion_reactions_user_id", "discussion_reactions", ["user_id"])
    op.create_index("ix_discussion_reactions_post_id", "discussion_reactions", ["post_id"])
    op.create_index("ix_discussion_reactions_comment_id", "discussion_reactions", ["comment_id"])

    op.create_table(
        "discussion_bookmarks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *_target("b"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "post_id", name="uq_bookmark_post"),
        sa.UniqueConstraint("user_id", "comment_id", name="uq_bookmark_comment"),
        sa.CheckConstraint(ONE_TARGET, name="ck_bookmark_one_target"),
    )
    op.create_index("ix_bookmark_user_created", "discussion_bookmarks", ["user_id", "created_at"])
    op.create_index("ix_discussion_bookmarks_post_id", "discussion_bookmarks", ["post_id"])
    op.create_index("ix_discussion_bookmarks_comment_id", "discussion_bookmarks", ["comment_id"])

    op.create_table(
        "discussion_follows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["discussion_posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "post_id", name="uq_discussion_follow"),
        sa.CheckConstraint("level IN ('all', 'important')", name="ck_discussion_follow_level"),
    )
    op.create_index("ix_discussion_follows_user_id", "discussion_follows", ["user_id"])
    op.create_index("ix_discussion_follows_post_id", "discussion_follows", ["post_id"])

    op.create_table(
        "discussion_mentions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *_target("m"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "post_id", name="uq_mention_post"),
        sa.UniqueConstraint("user_id", "comment_id", name="uq_mention_comment"),
        sa.CheckConstraint(ONE_TARGET, name="ck_mention_one_target"),
    )
    op.create_index("ix_discussion_mentions_user_id", "discussion_mentions", ["user_id"])
    op.create_index("ix_discussion_mentions_post_id", "discussion_mentions", ["post_id"])
    op.create_index("ix_discussion_mentions_comment_id", "discussion_mentions", ["comment_id"])


def downgrade() -> None:
    op.drop_table("discussion_mentions")
    op.drop_table("discussion_follows")
    op.drop_table("discussion_bookmarks")
    op.drop_table("discussion_reactions")
    op.drop_index("ix_dpost_article_activity", table_name="discussion_posts")
    op.drop_index("ix_dpost_article_replies", table_name="discussion_posts")
    op.drop_column("discussion_posts", "last_activity_at")
    op.drop_column("discussion_posts", "reply_count")
