from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from orca_server.api import dto
from orca_server.api.errors import ApiError
from orca_server.auth.dependencies import browser_user
from orca_server.db import utcnow
from orca_server.jobs.dispatch import reservation
from orca_server.models.identity import Computer, User
from orca_server.models.jobs import Job

router = APIRouter(tags=["computers"])


def computer_info(db, computer: Computer, heartbeat: int) -> dict:
    info = {field: getattr(computer, field) for field in (
        "id", "name", "active", "last_seen_at", "orca_version", "configured_cores", "configured_memory_mib",
        "cpu_pct", "ram_used_bytes", "ram_total_bytes", "disk_free_bytes", "disk_total_bytes",
        "queue_paused", "queue_revision", "reconciliation_required", "reconciliation_reason", "health_message", "observed_at",
    )}
    info["queue_link"] = f"/jobs/queue?computer={computer.id}"
    info["online"] = computer.active and computer.last_seen_at is not None and computer.last_seen_at >= utcnow() - timedelta(seconds=heartbeat * 3)
    active = reservation(db, computer.id)
    if active is not None:
        job = db.get(Job, active.job_id)
        info["active_job"] = {"id": job.id, "title": job.title, "state": job.state, "attempt_id": active.id}
    else:
        info["active_job"] = None
    return info


@router.get("/computers", response_model=list[dto.ComputerInfo], response_model_exclude_unset=True)
def computers(request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        return [computer_info(db, computer, request.app.state.settings.server.heartbeat_seconds)
                for computer in db.scalars(select(Computer).order_by(Computer.name))]


@router.get("/computers/{computer_id}", response_model=dto.ComputerInfo, response_model_exclude_unset=True)
def computer_detail(computer_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        computer = db.get(Computer, computer_id)
        if computer is None:
            raise ApiError(404, "computer_not_found", "Computer not found")
        return computer_info(db, computer, request.app.state.settings.server.heartbeat_seconds)
