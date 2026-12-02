from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import default_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.report import WeeklyReport
from app.services import report_service

router = APIRouter(prefix="/api/reports", tags=["reports"], dependencies=[Depends(default_rate_limit)])


@router.get("/weekly", response_model=WeeklyReport)
async def weekly_report(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Your last 7 days of reading, in plain words. Always about the signed-in reader only."""
    return await report_service.weekly_report(db, user)
