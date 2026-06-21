"""Auth routes: register, login, logout, password reset, current user."""
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..csrf import CSRF_HEADER, issue_csrf_token
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..schemas.auth import (
    LoginRequest,
    Message,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    UserPublic,
)
from ..security import hash_password, verify_password
from ..session import session_manager

# Re-export for tests / other modules
__all__ = ["router", "session_manager"]

router = APIRouter(prefix="/auth", tags=["auth"])

_settings = get_settings()

# Separate serializer for password-reset tokens: short TTL, single-purpose.
_reset_serializer = URLSafeTimedSerializer(_settings.session_secret, salt="password-reset")


# ---------- Helpers ----------

def _set_session_cookie(response: Response, user_id: str) -> None:
    token = session_manager.encode(user_id)
    response.set_cookie(
        key=_settings.session_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,  # set True behind HTTPS in production
        path="/",
    )


# ---------- CSRF bootstrap ----------

@router.get("/csrf", response_model=Message, tags=["auth"])
def get_csrf(response: Response) -> Message:
    """Issue a CSRF token. Client must store the value and send it back in
    the `X-CSRF-Token` header on state-changing requests.
    """
    token = issue_csrf_token(response, _settings.csrf_cookie_name)
    return Message(message=token)


# ---------- Register / Login / Logout ----------

@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    tags=["auth"],
)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)) -> UserPublic:
    user = User(
        id=str(uuid.uuid4()),
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Don't reveal whether the email is registered.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="could not create account",
        )
    db.refresh(user)
    _set_session_cookie(response, user.id)
    csrf = issue_csrf_token(response, _settings.csrf_cookie_name)
    response.headers[CSRF_HEADER] = csrf
    return UserPublic.model_validate(user)


@router.post("/login", response_model=UserPublic, tags=["auth"])
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> UserPublic:
    user = db.query(User).filter(User.email == str(payload.email).lower()).one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        # Single error message for both branches — don't leak account existence.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid credentials",
        )
    _set_session_cookie(response, user.id)
    csrf = issue_csrf_token(response, _settings.csrf_cookie_name)
    response.headers[CSRF_HEADER] = csrf
    return UserPublic.model_validate(user)


@router.post("/logout", response_model=Message, tags=["auth"])
def logout(response: Response) -> Message:
    response.delete_cookie(_settings.session_cookie_name, path="/")
    response.delete_cookie(_settings.csrf_cookie_name, path="/")
    return Message(message="logged out")


# ---------- Current user ----------

@router.get("/me", tags=["auth"])
def me(
    request: Request,
    db: Session = Depends(get_db),
):
    """Return the current user, or `null` if not signed in.

    Unlike the rest of the API, this endpoint NEVER 401s. The frontend
    calls it on every page mount to check the session, and a 401 here
    shows up as a noisy `Failed to load resource` line in the browser
    console (which then leaks into error-monitoring dashboards). Returning
    `null` with a 200 lets the client distinguish "signed out" from "server
    error" without a status-code mismatch, and the frontend already
    treats `null` as the signed-out branch (see `useAuthStore.fetchMe`).
    """
    session_cookie = request.cookies.get(_settings.session_cookie_name)
    if not session_cookie:
        return None
    user_id = session_manager.decode(session_cookie)
    if not user_id:
        return None
    user = db.get(User, user_id)
    return UserPublic.model_validate(user).model_dump(mode="json") if user else None


# ---------- Password reset ----------

@router.post(
    "/password-reset",
    response_model=Message,
    tags=["auth"],
)
def request_password_reset(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
) -> Message:
    """Always return success — never reveal whether the email is registered.

    In a real deployment, send the reset email with the encoded token. For
    MVP / dev, we log it to stdout so the developer can copy it.
    """
    user = db.query(User).filter(User.email == str(payload.email).lower()).one_or_none()
    if user is not None:
        token = _reset_serializer.dumps({"user_id": user.id})
        # TODO: send via email. For now, surface the link in the server log.
        print(f"[password-reset] {payload.email}: /reset-password?token={token}")
    return Message(message="if the email is registered, a reset link has been sent")


@router.post(
    "/password-reset/confirm",
    response_model=Message,
    tags=["auth"],
)
def confirm_password_reset(
    payload: PasswordResetConfirm,
    db: Session = Depends(get_db),
) -> Message:
    try:
        data = _reset_serializer.loads(payload.token, max_age=_settings.password_reset_ttl)
    except SignatureExpired:
        raise HTTPException(status_code=400, detail="reset link has expired")
    except BadSignature:
        raise HTTPException(status_code=400, detail="invalid reset token")
    user_id = data.get("user_id")
    if not isinstance(user_id, str):
        raise HTTPException(status_code=400, detail="invalid reset token")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=400, detail="invalid reset token")
    user.password_hash = hash_password(payload.new_password)
    db.add(user)
    db.commit()
    return Message(message="password updated")
