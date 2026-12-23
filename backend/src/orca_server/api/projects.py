from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from orca_server.api import dto
from orca_server.auth.dependencies import browser_user
from orca_server.jobs.drafts import create_project, get_project, project_info
from orca_server.models.identity import User
from orca_server.models.jobs import Project

router = APIRouter(tags=["projects"])


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=256, pattern=r"\S")
    description: str | None = Field(default=None, max_length=10000)


@router.post("/projects", status_code=201, response_model=dto.ProjectInfo, response_model_exclude_unset=True)
def add_project(data: NewProject, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        project = create_project(db, user, data.name.strip(), data.description)
        return project_info(db, project)


@router.get("/projects", response_model=dto.Page[dto.ProjectInfo], response_model_exclude_unset=True)
def list_projects(
    request: Request, search: str | None = None, cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=200), _user: User = Depends(browser_user),
):
    query = select(Project).order_by(Project.id).limit(limit + 1)
    if search:
        query = query.where(Project.name.icontains(search, autoescape=True))
    if cursor is not None:
        query = query.where(Project.id > cursor)
    with request.app.state.sessions.begin() as db:
        projects = db.scalars(query).all()
        return {"items": [project_info(db, item) for item in projects[:limit]],
                "next_cursor": projects[limit - 1].id if len(projects) > limit else None}


@router.get("/projects/{project_id}", response_model=dto.ProjectInfo, response_model_exclude_unset=True)
def project_detail(project_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        return project_info(db, get_project(db, project_id))
