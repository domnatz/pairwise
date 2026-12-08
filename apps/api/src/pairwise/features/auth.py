from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from pairwise.core.db import get_db
from pairwise.core.models import LoginSession, Membership, User, Workspace
from pairwise.core.settings import DEMO_WORKSPACE, LEGACY_DEMO_EMAIL, settings

router = APIRouter(prefix="/v1", tags=["session"])
DB = Annotated[Session, Depends(get_db)]
COOKIE = "pairwise_session"
hasher = PasswordHasher()
# Match the password verification cost for unknown users without hashing at startup.
dummy_hash = (
    "$argon2id$v=19$m=65536,t=3,p=4$ZxnrRqfY1IQhPlyHwhorzQ"
    "$f8PUGhef7KV55PV0pXICiycrSHc/cIzwVp8yUknGQgI"
)
redis = Redis.from_url(settings.redis_url, socket_timeout=3)


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class WorkspaceView(BaseModel):
    id: UUID
    name: str
    role: Literal["owner", "reviewer"]


class Profile(BaseModel):
    email: str
    workspaces: list[WorkspaceView]
    demo: bool


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def user_from_session(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    now = datetime.now(UTC)
    login = db.get(LoginSession, digest(token))
    if login is None or login.expires_at <= now:
        return None
    user = db.get(User, login.user_id)
    if user is None or user.email == LEGACY_DEMO_EMAIL:
        return None
    if user.guest_expires_at is not None and (not settings.demo or user.guest_expires_at <= now):
        return None
    return user


def current_user(db: DB, token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> User:
    user = user_from_session(db, token)
    if user is None:
        raise HTTPException(401, "Sign in to continue.")
    return user


Identity = Annotated[User, Depends(current_user)]


@dataclass
class Actor:
    user_id: UUID
    workspace_id: UUID
    role: str

    def require_owner(self) -> None:
        if self.role != "owner":
            raise HTTPException(403, "Only the workspace owner can do this.")


def workspace_access(db: DB, user: Identity, workspace: UUID) -> Actor:
    membership = db.get(Membership, (workspace, user.id))
    if not membership:
        raise HTTPException(404, "Workspace not found.")
    return Actor(user.id, workspace, membership.role)


def profile_for(db: Session, user: User) -> Profile:
    rows = db.execute(
        select(Workspace.id, Workspace.name, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.name)
    )
    guest = user.guest_expires_at is not None
    workspaces = [WorkspaceView.model_validate(row._mapping) for row in rows]
    if guest:
        for workspace in workspaces:
            workspace.name = DEMO_WORKSPACE
    return Profile(email=user.email, workspaces=workspaces, demo=guest)


@router.get("/session", response_model=Profile)
def session(db: DB, user: Identity) -> Profile:
    return profile_for(db, user)


@router.post("/session", response_model=Profile)
def sign_in(data: Credentials, db: DB, response: Response, request: Request) -> Profile:
    email = data.email.strip().casefold()
    key = "login:" + digest(email)
    address = "login-ip:" + digest(request.client.host if request.client else "unknown")
    with redis.pipeline() as pipe:
        for item in (key, address):
            pipe.incr(item)
            pipe.expire(item, 900, nx=True)
        account_attempts, _, ip_attempts, _ = pipe.execute()
    if account_attempts > 15 or ip_attempts > 120:
        raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and (email == LEGACY_DEMO_EMAIL or user.guest_expires_at is not None):
        user = None
    verified: bool
    try:
        verified = hasher.verify(user.password_hash if user else dummy_hash, data.password)
    except VerificationError:
        verified = False
    if not verified or not user:
        raise HTTPException(401, "The email or password is incorrect.")
    redis.delete(key)
    return open_session(db, response, user, request.cookies.get(COOKIE))


@router.post("/session/demo", response_model=Profile)
def start_demo(db: DB, response: Response, request: Request) -> Profile:
    if not settings.demo:
        raise HTTPException(404, "Demo access is unavailable.")
    old = request.cookies.get(COOKIE)
    if user := user_from_session(db, old):
        return profile_for(db, user)
    from pairwise.features.demo import provision_guest

    key = "demo-ip:" + digest(request.client.host if request.client else "unknown")
    with redis.pipeline() as pipe:
        pipe.incr(key)
        pipe.expire(key, 60, nx=True)
        attempts, _ = pipe.execute()
    if attempts > 30:
        raise HTTPException(429, "Too many demo sessions. Try again in a minute.")
    return open_session(db, response, provision_guest(db), old)


def open_session(db: Session, response: Response, user: User, old: str | None) -> Profile:
    token = token_urlsafe(32)
    if old:
        previous = db.get(LoginSession, digest(old))
        if previous:
            db.delete(previous)
    db.add(
        LoginSession(
            token_hash=digest(token),
            user_id=user.id,
            expires_at=user.guest_expires_at
            or datetime.now(UTC) + timedelta(hours=settings.session_hours),
        )
    )
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=settings.secure_cookie,
        samesite="lax",
        max_age=settings.session_hours * 3600,
    )
    return profile_for(db, user)


@router.delete("/session", status_code=204)
def sign_out(
    db: DB, response: Response, token: Annotated[str | None, Cookie(alias=COOKIE)] = None
) -> None:
    if token and (login := db.get(LoginSession, digest(token))) is not None:
        db.delete(login)
        db.commit()
    response.delete_cookie(COOKIE, httponly=True, secure=settings.secure_cookie, samesite="lax")
