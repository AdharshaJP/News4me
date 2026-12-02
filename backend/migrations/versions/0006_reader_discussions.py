"""reader discussions: display names, posts, comments, votes, reports (additive)

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _counters():
    return [
        sa.Column("up_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("down_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relevance", sa.Float(), nullable=False, server_default="0"),
    ]


def _moderation():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed", sa.Boolean(), nullable=False, server_default=sa.false()),
    ]


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.String(length=40), nullable=True))
    op.add_column("users", sa.Column("display_name_key", sa.String(length=40), nullable=True))
    op.add_column("users", sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_users_display_name_key", "users", ["display_name_key"], unique=True)

    op.create_table(
        "discussion_posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        *_moderation(),
        *_counters(),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_discussion_posts_article_id", "discussion_posts", ["article_id"])
    op.create_index("ix_discussion_posts_author_id", "discussion_posts", ["author_id"])
    op.create_index("ix_dpost_article_created", "discussion_posts", ["article_id", "created_at"])
    op.create_index("ix_dpost_article_score", "discussion_posts", ["article_id", "score"])
    op.create_index("ix_dpost_article_relevance", "discussion_posts", ["article_id", "relevance"])

    op.create_table(
        "discussion_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("root_id", sa.Uuid(), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        *_moderation(),
        *_counters(),
        sa.ForeignKeyConstraint(["post_id"], ["discussion_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("id", "post_id", name="uq_dcomment_id_post"),
        # a reply's parent must be a comment on the same post
        sa.ForeignKeyConstraint(["parent_id", "post_id"], ["discussion_comments.id", "discussion_comments.post_id"], ondelete="CASCADE", name="fk_dcomment_parent_same_post"),
        sa.CheckConstraint("depth >= 1", name="ck_dcomment_depth"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_discussion_comments_post_id", "discussion_comments", ["post_id"])
    op.create_index("ix_discussion_comments_root_id", "discussion_comments", ["root_id"])
    op.create_index("ix_discussion_comments_author_id", "discussion_comments", ["author_id"])
    op.create_index("ix_dcomment_post_top_created", "discussion_comments", ["post_id", "parent_id", "created_at"])
    op.create_index("ix_dcomment_post_top_score", "discussion_comments", ["post_id", "parent_id", "score"])
    op.create_index("ix_dcomment_post_top_relevance", "discussion_comments", ["post_id", "parent_id", "relevance"])

    for table, target, fk, unique, check in (
        ("discussion_post_votes", "discussion_posts", "post_id", "uq_post_vote", "ck_post_vote_value"),
        ("discussion_comment_votes", "discussion_comments", "comment_id", "uq_comment_vote", "ck_comment_vote_value"),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column(fk, sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("value", sa.SmallInteger(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint([fk], [f"{target}.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.UniqueConstraint(fk, "user_id", name=unique),  # one vote per reader per item
            sa.CheckConstraint("value IN (-1, 1)", name=check),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(f"ix_{table}_{fk}", table, [fk])
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])

    for table, target, fk, unique in (
        ("discussion_post_reports", "discussion_posts", "post_id", "uq_post_report"),
        ("discussion_comment_reports", "discussion_comments", "comment_id", "uq_comment_report"),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column(fk, sa.Uuid(), nullable=False),
            sa.Column("reporter_id", sa.Uuid(), nullable=False),
            sa.Column("reason", sa.String(length=24), nullable=False),
            sa.Column("note", sa.String(length=300), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint([fk], [f"{target}.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
            sa.UniqueConstraint(fk, "reporter_id", name=unique),  # one report per reader per item
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(f"ix_{table}_{fk}", table, [fk])
        op.create_index(f"ix_{table}_reporter_id", table, ["reporter_id"])


def downgrade() -> None:
    for table in ("discussion_comment_reports", "discussion_post_reports", "discussion_comment_votes", "discussion_post_votes", "discussion_comments", "discussion_posts"):
        op.drop_table(table)
    op.drop_index("ix_users_display_name_key", table_name="users")
    op.drop_column("users", "is_admin")
    op.drop_column("users", "display_name_key")
    op.drop_column("users", "display_name")
