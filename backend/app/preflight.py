"""`python -m app.preflight` lists what still stands between the current settings and database and a production launch.

It only reads. Exit status 0 means nothing was found. Settings are judged as if APP_ENV=production.
"""
import asyncio

from sqlalchemy import text

from app import demo_data
from app.core.config import get_settings
from app.db.session import dispose_engine, get_sessionmaker


async def problems() -> list[str]:
    s = get_settings().model_copy(update={"app_env": "production"})
    out = s.production_problems()
    if s.app_env != get_settings().app_env:
        out.insert(0, "APP_ENV is not 'production'.")
    if not s.redis_url:
        out.append("REDIS_URL is empty: rate limits would be counted separately in each process.")
    try:
        async with get_sessionmaker()() as db:
            found = await demo_data.count(db)
            if found["accounts"]:
                out.append(f"{found['accounts']} demo account(s) with a published password are in the database.")
            if found["articles"]:
                out.append(f"{found['articles']} fictional sample stories are in the database.")
            if not s.database_url.startswith("sqlite"):
                if (await db.execute(text("select 1 from alembic_version"))).first() is None:
                    out.append("The database has no schema yet. Run `alembic upgrade head`.")
    except Exception as exc:  # noqa: BLE001 - report, never print the connection string
        out.append(f"The database could not be read ({type(exc).__name__}).")
    finally:
        await dispose_engine()
    return out


def main() -> None:
    found = asyncio.run(problems())
    if not found:
        print("No problems found.")
        return
    print("Not ready for production:")
    for p in found:
        print(f"- {p}")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
