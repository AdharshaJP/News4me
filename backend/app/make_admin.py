"""Make a reader a moderator: `python -m app.make_admin someone@example.com` (add --remove to undo).

Moderators can review discussion items that readers reported. There is no sign-up path to this: it is a deliberate,
operator-only step.
"""
import asyncio
import sys

from sqlalchemy import select

from app.db.session import dispose_engine, get_sessionmaker
from app.models.user import User


async def main(email: str, remove: bool) -> int:
    async with get_sessionmaker()() as db:
        user = (await db.execute(select(User).where(User.email == email.strip().lower()))).scalar_one_or_none()
        if user is None:
            print(f"No account with the email {email}.")
            return 1
        user.is_admin = not remove
        await db.commit()
        print(f"{user.email} is {'no longer' if remove else 'now'} a moderator.")
    await dispose_engine()
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print("Usage: python -m app.make_admin <email> [--remove]")
        sys.exit(2)
    sys.exit(asyncio.run(main(args[0], "--remove" in sys.argv)))
