import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator, computed_field

from app.core.config import get_settings

from app.core.config import get_settings


def _check_password(pw: str) -> str:
    n = get_settings().min_password_length
    if len(pw) < n:
        raise ValueError(f"Password must be at least {n} characters.")
    if pw.isdigit() or pw.isalpha():
        raise ValueError("Password must mix letters with numbers or symbols.")
    return pw


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)

    @model_validator(mode="after")
    def _validate(self):
        _check_password(self.password)
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class DeleteAccountIn(BaseModel):
    password: str | None = Field(default=None, max_length=128)
    confirm_email: str | None = Field(default=None, max_length=320)  # for accounts without a password


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)

    @model_validator(mode="after")
    def _validate(self):
        _check_password(self.password)
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


Theme = Literal["classic", "evening", "sepia", "modern", "contrast"]
Layout = Literal["broadsheet", "magazine", "compact", "reader"]
TextSize = Literal["small", "medium", "large"]


class Appearance(BaseModel):
    """How the reader wants their newspaper to look. Purely presentational."""

    theme: Theme = "classic"
    layout: Layout = "broadsheet"
    text_size: TextSize = "medium"


Language = Literal["en", "ta", "hi"]


class LanguageIn(BaseModel):
    language: Language


class CountryIn(BaseModel):
    country: str | None = None  # None / "" = Global
    region: str | None = None


class UserOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    email: str
    is_verified: bool
    onboarded: bool
    default_reading_budget: int
    appearance: Appearance = Appearance()
    language: str = "en"
    display_name: str | None = None
    bio: str | None = None
    avatar_color: str | None = None
    country: str | None = None
    region: str | None = None
    is_admin: bool = False
    google_only: bool = False  # signs in with Google, so closing the account is confirmed by email address
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def needs_verification(self) -> bool:
        """True when this reader must verify their email before doing anything other readers can see."""
        return get_settings().verification_required and not self.is_verified

    @field_validator("appearance", mode="before")
    @classmethod
    def _default_appearance(cls, v):
        return v or {}


class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
