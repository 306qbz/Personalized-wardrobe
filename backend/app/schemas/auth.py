"""Pydantic request/response schemas for the auth module."""
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class UserPublic(BaseModel):
    id: str
    email: EmailStr
    created_at: datetime
    # Issue 10: the front-end's AccountView toggle binds to this. The
    # default is True (set on the User model), so existing users
    # created before this field existed will see `True` after
    # `Base.metadata.create_all` adds the column.
    weather_alert_enabled: bool = True

    model_config = {"from_attributes": True}


class Message(BaseModel):
    """Generic success / acknowledgement response.

    Intentionally vague for auth flows to avoid leaking whether an email
    is registered (cf. acceptance criterion: don't distinguish 'email
    not found' from 'wrong password').
    """
    message: str
