from dataclasses import dataclass
from uuid import UUID
import secrets

from fastapi import Depends, Request
from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.config import token_hash
from orca_server.db import queue_lock, utcnow
from orca_server.models.identity import Computer, Session, User

SESSION_COOKIE = "session_id"


def check_origin(request: Request) -> None:
    if request.headers.get("origin") != request.app.state.settings.server.public_origin:
        raise ApiError(403, "invalid_origin", "Request origin is not allowed")


@dataclass(frozen=True)
class BrowserIdentity:
    user: User
    session: Session


def browser_identity(request: Request) -> BrowserIdentity:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "authentication_required", "Sign in required")
    with request.app.state.sessions.begin() as db:
        row = db.execute(
            select(Session, User).join(User, User.id == Session.user_id).where(
                Session.token_hash == token_hash(token), Session.expires_at > utcnow(), User.active
            )
        ).one_or_none()
        if row is None:
            raise ApiError(401, "authentication_required", "Session expired or revoked")
        session, user = row
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
        csrf_token = request.headers.get("x-csrf-token", "")
        if not secrets.compare_digest(csrf_token.encode(), session.csrf_token.encode()):
            raise ApiError(403, "invalid_csrf", "CSRF validation failed")
    return BrowserIdentity(user, session)


def browser_user(identity: BrowserIdentity = Depends(browser_identity)) -> User:
    return identity.user


def agent_computer(request: Request) -> Computer:
    scheme, separator, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not separator or not credential:
        raise ApiError(401, "agent_authentication_required", "Computer token required")
    with request.app.state.sessions.begin() as db:
        computer = db.scalar(select(Computer).where(Computer.token_hash == token_hash(credential), Computer.active))
        if computer is None:
            raise ApiError(401, "agent_authentication_required", "Invalid computer credential")
        return computer


def require_computer_scope(computer: Computer, owner_id: UUID) -> None:
    if computer.id != owner_id:
        raise ApiError(403, "wrong_computer", "Resource belongs to another computer")


def bind_installation(sessions, computer_id: UUID, installation_id: UUID) -> None:
    mismatch = False
    with sessions.begin() as db:
        queue_lock(db)
        computer = db.get(Computer, computer_id, with_for_update=True)
        if computer is None or not computer.active:
            raise ApiError(401, "agent_authentication_required", "Computer is disabled")
        if computer.installation_id is None:
            computer.installation_id = installation_id
        elif computer.installation_id != installation_id:
            if not computer.reconciliation_required or computer.reconciliation_reason != "installation_mismatch":
                computer.queue_revision += 1
            computer.reconciliation_required = True
            computer.reconciliation_reason = "installation_mismatch"
            mismatch = True
    # Persist the reconciliation flag before returning the conflict.
    if mismatch:
        raise ApiError(409, "installation_mismatch", "Computer installation requires reconciliation")


def installed_computer(request: Request, computer: Computer = Depends(agent_computer)) -> Computer:
    try:
        installation_id = UUID(request.headers["x-agent-installation"])
    except (KeyError, ValueError):
        raise ApiError(403, "installation_required", "Valid installation identifier required") from None
    if computer.installation_id is None:
        raise ApiError(409, "installation_required", "Poll to register this installation first")
    bind_installation(request.app.state.sessions, computer.id, installation_id)
    return computer
