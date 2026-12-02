"""Password hashing and JWT helpers."""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(user_id: uuid.UUID) -> str:
    s = get_settings()
    now = _now()
    payload = {"sub": str(user_id), "type": "access", "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def create_refresh_token(user_id: uuid.UUID) -> tuple[str, str, datetime]:
    """Returns (token, jti, expires_at)."""
    s = get_settings()
    now = _now()
    jti = uuid.uuid4().hex
    exp = now + timedelta(days=s.refresh_token_days)
    payload = {"sub": str(user_id), "type": "refresh", "jti": jti, "iat": now, "exp": exp}
    return jwt.encode(payload, s.jwt_refresh_secret, algorithm="HS256"), jti, exp


def decode_access_token(token: str) -> uuid.UUID | None:
    try:
        data = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
        if data.get("type") != "access":
            return None
        return uuid.UUID(data["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


def decode_refresh_token(token: str) -> dict | None:
    try:
        data = jwt.decode(token, get_settings().jwt_refresh_secret, algorithms=["HS256"])
        return data if data.get("type") == "refresh" else None
    except jwt.PyJWTError:
        return None
