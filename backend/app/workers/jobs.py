"""Background jobs. Each opens its own DB session; none is ever run inside an HTTP request."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.logging import log_event
from app.db.session import get_sessionmaker
from app.models.activity import DailyEdition
from app.models.user import AuthToken, RefreshToken, User
from app.news.ingestion import embed_missing, ingest_all
from app.models.thread import Thread
from app.models.translation import TranslationCache
from app.services import edition_service, snapshot_service, social_service, thread_service, translation_service, trending_service

logger = logging.getLogger("news4me.worker")


async def run_ingestion() -> None:
    """Fetch -> dedupe -> embed -> store, then backfill any embeddings that failed earlier."""
    async with get_sessionmaker()() as db:
        await ingest_all(db)
    async with get_sessionmaker()() as db:
        filled = await embed_missing(db)
        if filled:
            log_event(logger, "embeddings_backfilled", count=filled)
    await update_threads()


async def update_threads() -> int:
    """Extend every followed thread with newly related articles and write their development notes.
    Threads with no followers are skipped (history is kept, maintenance stops)."""
    ids = await thread_service.followed_thread_ids()
    added = 0
    for tid in ids:
        try:
            async with get_sessionmaker()() as db:
                thread = await db.get(Thread, tid)
                if thread is not None:
                    added += await thread_service.refresh_thread(db, thread)
                    await db.commit()
        except Exception as exc:  # noqa: BLE001 - one broken thread must not block the rest
            log_event(logger, "thread_update_failed", logging.WARNING, thread_id=str(tid), error=type(exc).__name__)
    log_event(logger, "threads_updated", threads=len(ids), articles_added=added)
    return added


async def prepare_daily_editions(limit: int = 200) -> int:
    """Pre-generate today's default edition for recently active users, so opening the app is instant."""
    day = edition_service.edition_today()
    since = datetime.now(timezone.utc) - timedelta(days=14)
    made = 0
    async with get_sessionmaker()() as db:
        have = select(DailyEdition.user_id).where(DailyEdition.edition_date == day, DailyEdition.is_fallback.is_(False))
        users = (await db.execute(
            select(User).where(User.onboarded.is_(True), User.last_login_at >= since, User.id.not_in(have)).limit(limit)
        )).scalars().all()
    for u in users:
        try:
            async with get_sessionmaker()() as db:
                user = await db.get(User, u.id)
                edition = await edition_service.get_or_create(db, user)
                try:
                    await translation_service.warm(db, user, edition)  # readers who chose Tamil/Hindi open instantly
                except Exception as exc:  # noqa: BLE001 - warming is an optimisation only
                    log_event(logger, "translation_warm_failed", logging.WARNING, error=type(exc).__name__)
                await db.commit()
                made += 1
        except Exception as exc:  # noqa: BLE001 - one user's failure must not block the rest
            log_event(logger, "prepare_edition_failed", logging.WARNING, user_id=str(u.id), error=type(exc).__name__)
    log_event(logger, "editions_prepared", count=made)
    return made


async def refresh_trending() -> int:
    """Refresh trending and top scores, so quiet discussions cool down even when nobody touches them."""
    async with get_sessionmaker()() as db:
        changed = await trending_service.refresh_recent(db)
        await db.commit()
    log_event(logger, "trending_refreshed", changed=changed)
    return changed


async def prune() -> None:
    now = datetime.now(timezone.utc)
    async with get_sessionmaker()() as db:
        await db.execute(delete(RefreshToken).where(RefreshToken.expires_at < now))
        await db.execute(delete(AuthToken).where(AuthToken.expires_at < now - timedelta(days=1)))
        await db.execute(delete(DailyEdition).where(DailyEdition.edition_date < (now - timedelta(days=get_settings().archive_retention_days)).date()))
        await snapshot_service.prune(db)
        await social_service.prune_notifications(db)
        await db.execute(delete(TranslationCache).where(TranslationCache.created_at < now - timedelta(days=get_settings().archive_retention_days)))
        await db.commit()


def ingest_interval_seconds() -> int:
    return get_settings().ingest_interval_minutes * 60
