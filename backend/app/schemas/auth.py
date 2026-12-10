"""Authentication request and response Pydantic schemas."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import normalize_email


class RegisterRequest(BaseModel):
    """Payload for registering a new user account."""

    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Strip whitespace and ensure name is not blank."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def normalize_user_email(cls, value: str) -> str:
        """Normalize email address before validation and storage."""
        if isinstance(value, str):
            return normalize_email(value)
        return value


class LoginRequest(BaseModel):
    """Payload for user login."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_login_email(cls, value: str) -> str:
        """Normalize email address before lookup."""
        if isinstance(value, str):
            return normalize_email(value)
        return value


class UserResponse(BaseModel):
    """Safe public user representation without sensitive fields."""

    id: str
    name: str
    email: EmailStr
    created_at: datetime
    updated_at: datetime


class RegisterResponse(BaseModel):
    """Response returned after successful user registration."""

    message: str
    user: UserResponse


class TokenResponse(BaseModel):
    """JWT access token response returned on login."""

    access_token: str
    token_type: str = "bearer"
