from fastapi import APIRouter, Depends, Request

from orca_server.auth.dependencies import browser_user
from orca_server.jobs.queries import dashboard
from orca_server.models.identity import User

router = APIRouter(tags=['dashboard'])


@router.get('/dashboard')
def get_dashboard(request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        return dashboard(db, request.app.state.settings.server.heartbeat_seconds)
