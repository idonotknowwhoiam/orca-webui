from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from orca_server.api import dto
from orca_server.auth.dependencies import browser_user
from orca_server.api.errors import ApiError
from orca_server.files.metadata import JobRecord, MetadataError, ProjectRecord
from orca_server.files.tree import TreeEntry, TreeIndex, refresh_tree
from orca_server.jobs.drafts import create_tree_project, get_project, project_info
from orca_server.models.identity import User
from orca_server.models.jobs import Job, Project

router = APIRouter(tags=["projects"])


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=256, pattern=r"\S")
    description: str | None = Field(default=None, max_length=10000)
    parent_id: UUID | None = None


def project_tree(request: Request, db) -> TreeIndex:
    state = request.app.state
    state.file_tree = refresh_tree(db, state.settings.server.file_root, state.volume_id, state.file_tree)
    return state.file_tree


def tree_project(index: TreeIndex, project_id: UUID) -> TreeEntry | None:
    try:
        entry = index.get(project_id)
    except MetadataError as exc:
        raise ApiError(409, "project_unavailable", str(exc)) from exc
    if entry and (isinstance(entry.record, ProjectRecord) or entry.record is None):
        return entry
    return None


def tree_project_info(db, index: TreeIndex, entry: TreeEntry) -> dict:
    record = entry.record
    file_job_ids = [item.id for item in index.entries.values()
                    if item.parent_id == entry.id and isinstance(item.record, JobRecord)]
    legacy_count = db.scalar(select(func.count(Job.id)).where(Job.project_id == entry.id, Job.id.not_in(file_job_ids)))
    author = record.author if record else None
    return {
        "id": entry.id, "name": entry.name, "description": record.description if record else None,
        "created_by": author.id if author else None, "created_at": record.created_at if record else None,
        "job_count": len(file_job_ids) + legacy_count, "parent_id": entry.parent_id, "archived": entry.archived,
        "relative_path": entry.relative_path, "revision": record.revision if record else 0,
    }


@router.post("/projects", status_code=201, response_model=dto.ProjectInfo, response_model_exclude_unset=True)
def add_project(data: NewProject, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        index = project_tree(request, db)
        if data.parent_id:
            tree_project(index, data.parent_id)
        entry = create_tree_project(request.app.state.settings.server.file_root, index, user,
                                    data.name.strip(), data.description, data.parent_id)
        index.entries[entry.id] = entry
        return tree_project_info(db, index, entry)


@router.get("/projects", response_model=dto.Page[dto.ProjectInfo], response_model_exclude_unset=True)
def list_projects(
    request: Request, search: str | None = None, cursor: UUID | None = None, parent_id: UUID | None = None,
    archived: bool = False, limit: int = Query(50, ge=1, le=200), _user: User = Depends(browser_user),
):
    with request.app.state.sessions.begin() as db:
        index = project_tree(request, db)
        if parent_id:
            parent = tree_project(index, parent_id)
            if parent is None or parent.archived != archived:
                raise ApiError(404, "project_not_found", "Project not found in this area")
        items = {
            entry.id: entry for entry in index.entries.values()
            if (isinstance(entry.record, ProjectRecord) or entry.record is None)
            and entry.parent_id == parent_id and entry.archived == archived
            and (cursor is None or entry.id > cursor)
            and (not search or search.casefold() in entry.name.casefold())
            and entry.id not in index.unavailable
        }
        if not archived and parent_id is None:
            query = select(Project).where(Project.id.not_in(set(index.entries) | set(index.unavailable)))
            if search:
                query = query.where(Project.name.icontains(search, autoescape=True))
            if cursor is not None:
                query = query.where(Project.id > cursor)
            for item in db.scalars(query.order_by(Project.id).limit(limit + 1)):
                items[item.id] = item
        ids = sorted(items)
        return {
            "items": [tree_project_info(db, index, item) if isinstance(item, TreeEntry) else project_info(db, item)
                      for item in (items[key] for key in ids[:limit])],
            "next_cursor": ids[limit - 1] if len(ids) > limit else None,
        }


@router.get("/projects/{project_id}", response_model=dto.ProjectInfo, response_model_exclude_unset=True)
def project_detail(project_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        index = project_tree(request, db)
        entry = tree_project(index, project_id)
        return tree_project_info(db, index, entry) if entry else project_info(db, get_project(db, project_id))
