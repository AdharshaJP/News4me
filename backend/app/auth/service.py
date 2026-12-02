"""Authentication business logic (no HTTP concerns)."""
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.mailer import get_mailer
from app.core.config import get_settings
from app.core.logging import log_event
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    new_opaque_token,
    sha256,
    verify_password,
)
from app.models.user import AuthToken, AuthTokenPurpose, RefreshToken, User

logger = logging.getLogger(__name__)

# Verified against when the email is unknown, so response time doesn't reveal which emails exist.
_DUMMY_HASH = hash_password("not-a-real-password")


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.message, self.status = message, status


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    refresh_expires_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return (await db.execute(select(User).where(User.email == email.strip().lower()))).scalar_one_or_none()


async def _issue_tokens(db: AsyncSession, user: User) -> TokenPair:
    refresh, jti, exp = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, jti_hash=sha256(jti), expires_at=exp))
    await db.flush()
    return TokenPair(create_access_token(user.id), refresh, exp)


async def _send_token_email(db: AsyncSession, user: User, purpose: AuthTokenPurpose, hours: int) -> bool:
    raw = new_opaque_token()
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=sha256(raw), expires_at=_now() + timedelta(hours=hours)))
    await db.flush()
    base = get_settings().frontend_url.rstrip("/")
    if purpose == AuthTokenPurpose.VERIFY_EMAIL:
        subject, body = "Verify your News4me email", f"Welcome to News4me, {user.name}.\n\nVerify your email: {base}/verify-email?token={raw}\n"
    else:
        subject, body = "Reset your News4me password", f"Reset your password (valid for {hours} hour): {base}/reset-password?token={raw}\nIf you didn't ask for this, ignore this email.\n"
    try:
        await get_mailer().send(user.email, subject, body)
    except Exception as exc:  # noqa: BLE001 - email trouble must not fail sign-up
        log_event(logger, "email_send_failed", logging.WARNING, error=type(exc).__name__)
        return False
    return True


async def register(db: AsyncSession, name: str, email: str, password: str) -> tuple[User, TokenPair]:
    email = email.strip().lower()
    if await get_user_by_email(db, email):
        raise AuthError("An account with this email already exists.", 409)
    user = User(name=name.strip(), email=email, password_hash=hash_password(password))
    db.add(user)
    await db.flush()
    await _send_token_email(db, user, AuthTokenPurpose.VERIFY_EMAIL, 48)
    tokens = await _issue_tokens(db, user)
    log_event(logger, "auth_register", user_id=str(user.id))
    return user, tokens


async def login(db: AsyncSession, email: str, password: str) -> tuple[User, TokenPair]:
    user = await get_user_by_email(db, email)
    hashed = user.password_hash if user and user.password_hash else _DUMMY_HASH
    ok = verify_password(password, hashed)
    if not user or not user.password_hash or not ok:
        log_event(logger, "auth_login_failed", logging.WARNING)
        raise AuthError("Incorrect email or password.")
    user.last_login_at = _now()
    tokens = await _issue_tokens(db, user)
    log_event(logger, "auth_login", user_id=str(user.id))
    return user, tokens


async def revoke_all(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=_now())
    )


async def refresh(db: AsyncSession, token: str | None) -> tuple[User, TokenPair]:
    """Rotate: each refresh token works once. Re-use of a spent token signals theft -> revoke the family."""
    data = decode_refresh_token(token) if token else None
    if not data:
        raise AuthError("Session expired. Please sign in again.")
    row = (await db.execute(select(RefreshToken).where(RefreshToken.jti_hash == sha256(data["jti"])))).scalar_one_or_none()
    if row is None:
        raise AuthError("Session expired. Please sign in again.")
    if row.revoked_at is not None:
        await revoke_all(db, row.user_id)
        await db.commit()  # persist the revocation even though we raise
        log_event(logger, "auth_refresh_reuse_detected", logging.WARNING, user_id=str(row.user_id))
        raise AuthError("Session expired. Please sign in again.")
    if _aware(row.expires_at) < _now():
        raise AuthError("Session expired. Please sign in again.")
    user = await db.get(User, row.user_id)
    if user is None:
        raise AuthError("Session expired. Please sign in again.")
    row.revoked_at = _now()
    return user, await _issue_tokens(db, user)


async def logout(db: AsyncSession, token: str | None) -> None:
    data = decode_refresh_token(token) if token else None
    if data:
        await db.execute(update(RefreshToken).where(RefreshToken.jti_hash == sha256(data["jti"])).values(revoked_at=_now()))


async def _consume_token(db: AsyncSession, raw: str, purpose: AuthTokenPurpose) -> AuthToken:
    row = (await db.execute(select(AuthToken).where(AuthToken.token_hash == sha256(raw), AuthToken.purpose == purpose))).scalar_one_or_none()
    if row is None or row.used_at is not None or _aware(row.expires_at) < _now():
        raise AuthError("This link is invalid or has expired.", 400)
    row.used_at = _now()
    return row


async def resend_verification(db: AsyncSession, user: User) -> None:
    if user.is_verified:
        return
    if not await _send_token_email(db, user, AuthTokenPurpose.VERIFY_EMAIL, 48):
        raise AuthError("We couldn't send the email just now. Please try again in a few minutes.", 503)


async def verify_email(db: AsyncSession, raw: str) -> None:
    row = await _consume_token(db, raw, AuthTokenPurpose.VERIFY_EMAIL)
    user = await db.get(User, row.user_id)
    if user:
        user.is_verified = True


async def request_password_reset(db: AsyncSession, email: str) -> None:
    """Always succeeds from the caller's view, so it can't be used to enumerate accounts."""
    user = await get_user_by_email(db, email)
    if user:
        await _send_token_email(db, user, AuthTokenPurpose.RESET_PASSWORD, 1)
        log_event(logger, "auth_password_reset_requested", user_id=str(user.id))


async def reset_password(db: AsyncSession, raw: str, new_password: str) -> None:
    row = await _consume_token(db, raw, AuthTokenPurpose.RESET_PASSWORD)
    user = await db.get(User, row.user_id)
    if user is None:
        raise AuthError("This link is invalid or has expired.", 400)
    user.password_hash = hash_password(new_password)
    user.is_verified = True  # they opened a link sent to this address
    await revoke_all(db, user.id)  # sign out everywhere
    log_event(logger, "auth_password_reset", user_id=str(user.id))


async def find_or_create_oauth_user(db: AsyncSession, email: str, name: str) -> tuple[User, TokenPair]:
    """Google sign-in: provider-verified email, so the account is marked verified."""
    user = await get_user_by_email(db, email)
    if user is None:
        user = User(name=name or email.split("@")[0], email=email.strip().lower(), password_hash=None, is_verified=True)
        db.add(user)
        await db.flush()
    user.is_verified = True
    user.last_login_at = _now()
    return user, await _issue_tokens(db, user)
