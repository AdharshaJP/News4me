"""country and region filters: source location, story places, reader country (additive)

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("news_sources", sa.Column("country", sa.String(length=2), nullable=True))
    op.add_column("news_sources", sa.Column("region", sa.String(length=40), nullable=True))
    op.add_column("news_sources", sa.Column("scope", sa.String(length=10), nullable=False, server_default="global"))
    op.create_index("ix_news_sources_country", "news_sources", ["country"])
    op.add_column("users", sa.Column("country", sa.String(length=2), nullable=True))
    op.add_column("users", sa.Column("region", sa.String(length=40), nullable=True))
    op.add_column("daily_editions", sa.Column("scope", sa.String(length=50), nullable=False, server_default=""))
    op.create_table(
        "article_countries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("region", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("basis", sa.String(length=10), nullable=False),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("article_id", "country", "region", name="uq_article_country"),
    )
    op.create_index("ix_article_countries_article_id", "article_countries", ["article_id"])
    op.create_index("ix_article_countries_place", "article_countries", ["country", "region"])


def downgrade() -> None:
    op.drop_table("article_countries")
    op.drop_column("daily_editions", "scope")
    op.drop_column("users", "region")
    op.drop_column("users", "country")
    op.drop_index("ix_news_sources_country", table_name="news_sources")
    op.drop_column("news_sources", "scope")
    op.drop_column("news_sources", "region")
    op.drop_column("news_sources", "country")
