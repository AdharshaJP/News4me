import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.article import Article
from app.models.user import User

_bearer = HTTPBearer(auto_error=False)

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"}
)


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: AsyncSession = Depends(get_db)
) -> User:
    if creds is None:
        raise UNAUTHORIZED
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise UNAUTHORIZED
    user = await db.get(User, user_id)
    if user is None:
        raise UNAUTHORIZED
    return user


VERIFY_FIRST = "Please verify your email address first. You can ask for a new link at the top of the page."


def require_verified(user: User) -> User:
    """Anything other readers can see needs a proven email address (when verification is switched on)."""
    if get_settings().verification_required and not user.is_verified:
        raise HTTPException(status_code=403, detail=VERIFY_FIRST)
    return user


async def verified_user(user: User = Depends(get_current_user)) -> User:
    return require_verified(user)


async def get_article_or_404(article_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Article:
    article = await db.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article
