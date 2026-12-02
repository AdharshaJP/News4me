"""`python -m app.remove_demo` shows the demo content in the configured database; `--yes` removes it.

Removes the demo accounts (and what belongs to them) and the fictional sample stories. Discussions attached to a fictional
story are removed with it, including any that real accounts wrote there. This cannot be undone: take a backup first.
"""
import asyncio
import sys

from sqlalchemy import delete, select

from app import demo_data
from app.db.session import dispose_engine, get_sessionmaker
from app.models.article import Article
from app.models.user import User
from app.services import account_service


async def run(apply: bool) -> None:
    async with get_sessionmaker()() as db:
        found = await demo_data.count(db)
        print(f"demo accounts: {found['accounts']}\nfictional stories: {found['articles']}\ndiscussions on those stories: {found['discussions_on_those_articles']}")
        if not apply:
            print("\nNothing was changed. Back up the database, then run again with --yes to remove them.")
        else:
            ids = list((await db.execute(select(User.id).where(demo_data.DEMO_ACCOUNTS))).scalars())
            for user_id in ids:
                await account_service.erase_account(db, await db.get(User, user_id))
            await db.execute(delete(Article).where(demo_data.DEMO_ARTICLES))
            await db.commit()
            print("\nRemoved.")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(run("--yes" in sys.argv[1:]))
