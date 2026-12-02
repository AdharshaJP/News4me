"""Telling demo content apart from real content, so it never reaches real readers.

The seeded accounts all use @news4me.dev and a published password; the bundled sample stories all point at example.com.
"""
from sqlalchemy import func, select

from app.models.article import Article
from app.models.discussion import DiscussionPost
from app.models.user import User

DEMO_ACCOUNTS = User.email.like("%@news4me.dev")
DEMO_ARTICLES = Article.url.like("https://example.com/%")


async def count(db) -> dict[str, int]:
    async def n(stmt) -> int:
        return (await db.execute(stmt)).scalar_one()

    return {
        "accounts": await n(select(func.count()).select_from(User).where(DEMO_ACCOUNTS)),
        "articles": await n(select(func.count()).select_from(Article).where(DEMO_ARTICLES)),
        "discussions_on_those_articles": await n(select(func.count()).select_from(DiscussionPost).join(Article, Article.id == DiscussionPost.article_id).where(DEMO_ARTICLES)),
    }


async def refuse_demo_accounts_in_production(db) -> None:
    found = (await count(db))["accounts"]
    if found:
        raise RuntimeError(f"Refusing to start in production: {found} demo account(s) with a published password are in this database. "
                           "Use a clean database, or run `python -m app.remove_demo` to see and remove them.")
