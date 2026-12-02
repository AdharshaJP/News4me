"""Archive of past editions.

Rules (decided with the product owner):
- A snapshot is written when a reader OPENS an edition, never when one is merely generated, so background
  pre-generation never fills the archive and only the lengths a reader actually opened are kept.
- Every version is kept (the first is "printed", later ones are "reprints"); snapshots are immutable.
- Reprints are capped per user per day; retention applies to all versions.
- Fallback ("latest stories") editions and empty editions are not archived: they are not the reader's paper.
"""
import logging
import uuid
from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import log_event
from app.models.archive import EditionSnapshot
from app.models.user import User
from app.schemas.archive import ArchiveDay, ArchiveDayEntry, ArchiveLength, ArchiveMonth, ArchiveVersion
from app.schemas.edition import EditionOut
from app.services import edition_service

logger = logging.getLogger(__name__)


class ReprintLimitError(Exception):
    pass


def retention_days() -> int:
    return get_settings().archive_retention_days


async def record_open(db: AsyncSession, user: User, edition: EditionOut) -> bool:
    """Idempotently freeze an opened edition. Returns True if a new snapshot was written."""
    if edition.is_fallback or edition.story_count == 0:
        return False
    exists = (await db.execute(select(EditionSnapshot.id).where(
        EditionSnapshot.user_id == user.id, EditionSnapshot.edition_date == edition.edition_date,
        EditionSnapshot.reading_budget == edition.reading_budget, EditionSnapshot.version == edition.version))).first()
    if exists:
        return False
    try:
        async with db.begin_nested():
            db.add(EditionSnapshot(user_id=user.id, edition_date=edition.edition_date, reading_budget=edition.reading_budget,
                                   version=edition.version, content=edition.model_dump(mode="json")))
            await db.flush()
    except IntegrityError:  # opened twice at once; the other request won
        return False
    return True


async def reprints_on(db: AsyncSession, user_id: uuid.UUID, day: date) -> int:
    """Snapshots beyond the first copy of each length that day."""
    total, lengths = (await db.execute(
        select(func.count(), func.count(func.distinct(EditionSnapshot.reading_budget)))
        .where(EditionSnapshot.user_id == user_id, EditionSnapshot.edition_date == day))).one()
    return max(total - lengths, 0)


async def ensure_reprint_allowed(db: AsyncSession, user: User) -> None:
    cap = get_settings().archive_max_reprints_per_day
    if await reprints_on(db, user.id, edition_service.edition_today()) >= cap:
        raise ReprintLimitError(f"You've reached today's reprint limit ({cap}). Your current edition is still here, and you can reprint again tomorrow.")


async def prune(db: AsyncSession, today: date | None = None) -> int:
    cutoff = (today or edition_service.edition_today()) - timedelta(days=retention_days())
    res = await db.execute(delete(EditionSnapshot).where(EditionSnapshot.edition_date < cutoff))
    return res.rowcount or 0


def _label(budget: int) -> str:
    return f"{budget}-minute edition"


def _kinds(rows: list[EditionSnapshot]) -> dict[uuid.UUID, str]:
    """First snapshot of each (date, length) is 'printed'; the rest are 'reprint'."""
    seen: set[tuple[date, int]] = set()
    out: dict[uuid.UUID, str] = {}
    for r in sorted(rows, key=lambda r: (r.edition_date, r.reading_budget, r.version, r.created_at)):
        key = (r.edition_date, r.reading_budget)
        out[r.id] = "reprint" if key in seen else "printed"
        seen.add(key)
    return out


async def list_month(db: AsyncSession, user: User, month: str) -> ArchiveMonth:
    year, mon = (int(x) for x in month.split("-"))
    first, last = date(year, mon, 1), date(year, mon, monthrange(year, mon)[1])
    rows = (await db.execute(select(EditionSnapshot).where(
        EditionSnapshot.user_id == user.id, EditionSnapshot.edition_date >= first, EditionSnapshot.edition_date <= last))).scalars().all()
    by_day: dict[date, list[EditionSnapshot]] = {}
    for r in rows:
        by_day.setdefault(r.edition_date, []).append(r)
    days = []
    for d in sorted(by_day, reverse=True):
        snaps = by_day[d]
        budgets = sorted({s.reading_budget for s in snaps})
        pick = _default_budget(budgets, user.default_reading_budget)
        latest = max((s for s in snaps if s.reading_budget == pick), key=lambda s: s.version)
        days.append(ArchiveDayEntry(date=d, budgets=budgets, story_count=latest.content.get("story_count", 0), versions=len(snaps)))
    return ArchiveMonth(month=month, today=edition_service.edition_today(), retention_days=retention_days(), days=days)


def _default_budget(available: list[int], preferred: int) -> int:
    """The reader's own length first; otherwise the closest (preferring the longer one on a tie)."""
    return min(available, key=lambda b: (abs(b - preferred), -b))


async def get_day(db: AsyncSession, user: User, day: date, budget: int | None, version: int | None) -> ArchiveDay | None:
    rows = (await db.execute(select(EditionSnapshot).where(EditionSnapshot.user_id == user.id, EditionSnapshot.edition_date == day))).scalars().all()
    if not rows:
        return None
    kinds = _kinds(rows)
    budgets = sorted({r.reading_budget for r in rows})
    chosen_budget = budget if budget in budgets else _default_budget(budgets, user.default_reading_budget)
    if budget is not None and budget not in budgets:
        return None
    of_budget = sorted((r for r in rows if r.reading_budget == chosen_budget), key=lambda r: r.version)
    snap = next((r for r in of_budget if r.version == version), None) if version is not None else of_budget[-1]
    if snap is None:
        return None
    available = [
        ArchiveLength(budget=b, label=_label(b), versions=[
            ArchiveVersion(version=r.version, kind=kinds[r.id], generated_at=EditionOut.model_validate(r.content).generated_at)
            for r in sorted((r for r in rows if r.reading_budget == b), key=lambda r: r.version)])
        for b in sorted(budgets, key=lambda b: (b != _default_budget(budgets, user.default_reading_budget), b))  # reader's length first
    ]
    return ArchiveDay(date=day, budget=snap.reading_budget, version=snap.version, kind=kinds[snap.id], retention_days=retention_days(),
                      available=available, edition=EditionOut.model_validate(snap.content))

