import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import default_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.threads import FollowIn, FollowOut, ThreadDetailOut, ThreadSummaryOut
from app.services import thread_service
from app.services.thread_service import ThreadError

router = APIRouter(prefix="/api/threads", tags=["threads"], dependencies=[Depends(default_rate_limit)])


@router.get("", response_model=list[ThreadSummaryOut])
async def list_threads(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await thread_service.list_followed(db, user)


# Fixed paths are declared before "/{thread_id}" so they are never read as an id.
@router.get("/article-ids")
async def followed_article_ids(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """article_id -> thread_id, so every story can show Follow / Following correctly."""
    return await thread_service.followed_article_map(db, user.id)


@router.post("/follow", response_model=FollowOut, status_code=201)
async def follow(body: FollowIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        summary, newly = await thread_service.follow(db, user, article_id=body.article_id, query=body.query)
    except ThreadError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)
    return FollowOut(thread=summary, newly_followed=newly, message=thread_service.FOLLOW_CONFIRMATION)


@router.get("/{thread_id}", response_model=ThreadDetailOut)
async def thread_detail(thread_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    detail = await thread_service.get_detail(db, user, thread_id)
    if detail is None:  # unknown or not followed: indistinguishable on purpose
        raise HTTPException(status_code=404, detail="Thread not found")
    return detail


@router.delete("/{thread_id}/follow", status_code=204)
async def unfollow(thread_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await thread_service.unfollow(db, user, thread_id)
