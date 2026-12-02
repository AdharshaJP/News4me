"""Reader profiles, following and notifications. Every route needs a signed-in reader."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, verified_user
from app.core.config import get_settings
from app.core.rate_limit import default_rate_limit, user_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import UserOut
from app.schemas.social import (
    FollowIn,
    FollowState,
    NotificationCategory,
    NotificationPage,
    NotifyIn,
    PreferenceIn,
    ProfileIn,
    ProfileOut,
    ReaderCard,
    ReaderPage,
)
from app.services import social_service as svc
from app.services.social_service import SocialError

router = APIRouter(prefix="/api", tags=["social"], dependencies=[Depends(default_rate_limit)])


async def actor(user: User = Depends(verified_user)) -> User:
    """A signed-in reader within their allowance for following (so nobody can mass-follow)."""
    await user_rate_limit("follow", user.id, get_settings().follow_per_minute, "You're following people very quickly. Please wait a minute and try again.")
    return user


def fail(exc: SocialError):
    raise HTTPException(status_code=exc.status, detail=exc.message)


# ---------- profiles and finding readers
@router.put("/users/me/profile", response_model=UserOut)
async def set_profile(body: ProfileIn, user: User = Depends(verified_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.set_profile(db, user, body.bio, body.avatar_color)
    except SocialError as exc:
        fail(exc)


@router.get("/readers/search", response_model=list[ReaderCard])
async def search_readers(q: str = Query(min_length=1, max_length=40), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await svc.search_readers(db, user, q)


@router.get("/readers/{name}", response_model=ProfileOut)
async def get_profile(name: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.profile(db, user, name)
    except SocialError as exc:
        fail(exc)


# ---------- following
@router.put("/readers/{name}/follow", response_model=FollowState)
async def follow(name: str, body: FollowIn | None = None, user: User = Depends(actor), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.follow(db, user, name, body.notify if body else True)
    except SocialError as exc:
        fail(exc)


@router.delete("/readers/{name}/follow", response_model=FollowState)
async def unfollow(name: str, user: User = Depends(actor), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.unfollow(db, user, name)
    except SocialError as exc:
        fail(exc)


@router.put("/readers/{name}/notifications", response_model=FollowState)
async def set_notify(name: str, body: NotifyIn, user: User = Depends(actor), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.set_notify(db, user, name, body.notify)
    except SocialError as exc:
        fail(exc)


@router.get("/me/following", response_model=ReaderPage)
async def my_following(cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50), q: str | None = Query(default=None, max_length=40),
                       user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.list_following(db, user, cursor, limit, q)
    except SocialError as exc:
        fail(exc)


@router.get("/me/followers", response_model=ReaderPage)
async def my_followers(cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50), q: str | None = Query(default=None, max_length=40),
                       user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.list_followers(db, user, cursor, limit, q)
    except SocialError as exc:
        fail(exc)


# ---------- notifications
@router.get("/notifications", response_model=NotificationPage)
async def notifications(cursor: str | None = Query(default=None, max_length=300), limit: int | None = Query(default=None, ge=1, le=50), unread_only: bool = False,
                        user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.list_notifications(db, user, cursor, limit, unread_only)
    except SocialError as exc:
        fail(exc)


@router.get("/notifications/unread-count")
async def unread(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"unread": await svc.unread_count(db, user)}


@router.post("/notifications/read-all", status_code=204)
async def read_all(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await svc.mark_all_read(db, user)


@router.get("/notifications/preferences", response_model=list[NotificationCategory])
async def get_preferences(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await svc.preferences(db, user)


@router.put("/notifications/preferences", response_model=list[NotificationCategory])
async def put_preference(body: PreferenceIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await svc.set_preference(db, user, body.kind, body.enabled)
    except SocialError as exc:
        fail(exc)


@router.post("/notifications/{notification_id}/read", status_code=204)
async def read_one(notification_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        await svc.mark_read(db, user, notification_id)
    except SocialError as exc:
        fail(exc)
