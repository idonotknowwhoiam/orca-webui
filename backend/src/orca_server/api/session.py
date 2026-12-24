from collections import deque
from datetime import datetime
from threading import Lock
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete

from orca_server.api.errors import ApiError
from orca_server.auth.dependencies import BrowserIdentity, SESSION_COOKIE, browser_identity, check_origin
from orca_server.auth.identity import authenticate_user, create_session
from orca_server.db import utcnow
from orca_server.models.identity import Session, User

router = APIRouter(tags=["session"])


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class PublicUser(BaseModel):
    id: UUID
    username: str
    can_enroll_agents: bool


class SessionInfo(BaseModel):
    user: PublicUser
    csrf_token: str
    expires_at: datetime


def session_info(user: User, session: Session, can_enroll_agents: bool) -> SessionInfo:
    return SessionInfo(
        user=PublicUser(id=user.id, username=user.username, can_enroll_agents=can_enroll_agents),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


class LoginLimiter:
    """Bounded application-wide sliding window; one server process."""

    def __init__(self, capacity: int = 30, interval: int = 60):
        self.capacity = capacity
        self.interval = interval
        self.attempts: deque[float] = deque()
        self.lock = Lock()

    def check(self) -> None:
        now = monotonic()
        with self.lock:
            while self.attempts and self.attempts[0] <= now - self.interval:
                self.attempts.popleft()
            if len(self.attempts) >= self.capacity:
                raise ApiError(429, "login_rate_limited", "Too many login attempts; try again later")
            self.attempts.append(now)


@router.post("/session", response_model=SessionInfo)
def login(data: Login, request: Request, response: Response) -> SessionInfo:
    check_origin(request)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise ApiError(400, "invalid_content_type", "Login requires JSON")
    request.app.state.login_limiter.check()
    settings = request.app.state.settings.server
    with request.app.state.sessions.begin() as db:
        user = authenticate_user(db, data.username, data.password)
        if user is None:
            raise ApiError(401, "invalid_credentials", "Invalid username or password")
        db.execute(delete(Session).where(Session.expires_at <= utcnow()))
        token, session = create_session(db, user, settings.session_ttl_seconds)
        info = session_info(user, session, request.app.state.settings.can_enroll_agents(user.username))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=settings.session_ttl_seconds,
        httponly=True, secure=settings.public_origin.startswith("https:"), samesite="lax", path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return info


@router.get("/session", response_model=SessionInfo)
def current_session(request: Request, response: Response, identity: BrowserIdentity = Depends(browser_identity)) -> SessionInfo:
    response.headers["Cache-Control"] = "no-store"
    return session_info(identity.user, identity.session,
                        request.app.state.settings.can_enroll_agents(identity.user.username))


@router.delete("/session", status_code=204)
def logout(request: Request, identity: BrowserIdentity = Depends(browser_identity)) -> Response:
    with request.app.state.sessions.begin() as db:
        db.execute(delete(Session).where(Session.id == identity.session.id))
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True,
        secure=request.app.state.settings.server.public_origin.startswith("https:"), samesite="lax",
    )
    return response
