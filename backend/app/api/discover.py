from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import default_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.discover import DiscoverPage, FeedSort, Mode, Period
from app.services import discover_service as svc
from app.services.discussion_service import DiscussionError

router = APIRouter(prefix="/api/discover", tags=["discover"], dependencies=[Depends(default_rate_limit)])


@router.get("/discussions", response_model=DiscoverPage)
async def discussions(mode: Mode = "trending", period: Period = "day", category: str | None = Query(default=None, max_length=64),
                      cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50),
                      user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.discover(db, user, mode, period, category, cursor, limit)
    except DiscussionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@router.get("/following", response_model=DiscoverPage)
async def following(sort: FeedSort = "latest", cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50),
                    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.following_feed(db, user, sort, cursor, limit)
    except DiscussionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@router.get("/categories", response_model=list[str])
async def categories(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await svc.categories(db)
