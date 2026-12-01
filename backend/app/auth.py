"""
app/auth.py

Accounts and login.

  POST /api/v1/auth/signup           name, email, password, confirm password
  POST /api/v1/auth/login            email, password
  POST /api/v1/auth/logout
  GET  /api/v1/auth/me
  POST /api/v1/auth/forgot-password  e-mails a one-time link
  POST /api/v1/auth/reset-password   sets a new password with that link
  POST /api/v1/auth/guest            one-click demo account (deleted after a day)

Login uses a random session token kept in an httpOnly cookie. Only its hash is
stored in the database, so a session can be ended from the server at any time.
"""

import logging
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.config import settings
from app.db import get_db
from app.email_service import send_password_reset_email
from app.models import AuthSession, Dataset, PasswordResetToken, User, as_utc, utcnow
from app.storage import get_storage

logger = logging.getLogger("datalens.auth")

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

GENERIC_RESET_MESSAGE = (
    "If an account exists for that e-mail, a reset link is on its way. "
    "It works for %d minutes."
)


# --------------------------------------------------
# request / response models
# --------------------------------------------------

class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(max_length=200)
    confirm_password: str = Field(max_length=200)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(max_length=254)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=200)
    confirm_password: str = Field(max_length=200)


def user_out(user):
    return {
        "id": str(user.id),
        "name": user.name,
        "email": "" if user.is_guest else user.email,
        "is_guest": user.is_guest,
        "created_at": as_utc(user.created_at).isoformat() if user.created_at else None,
    }


# --------------------------------------------------
# helpers
# --------------------------------------------------

def client_ip(request):
    return request.client.host if request.client else "unknown"


def too_many():
    return HTTPException(
        status_code=429,
        detail="Too many attempts. Please wait a few minutes and try again.",
    )


def start_session(db, user, request, response):
    """Create a session row and set the cookie."""
    token = security.new_token()
    expires = utcnow() + timedelta(days=settings.session_days)

    db.add(AuthSession(
        user_id=user.id,
        token_hash=security.hash_token(token),
        expires_at=expires,
        user_agent=(request.headers.get("user-agent") or "")[:200],
        ip=client_ip(request),
    ))
    user.last_login_at = utcnow()
    db.commit()

    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def end_session_cookie(response):
    response.delete_cookie(
        key=settings.cookie_name,
        path="/",
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        httponly=True,
    )


def current_user(request: Request, db: Session = Depends(get_db)):
    """Dependency: the logged-in user, or a 401."""
    token = request.cookies.get(settings.cookie_name)

    if not token:
        raise HTTPException(status_code=401, detail="Please log in to continue.")

    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == security.hash_token(token))
    ).first()

    if row is None:
        raise HTTPException(status_code=401, detail="Your session has ended. Please log in again.")

    session, user = row

    if as_utc(session.expires_at) <= utcnow():
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

    return user


def delete_user_everything(db, user):
    """Remove a user, their rows and their stored files."""
    keys = db.scalars(select(Dataset.storage_key).where(Dataset.user_id == user.id)).all()
    storage = get_storage()

    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.exception("Could not delete stored file %s", key)

    try:
        storage.delete_prefix(str(user.id))
    except Exception:
        pass

    db.delete(user)
    db.commit()


def remove_old_guests(db):
    cutoff = utcnow() - timedelta(hours=settings.guest_hours)
    old = db.scalars(
        select(User).where(User.is_guest.is_(True), User.created_at < cutoff)
    ).all()

    for guest in old:
        delete_user_everything(db, guest)

    return len(old)


# --------------------------------------------------
# endpoints
# --------------------------------------------------

@router.post("/signup", status_code=201)
def signup(body: SignupRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    if not security.signup_by_ip.allow(client_ip(request)):
        raise too_many()

    name = security.clean_name(body.name)
    email = security.normalize_email(body.email)

    if not name:
        raise HTTPException(status_code=422, detail="Please enter your name.")

    if body.password != body.confirm_password:
        raise HTTPException(status_code=422, detail="The two passwords do not match.")

    problem = security.password_problem(body.password, email, name)
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    taken = db.scalar(select(User.id).where(User.email == email))
    if taken:
        raise HTTPException(status_code=409, detail="An account with this e-mail already exists. Try logging in.")

    user = User(name=name, email=email, password_hash=security.hash_password(body.password))
    db.add(user)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this e-mail already exists. Try logging in.")

    start_session(db, user, request, response)
    return {"user": user_out(user)}


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = security.normalize_email(body.email)
    ip = client_ip(request)
    account_key = f"{ip}|{email}"

    if not security.login_by_ip.allow(ip) or not security.login_by_account.allow(account_key):
        raise too_many()

    user = db.scalar(select(User).where(User.email == email))

    if user is None or user.is_guest:
        security.verify_password(security.DUMMY_HASH, body.password)   # same time as a real check
        raise HTTPException(status_code=401, detail="Incorrect e-mail or password.")

    if not security.verify_password(user.password_hash, body.password):
        raise HTTPException(status_code=401, detail="Incorrect e-mail or password.")

    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(body.password)

    security.login_by_account.reset(account_key)
    start_session(db, user, request, response)
    return {"user": user_out(user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(settings.cookie_name)

    if token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == security.hash_token(token)))
        db.commit()

    end_session_cookie(response)
    return {"message": "You are logged out."}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"user": user_out(user)}


@router.post("/forgot-password")
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    email = security.normalize_email(body.email)
    ip = client_ip(request)
    message = GENERIC_RESET_MESSAGE % settings.reset_token_minutes

    # the answer is always the same, so nobody can use this to find out who has an account
    if not security.forgot_by_ip.allow(ip) or not security.forgot_by_account.allow(email):
        return {"message": message}

    user = db.scalar(select(User).where(User.email == email))

    if user is None or user.is_guest:
        return {"message": message}

    db.execute(delete(PasswordResetToken).where(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ))

    token = security.new_token()
    db.add(PasswordResetToken(
        user_id=user.id,
        token_hash=security.hash_token(token),
        expires_at=utcnow() + timedelta(minutes=settings.reset_token_minutes),
    ))
    db.commit()

    link = f"{settings.frontend_url}/reset-password?token={token}"
    background.add_task(send_password_reset_email, user.email, user.name, link)

    return {"message": message}


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    invalid = HTTPException(status_code=400, detail="This reset link is invalid or has expired. Please ask for a new one.")

    row = db.scalar(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == security.hash_token(body.token)
    ))

    if row is None or row.used_at is not None or as_utc(row.expires_at) <= utcnow():
        raise invalid

    if body.password != body.confirm_password:
        raise HTTPException(status_code=422, detail="The two passwords do not match.")

    user = db.get(User, row.user_id)
    if user is None:
        raise invalid

    problem = security.password_problem(body.password, user.email, user.name)
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    user.password_hash = security.hash_password(body.password)
    row.used_at = utcnow()

    # whoever had the old password is logged out everywhere
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.commit()

    return {"message": "Your password has been changed. Please log in."}


@router.post("/guest", status_code=201)
def guest(request: Request, response: Response, db: Session = Depends(get_db)):
    """One-click demo account, so the app can be tried without signing up."""
    if not security.guest_by_ip.allow(client_ip(request)):
        raise too_many()

    remove_old_guests(db)

    token = security.new_token()
    user = User(
        name="Demo user",
        email=f"guest-{token[:16].lower()}@guest.datalens.local",
        password_hash=security.hash_password(security.new_token()),
        is_guest=True,
    )
    db.add(user)
    db.commit()

    start_session(db, user, request, response)
    return {"user": user_out(user)}
