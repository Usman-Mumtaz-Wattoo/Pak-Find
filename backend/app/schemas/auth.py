from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.phone import normalize_pk_mobile


def _optional_phone(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    v = v.strip()
    return normalize_pk_mobile(v) if v else ""


class UserRegisterRequest(BaseModel):
    """Payload for new user account registration."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128, description="Plaintext password")
    full_name: str = Field(..., min_length=2, max_length=100, description="User full display name")
    phone_number: Optional[str] = Field(default=None, max_length=20, description="Contact phone number")
    role_name: str = Field(
        default="buyer",
        pattern="^(buyer|seller)$",
        description="Assigned role for account: buyer or seller",
    )

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, v: str) -> str:
        return _check_bcrypt_length(v)

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, v: Optional[str]) -> Optional[str]:
        return _optional_phone(v) or None


def _check_bcrypt_length(v: str) -> str:
    # bcrypt only uses the first 72 bytes; reject longer passwords instead of
    # silently truncating them (audit L-3).
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes (UTF-8)")
    return v


class UserLoginRequest(BaseModel):
    """Credentials payload for user authentication."""

    email: EmailStr
    password: str = Field(..., min_length=1, description="Account password")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class UserResponse(BaseModel):
    """Safe user profile response representation (excluding password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    phone_number: Optional[str] = None
    is_email_verified: bool
    is_phone_verified: bool = False
    account_status: str
    roles: List[str] = Field(default_factory=list)
    created_at: Optional[datetime] = None

    @field_validator("roles", mode="before")
    @classmethod
    def extract_role_names(cls, v: Any) -> List[str]:
        if isinstance(v, list):
            return [r.name if hasattr(r, "name") else str(r) for r in v]
        return []


class PasswordResetRequest(BaseModel):
    """Payload to initiate password reset workflow."""

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class PasswordResetConfirm(BaseModel):
    """Payload to complete password reset using verification token."""

    token: str = Field(..., min_length=1, description="Password reset verification token")
    new_password: str = Field(..., min_length=8, max_length=128, description="New plaintext password")

    @field_validator("new_password")
    @classmethod
    def password_fits_bcrypt(cls, v: str) -> str:
        return _check_bcrypt_length(v)


class VerifyEmailRequest(BaseModel):
    """Payload for email address verification."""

    token: str = Field(..., min_length=1, description="Email verification token")


class MessageResponse(BaseModel):
    """Generic informational message response."""

    message: str


class RefreshRequest(BaseModel):
    """Optional body for non-browser clients; browsers send the refresh cookie."""

    refresh_token: Optional[str] = Field(default=None, min_length=1, max_length=2048)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    phone_number: Optional[str] = Field(default=None, max_length=20, description="Empty string removes the number")

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, v: Optional[str]) -> Optional[str]:
        return _optional_phone(v)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_fits_bcrypt(cls, v: str) -> str:
        return _check_bcrypt_length(v)


_CODE = Field(..., pattern=r"^\d{6}$", description="6-digit code")


class EmailOnlyRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class EmailCodeRequest(EmailOnlyRequest):
    code: str = _CODE


class PhoneCodeRequest(BaseModel):
    code: str = _CODE


class PasswordResetWithCode(EmailOnlyRequest):
    code: str = _CODE
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_fits_bcrypt(cls, v: str) -> str:
        return _check_bcrypt_length(v)


class CodeSentResponse(BaseModel):
    """Result of a code request. ``delivery`` says honestly what happened to the message.

    * ``queued`` — e-mail stored for delivery to the configured SMTP provider
    * ``accepted`` — SMS accepted by the provider (not a delivery receipt)
    * ``logged`` — development server: written to the server log, not sent
    * ``not_sent`` — nothing was sent (e.g. no matching account, or e-mail delivery disabled)
    """

    message: str
    delivery: str
    destination: Optional[str] = None
    resend_after_seconds: int
    expires_in_seconds: int
