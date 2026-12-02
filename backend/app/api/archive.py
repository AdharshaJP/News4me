from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import default_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.archive import ArchiveDay, ArchiveMonth
from app.services import edition_service, snapshot_service, translation_service

router = APIRouter(prefix="/api/archive", tags=["archive"], dependencies=[Depends(default_rate_limit)])

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("", response_model=ArchiveMonth)
async def archive_month(month: str | None = Query(default=None, pattern=MONTH_PATTERN), user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """Days in a month on which you opened an edition. Defaults to the current month."""
    return await snapshot_service.list_month(db, user, month or edition_service.edition_today().strftime("%Y-%m"))


@router.get("/{day}", response_model=ArchiveDay)
async def archive_day(day: date, budget: int | None = Query(default=None), version: int | None = Query(default=None, ge=1),
                      language: Literal["en", "ta", "hi"] | None = Query(default=None), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """An archived edition exactly as it was shown. Latest version of your own reading length by default."""
    found = await snapshot_service.get_day(db, user, day, budget, version)
    if found is None:
        raise HTTPException(status_code=404, detail="No edition was saved for that day.")
    return await translation_service.localize_archive_day(db, user, found, language)  # the snapshot itself stays English
