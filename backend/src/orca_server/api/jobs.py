from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, tuple_

from orca_server.api import dto
from orca_server.api.errors import ApiError
from orca_server.api.projects import project_tree, tree_project
from orca_server.auth.dependencies import browser_user
from orca_server.db import queue_lock
from orca_server.files.storage import Storage
from orca_server.jobs.drafts import create_job, get_job, job_info, patch_job, require_draft
from orca_server.jobs.queue import cancel, move, retry, submit
from orca_server.models.identity import User
from orca_server.models.jobs import JOB_STATES, Job, Project, TERMINAL_STATES, WAITING_STATES

router = APIRouter(tags=["jobs"])


class NewJob(BaseModel):
    project_id: UUID
    title: str = Field(min_length=1, max_length=256, pattern=r"\S")


class Revision(BaseModel):
    revision: int = Field(ge=0, le=2**63-1)


class DraftPatch(Revision):
    title: str | None = Field(default=None, min_length=1, max_length=256, pattern=r"\S")
    computer_id: UUID | None = None
    main_input_path: str | None = None

    @model_validator(mode="after")
    def title_required_if_given(self):
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null")
        return self


class SubmitJob(Revision):
    computer_id: UUID


class JobPage(BaseModel):
    items: list[dto.JobInfo]
    next_cursor: str | None


@router.post("/jobs", status_code=201, response_model=dto.JobInfo, response_model_exclude_unset=True)
def add_job(data: NewJob, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        entry = tree_project(project_tree(request, db), data.project_id)
        if entry and entry.archived:
            raise ApiError(409, "project_archived", "Select a project in the working tree")
        if entry and db.get(Project, entry.id) is None:
            record = entry.record
            db.add(Project(id=entry.id, name=entry.name, description=record.description,
                           created_by=record.author.id if record.author and db.get(User, record.author.id) else user.id,
                           created_at=record.created_at))
            db.flush()
        return job_info(db, create_job(db, user, data.project_id, data.title.strip()))


@router.get("/jobs", response_model=JobPage, response_model_exclude_unset=True)
def list_jobs(
    request: Request, cursor: str | None = Query(None, max_length=100), limit: int = Query(50, ge=1, le=200),
    project_id: UUID | None = None, search: str | None = None, state: str | None = None,
    computer_id: UUID | None = None, view: Literal["all", "queue", "active", "completed", "archived"] = "all",
    sort: Literal["created_desc", "created_asc"] | None = None,
    _user: User = Depends(browser_user),
):
    query = select(Job).limit(limit + 1)
    try:
        if sort is None:
            query = query.order_by(Job.id)
            if cursor is not None:
                query = query.where(Job.id > UUID(cursor))
        else:
            newest_first = sort == "created_desc"
            query = query.order_by(Job.created_at.desc(), Job.id.desc()) if newest_first else query.order_by(Job.created_at, Job.id)
            if cursor is not None:
                timestamp, job_id = cursor.split("~", 1)
                created_at = datetime.fromisoformat(timestamp)
                if created_at.tzinfo is None:
                    raise ValueError("Expected timezone in cursor")
                boundary = (created_at, UUID(job_id))
                key = tuple_(Job.created_at, Job.id)
                query = query.where(key < boundary if newest_first else key > boundary)
    except ValueError:
        raise ApiError(422, "invalid_cursor", "Invalid jobs cursor") from None
    if project_id:
        query = query.where(Job.project_id == project_id)
    if computer_id:
        query = query.where(Job.computer_id == computer_id)
    if search:
        query = query.where(Job.title.icontains(search, autoescape=True))
    if state:
        requested_states = set(state.split(","))
        query = query.where(Job.state.in_([value for value in JOB_STATES if value in requested_states]))
    query = query.where(Job.archived_at.is_not(None) if view == "archived" else Job.archived_at.is_(None))
    states = {
        "queue": WAITING_STATES, "active": ("preparing", "running", "transferring_results"),
        "completed": TERMINAL_STATES,
    }
    if view in states:
        query = query.where(Job.state.in_(states[view]))
    with request.app.state.sessions.begin() as db:
        jobs = db.scalars(query).all()
        next_cursor = None
        if len(jobs) > limit:
            last = jobs[limit - 1]
            next_cursor = str(last.id) if sort is None else f"{last.created_at.isoformat()}~{last.id}"
        return {"items": [job_info(db, job) for job in jobs[:limit]], "next_cursor": next_cursor}


@router.get("/jobs/{job_id}", response_model=dto.JobInfo, response_model_exclude_unset=True)
def job_detail(job_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        return job_info(db, get_job(db, job_id))


@router.patch("/jobs/{job_id}/draft", response_model=dto.JobInfo, response_model_exclude_unset=True)
def update_draft(job_id: UUID, data: DraftPatch, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        require_draft(job, data.revision)
        patch_job(db, job, user, data.model_dump(exclude_unset=True, exclude={"revision"}))
        return job_info(db, job)


@router.post("/jobs/{job_id}/submit", response_model=dto.JobInfo, response_model_exclude_unset=True)
def submit_job(job_id: UUID, data: SubmitJob, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        submit(db, Storage(request.app.state.settings.server.file_root), job, user, data.revision, data.computer_id)
        return job_info(db, job)


class MoveJob(Revision):
    computer_id: UUID
    from_queue_revision: int = Field(ge=0, le=2**63-1)
    to_queue_revision: int = Field(ge=0, le=2**63-1)
    position: int | None = Field(default=None, gt=0, le=2**63-1)


@router.post("/jobs/{job_id}/move", response_model=dto.MoveInfo, response_model_exclude_unset=True)
def move_job(job_id: UUID, data: MoveJob, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        return move(db, get_job(db, job_id, lock=True), user, data)


@router.post("/jobs/{job_id}/cancel", response_model=dto.JobInfo, response_model_exclude_unset=True)
def cancel_job(job_id: UUID, data: Revision, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        cancel(db, job, user, data.revision)
        return job_info(db, job)


@router.post("/jobs/{job_id}/retry", response_model=dto.JobInfo, response_model_exclude_unset=True)
def retry_job(job_id: UUID, data: Revision, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        retry(db, job, user, data.revision)
        return job_info(db, job)


class DependencyItem(BaseModel):
    source_job_id: UUID
    source_path: str = Field(min_length=1, max_length=4096)
    target_path: str = Field(min_length=1, max_length=4096)


class DependencySet(Revision):
    items: list[DependencyItem]


@router.put("/jobs/{job_id}/dependencies", response_model=dto.JobInfo, response_model_exclude_unset=True)
def update_dependencies(job_id: UUID, data: DependencySet, request: Request, user: User = Depends(browser_user)):
    from orca_server.jobs.dependencies import replace_dependencies

    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        replace_dependencies(db, job, user, data.revision, data.items)
        db.flush()
        return job_info(db, job)


class ArchiveJob(Revision):
    archived: bool


class DeleteJob(Revision):
    confirm: Literal[True]


@router.post("/jobs/{job_id}/archive", response_model=dto.JobInfo, response_model_exclude_unset=True)
def archive_job(job_id: UUID, data: ArchiveJob, request: Request, user: User = Depends(browser_user)):
    from orca_server.jobs.history import archive

    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        job = get_job(db, job_id, lock=True)
        archive(db, job, user, data.revision, data.archived)
        return job_info(db, job)


@router.delete("/jobs/{job_id}", status_code=204)
def remove_job(job_id: UUID, data: DeleteJob, request: Request, user: User = Depends(browser_user)):
    from orca_server.jobs.history import delete_job
    from orca_server.files.cleanup import cleanup_abandoned, collect_garbage

    with request.app.state.sessions.begin() as db:
        queue_lock(db)
        delete_job(db, get_job(db, job_id, lock=True), user, data.revision)
    files = Storage(request.app.state.settings.server.file_root)
    collect_garbage(request.app.state.sessions, files)
    cleanup_abandoned(request.app.state.sessions, files)
    return Response(status_code=204)
