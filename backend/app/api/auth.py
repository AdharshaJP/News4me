import secrets

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.auth import google, service
from app.auth.service import AuthError, TokenPair
from app.core.config import get_settings
from app.core.rate_limit import auth_rate_limit, user_rate_limit
from app.core.security import sha256
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthOut,
    ForgotPasswordIn,
    LoginIn,
    RegisterIn,
    ResetPasswordIn,
    UserOut,
    VerifyEmailIn,
)

router = APIRouter(prefix="/api/auth", tags=["auth"], dependencies=[Depends(auth_rate_limit)])

REFRESH_COOKIE = "n4m_refresh"
STATE_COOKIE = "n4m_oauth_state"


def _set_refresh_cookie(response: Response, tokens: TokenPair) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE, tokens.refresh_token, httponly=True, secure=s.cookie_secure, samesite=s.cookie_samesite,  # type: ignore[arg-type]
        max_age=s.refresh_token_days * 86400, path="/api/auth",
    )


def _auth_out(user: User, tokens: TokenPair) -> AuthOut:
    return AuthOut(access_token=tokens.access_token, user=UserOut.model_validate(user))


def _raise(exc: AuthError) -> None:
    raise HTTPException(status_code=exc.status, detail=exc.message)


@router.post("/register", response_model=AuthOut, status_code=201)
async def register(body: RegisterIn, response: Response, db: AsyncSession = Depends(get_db)):
    try:
        user, tokens = await service.register(db, body.name, body.email, body.password)
    except AuthError as exc:
        _raise(exc)
    _set_refresh_cookie(response, tokens)
    return _auth_out(user, tokens)


async def _per_address(scope: str, email: str, per_minute: int) -> None:
    """A second limit keyed on the account, so guessing from many addresses is slowed too. Applied whether or not it exists."""
    await user_rate_limit(scope, sha256(email.strip().lower()), per_minute, "Too many attempts for this email address. Please wait a minute and try again.")


@router.post("/login", response_model=AuthOut)
async def login(body: LoginIn, response: Response, db: AsyncSession = Depends(get_db)):
    await _per_address("login", body.email, get_settings().rate_limit_login_per_account)
    try:
        user, tokens = await service.login(db, body.email, body.password)
    except AuthError as exc:
        _raise(exc)
    _set_refresh_cookie(response, tokens)
    return _auth_out(user, tokens)


@router.post("/refresh", response_model=AuthOut)
async def refresh(response: Response, db: AsyncSession = Depends(get_db), n4m_refresh: str | None = Cookie(default=None)):
    try:
        user, tokens = await service.refresh(db, n4m_refresh)
    except AuthError as exc:
        response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
        await db.commit()  # keep reuse-detection revocations
        _raise(exc)
    _set_refresh_cookie(response, tokens)
    return _auth_out(user, tokens)


@router.post("/logout", status_code=204)
async def logout(response: Response, db: AsyncSession = Depends(get_db), n4m_refresh: str | None = Cookie(default=None)):
    await service.logout(db, n4m_refresh)
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


@router.post("/verify-email", status_code=204)
async def verify_email(body: VerifyEmailIn, db: AsyncSession = Depends(get_db)):
    try:
        await service.verify_email(db, body.token)
    except AuthError as exc:
        _raise(exc)


@router.post("/resend-verification", status_code=202)
async def resend_verification(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _per_address("verify", user.email, get_settings().rate_limit_email_per_account)
    try:
        await service.resend_verification(db, user)
    except AuthError as exc:
        _raise(exc)
    return {"detail": "A new verification link is on its way."}


@router.post("/forgot-password", status_code=202)
async def forgot_password(body: ForgotPasswordIn, db: AsyncSession = Depends(get_db)):
    await _per_address("reset", body.email, get_settings().rate_limit_email_per_account)
    await service.request_password_reset(db, body.email)
    return {"detail": "If an account exists for that email, a reset link is on its way."}


@router.post("/reset-password", status_code=204)
async def reset_password(body: ResetPasswordIn, db: AsyncSession = Depends(get_db)):
    try:
        await service.reset_password(db, body.token, body.password)
    except AuthError as exc:
        _raise(exc)


@router.get("/providers")
async def providers():
    return {"google": google.enabled()}


@router.get("/google/login")
async def google_login():
    if not google.enabled():
        raise HTTPException(status_code=501, detail="Google sign-in is not configured.")
    state = secrets.token_urlsafe(24)
    resp = RedirectResponse(google.authorization_url(state))
    resp.set_cookie(STATE_COOKIE, state, httponly=True, secure=get_settings().cookie_secure, samesite="lax", max_age=600, path="/api/auth")
    return resp


@router.get("/google/callback")
async def google_callback(request: Request, code: str = "", state: str = "", db: AsyncSession = Depends(get_db)):
    if not google.enabled():
        raise HTTPException(status_code=501, detail="Google sign-in is not configured.")
    if not code or not state or not secrets.compare_digest(state, request.cookies.get(STATE_COOKIE, "")):
        raise HTTPException(status_code=400, detail="Invalid sign-in state.")
    try:
        info = await google.exchange_code(code)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="Google sign-in failed.")
    if not info.get("email") or not info.get("email_verified"):
        raise HTTPException(status_code=400, detail="Your Google email is not verified.")
    _, tokens = await service.find_or_create_oauth_user(db, info["email"], info.get("name", ""))
    resp = RedirectResponse(f"{get_settings().frontend_url.rstrip('/')}/app")
    _set_refresh_cookie(resp, tokens)
    resp.delete_cookie(STATE_COOKIE, path="/api/auth")
    return resp
