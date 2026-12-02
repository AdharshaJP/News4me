"""Development seed: `python -m app.seed`.

Creates sample articles (fictional wire), demo users with preferences + reading history, and
today's editions, so the app is fully usable without any external API. Safe to run repeatedly.
"""
import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.ai.factory import get_embedder
from app.core.security import hash_password
from app.core.config import get_settings
from app.db.session import dispose_engine, get_engine, get_sessionmaker
from app.models import Base
from app.models.activity import InteractionType, UserInteraction
from app.models.base import as_utc
from app.models.discussion import DiscussionPost
from app.models.article import Article
from app.models.user import User
from app.news.ingestion import IngestReport, store_articles
from app.news.sample_data import sample_articles, sample_history_articles
from app.news.sources import ensure_default_sources
from app.services import discussion_service, edition_service, preference_service, saved_service, snapshot_service, thread_service

DEMO_PASSWORD = "demo-pass-123"
# Stories each demo user follows (matched by title fragment); threads grow from the sample arcs.
DEMO_FOLLOWS = {
    "asha@news4me.dev": ["unveils Atlas-2", "schedules first crewed lunar flyby"],
}

# Summary language per demo reader (demo mode uses the hand-written sample translations).
DEMO_LANGUAGE = {
    "priya@news4me.dev": "ta",
    "vikram@news4me.dev": "hi",
}

# Reading history for the weekly report: (title fragment, days ago opened). "this" = the last 7 days, "last" = the 7 days before.
# Only added when a demo reader has too little reading in that period, so re-running the seed is safe.
DEMO_REPORT_HISTORY = {
    "asha@news4me.dev": {
        "this": [("unveils Atlas-2", 1.0), ("Cloud providers expand", 1.5), ("Rupay Labs raises", 3), ("Open-source language model", 1),
                 ("Chipmaker begins", 2.5), ("Verdant Grid", 2), ("Security researchers warn", 1.2), ("Mumbai metro", 3.5), ("Study links deep-sea", 1.1)],
        "last": [("Riverside name captain", 9), ("Tennis seed wins", 10), ("Football league announces", 11), ("Telescope team publishes", 8), ("Chennai port handles", 12)],
    },
    "sam@news4me.dev": {
        "this": [("Striker completes", 1), ("Console maker reveals", 1.5), ("Riverside edge Highlands", 2), ("Tennis star withdraws", 2.5),
                 ("Streaming service renews", 1.2), ("Festival jury awards", 3)],
        "last": [("Riverside name captain", 9), ("Tennis seed wins", 10), ("Football league announces", 11), ("Film festival announces", 12)],
    },
    "priya@news4me.dev": {
        "this": [("Monsoon withdrawal", 1), ("Study links deep-sea", 1.5), ("Astronomers detect", 2), ("Late-stage vaccine", 1.2), ("Solar installations", 2.5), ("Mumbai metro", 3)],
        "last": [("Health ministry expands", 8.5), ("River clean-up", 9.5), ("Telescope team publishes", 10), ("Chennai port handles", 12)],
    },
    "vikram@news4me.dev": {
        "this": [("Central bank holds", 3), ("Central bank signals", 1), ("Chipmaker begins", 2), ("Global stocks edge", 1.5), ("Cloud providers expand", 1.2), ("Ceasefire talks resume", 2.5)],
        "last": [("Border talks begin", 8.5), ("Chennai port handles", 11), ("Football league announces", 12)],
    },
}

# Public display names (the only names other readers see; account names and emails never appear in discussions).
DEMO_NAMES = {"asha@news4me.dev": "asha_reads", "sam@news4me.dev": "sam.sports", "priya@news4me.dev": "priya_t", "vikram@news4me.dev": "vikram_v"}

DEMO_USERS = [
    # (name, email, topics, budget, [(title fragment, interaction, hours_ago)])
    ("Asha Demo", "asha@news4me.dev", ["AI", "Technology", "Startups", "India"], 10, [
        ("unveils Atlas-2", InteractionType.READ, 26), ("Cloud providers expand", InteractionType.LIKE, 20),
        ("Rupay Labs raises", InteractionType.READ, 30), ("Rupay Labs raises", InteractionType.SAVE, 30),
        ("Open-source language model", InteractionType.OPEN, 10),
    ]),
    ("Sam Demo", "sam@news4me.dev", ["Sports", "Entertainment", "Gaming"], 5, [
        ("Striker completes", InteractionType.READ, 18), ("Console maker reveals", InteractionType.LIKE, 12),
    ]),
    ("Priya Demo", "priya@news4me.dev", ["India", "Science", "Health", "Environment"], 5, [
        ("Monsoon withdrawal", InteractionType.READ, 20), ("Study links deep-sea", InteractionType.LIKE, 15),
    ]),
    ("Vikram Demo", "vikram@news4me.dev", ["World", "Finance", "Technology"], 10, [
        ("Central bank holds", InteractionType.READ, 28), ("Chipmaker begins", InteractionType.OPEN, 9),
    ]),
]


async def _ensure_archive(db, user: User) -> None:
    """A few past papers, each built as it would have looked at the time, so the demo archive isn't empty."""
    now = datetime.now(timezone.utc)
    budget = user.default_reading_budget
    for hours in (24, 48, 72):
        as_of = now - timedelta(hours=hours)
        out = await edition_service.generate_as_of(db, user, budget, as_of)
        if out is None:  # that day already has a paper (e.g. opened earlier): archive it as it was
            out = await edition_service.existing_edition(db, user, as_of.date(), budget)
        if out is not None:
            await snapshot_service.record_open(db, user, out)


def _ensure_language(user: User) -> None:
    wanted = DEMO_LANGUAGE.get(user.email)
    if wanted and user.language == "en":
        user.language = wanted


async def _ensure_report_history(db, user: User) -> None:
    """Give the weekly report something to show. Stored directly (no preference nudges): this is demo scaffolding."""
    plan = DEMO_REPORT_HISTORY.get(user.email)
    if not plan:
        return
    now = datetime.now(timezone.utc)
    rows = (await db.execute(select(UserInteraction.article_id, UserInteraction.created_at).where(
        UserInteraction.user_id == user.id, UserInteraction.interaction_type.in_([InteractionType.OPEN, InteractionType.READ]),
        UserInteraction.created_at >= now - timedelta(days=14)))).all()
    this_n = len({a for a, ts in rows if as_utc(ts) >= now - timedelta(days=7)})
    last_n = len({a for a, ts in rows if as_utc(ts) < now - timedelta(days=7)})
    wanted = (plan["this"] if this_n < 5 else []) + (plan["last"] if last_n < 3 else [])
    for fragment, days_ago in wanted:
        art = (await db.execute(select(Article).where(Article.title.contains(fragment)))).scalars().first()
        if art is None:
            continue
        # an article cannot have been opened before it was published
        ts = min(now - timedelta(minutes=5), max(now - timedelta(days=days_ago), as_utc(art.published_at) + timedelta(minutes=10)))
        db.add(UserInteraction(user_id=user.id, article_id=art.id, interaction_type=InteractionType.OPEN, created_at=ts))
    await db.flush()


async def _ensure_discussion(db) -> None:
    """A small, civil, fictional conversation so the discussion screens have something to show. Added once."""
    users = {u.email: u for u in (await db.execute(select(User).where(User.email.in_(list(DEMO_NAMES))))).scalars()}
    for email, name in DEMO_NAMES.items():
        if email in users and not users[email].display_name:
            await discussion_service.set_display_name(db, users[email], name)
    if (await db.execute(select(func.count()).select_from(DiscussionPost))).scalar_one() or len(users) < 4:
        return
    asha, sam, priya, vikram = (users[e] for e in ("asha@news4me.dev", "sam@news4me.dev", "priya@news4me.dev", "vikram@news4me.dev"))
    pricing = (await db.execute(select(Article).where(Article.title.contains("opens Atlas-2 registration")))).scalars().first()
    corridor = (await db.execute(select(Article).where(Article.title.contains("rade corridor")))).scalars().first()
    if pricing is None or corridor is None:
        return
    post = await discussion_service.create_post(db, asha, pricing.id, "Is $20 a seat fair for small teams?",
        "The Team tier is $20 per seat per month. For a five-person startup that is $100 a month before anything else. Curious how others see it.")
    pid = post.id
    c1 = await discussion_service.create_comment(db, vikram, pid, "It depends on what it replaces. If it saves one hour a week per person, it pays for itself.", None)
    c2 = await discussion_service.create_comment(db, sam, pid, "That is a big if. The demos show tidy workflows, not messy ones.", c1.id)
    c3 = await discussion_service.create_comment(db, vikram, pid, "Fair. A trial month would settle it.", c2.id)
    await discussion_service.create_comment(db, asha, pid, "Agreed. A waitlist-only start makes that hard.", c3.id)
    c5 = await discussion_service.create_comment(db, priya, pid, "The enterprise plan is by quote, so the real comparison is unclear.", None)
    for voter, item, kind, value in ((sam, c1.id, "comment", 1), (priya, c1.id, "comment", 1), (asha, c5.id, "comment", 1), (sam, c5.id, "comment", 1),
                                     (vikram, pid, "post", 1), (sam, pid, "post", 1), (priya, pid, "post", 1), (asha, c2.id, "comment", 1), (priya, c3.id, "comment", -1)):
        await discussion_service.cast_vote(db, voter, kind, item, value)

    post2 = await discussion_service.create_post(db, vikram, corridor.id, "Will the corridor change how the smaller ports work?",
        "Six nations signing is the headline, but the detail is customs rules. I would like to know who gains at the smaller ports.")
    gone = await discussion_service.create_comment(db, sam, post2.id, "Something I wrote and then thought better of.", None)
    await discussion_service.create_comment(db, priya, post2.id, "Customs alignment usually helps the busier ports first, in my reading.", gone.id)
    await discussion_service.create_comment(db, asha, post2.id, "Implementation starts next year, so we will see.", None)
    await discussion_service.delete_item(db, sam, "comment", gone.id)
    await discussion_service.cast_vote(db, priya, "post", post2.id, 1)
    await db.flush()


async def _ensure_follows(db, user: User) -> None:
    for fragment in DEMO_FOLLOWS.get(user.email, []):
        art = (await db.execute(select(Article).where(Article.title.contains(fragment)))).scalars().first()
        if art is not None:
            await thread_service.follow(db, user, article_id=art.id)


async def seed() -> None:
    if get_settings().is_production:
        raise SystemExit("The demo seed creates accounts with a published password and fictional stories. It never runs in production.")
    if get_settings().database_url.startswith("sqlite"):  # no-Docker dev mode: no migrations needed
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    async with get_sessionmaker()() as db:
        await ensure_default_sources(db)
        report = IngestReport()
        await store_articles(db, sample_articles(), 7, get_embedder(), report)
        await db.commit()
        print(f"articles: {report.stored} new, {report.skipped_known} already present, {report.duplicates_linked} linked as duplicates")
        older = IngestReport()  # older fictional articles, only for the weekly report's "last week"
        await store_articles(db, sample_history_articles(), 5, get_embedder(), older, max_age_days=30)
        await db.commit()

    for name, email, topics, budget, history in DEMO_USERS:
        async with get_sessionmaker()() as db:
            existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if existing:
                _ensure_language(existing)
                await _ensure_follows(db, existing)
                await _ensure_archive(db, existing)
                await _ensure_report_history(db, existing)
                await db.commit()
                print(f"user {email}: exists")
                continue
            user = User(name=name, email=email, password_hash=hash_password(DEMO_PASSWORD), is_verified=True,
                        last_login_at=datetime.now(timezone.utc))
            _ensure_language(user)
            db.add(user)
            await db.flush()
            await preference_service.set_explicit_topics(db, user, topics, budget, complete_onboarding=True)
            for fragment, kind, hours_ago in history:
                art = (await db.execute(select(Article).where(Article.title.contains(fragment)))).scalars().first()
                if art is None:
                    continue
                if kind == InteractionType.SAVE:
                    await saved_service.save(db, user, art)
                else:
                    it = await preference_service.record_interaction(db, user, art, kind, 120 if kind == InteractionType.READ else None)
                    if it:
                        it.created_at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
            await _ensure_follows(db, user)
            await db.commit()
            edition = await edition_service.get_or_create(db, user)
            await snapshot_service.record_open(db, user, edition)
            await _ensure_archive(db, user)
            await _ensure_report_history(db, user)
            await db.commit()
            print(f"user {email}: created, edition of {edition.story_count} stories ready")
    async with get_sessionmaker()() as db:
        await _ensure_discussion(db)
        await db.commit()
    await dispose_engine()
    print(f"\nDemo logins (password: {DEMO_PASSWORD}):\n  asha@news4me.dev   (English)\n  sam@news4me.dev    (English)\n  priya@news4me.dev  (Tamil)\n  vikram@news4me.dev (Hindi)")


if __name__ == "__main__":
    asyncio.run(seed())
