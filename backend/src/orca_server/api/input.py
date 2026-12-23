from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from orca_server.api import dto
from orca_server.api.errors import ApiError
from orca_server.api.jobs import Revision
from orca_server.auth.dependencies import browser_user
from orca_server.files.manifests import remove_draft_entry
from orca_server.files.storage import Storage
from orca_server.files.transfers import (
    abandon_draft, append_chunk, begin_transfer, complete_draft, get_transfer, transfer_info,
)
from orca_server.jobs.audit import audit
from orca_server.jobs.drafts import checked_path, get_job, input_info, require_draft, touch_job
from orca_server.models.identity import User
from orca_server.models.jobs import ManifestEntry
from orca_server.models.storage import FileBlob

router = APIRouter(prefix="/jobs/{job_id}/input", tags=["input"])


class TransferRequest(Revision):
    client_transfer_id: UUID
    relative_path: str = Field(min_length=1, max_length=4096)
    size_bytes: int = Field(ge=0, le=2**63-1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class AbandonRequest(Revision):
    confirm: Literal[True]


def storage(request: Request) -> Storage:
    return Storage(request.app.state.settings.server.file_root)


async def read_chunk(request: Request) -> tuple[int, bytes, str]:
    try:
        offset = int(request.headers["upload-offset"])
        length = int(request.headers["content-length"])
        digest = request.headers["x-chunk-sha256"]
    except (ValueError, KeyError):
        raise ApiError(400, "invalid_chunk_headers", "Upload-Offset, Content-Length and X-Chunk-SHA256 are required") from None
    if request.headers.get("content-type") != "application/octet-stream" or offset < 0 or length < 0:
        raise ApiError(400, "invalid_chunk_headers", "Invalid binary upload headers")
    if length > request.app.state.settings.server.chunk_bytes:
        raise ApiError(413, "chunk_too_large", "Chunk exceeds configured size limit")
    body = bytearray()
    async for block in request.stream():
        if len(body) + len(block) > length:
            raise ApiError(400, "length_mismatch", "Chunk exceeds declared length")
        body.extend(block)
    if len(body) != length:
        raise ApiError(400, "length_mismatch", "Chunk length mismatch")
    return offset, bytes(body), digest


@router.get("", response_model=dto.InputInfo, response_model_exclude_unset=True)
def list_input(job_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        return input_info(db, get_job(db, job_id))


@router.post("/transfers", status_code=201, response_model=dto.TransferInfo, response_model_exclude_unset=True)
def begin(job_id: UUID, data: TransferRequest, request: Request, response: Response, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        job = get_job(db, job_id, lock=True)
        require_draft(job)
        transfer, created = begin_transfer(
            db, "draft", job_id, data.client_transfer_id, data.relative_path,
            "input", data.size_bytes, data.sha256, data.revision,
        )
        if created:
            require_draft(job, data.revision)
        response.status_code = 201 if created else 200
        return transfer_info(transfer)


@router.get("/transfers/{transfer_id}", response_model=dto.TransferInfo, response_model_exclude_unset=True)
def status(job_id: UUID, transfer_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        get_job(db, job_id)
        return transfer_info(get_transfer(db, "draft", job_id, transfer_id))


@router.put("/transfers/{transfer_id}/chunks", response_model=dto.OffsetInfo, response_model_exclude_unset=True, openapi_extra=dto.CHUNK_OPENAPI)
async def chunk(job_id: UUID, transfer_id: UUID, request: Request, _user: User = Depends(browser_user)):
    offset, data, digest = await read_chunk(request)

    def write():
        with request.app.state.sessions.begin() as db:
            job = get_job(db, job_id, lock=True)
            require_draft(job)
            transfer = get_transfer(db, "draft", job_id, transfer_id, lock=True)
            return {"committed_offset": append_chunk(storage(request), transfer, offset, data, digest)}

    return await run_in_threadpool(write)


@router.post("/transfers/{transfer_id}/complete", response_model=dto.PublishedInput, response_model_exclude_unset=True)
def complete(job_id: UUID, transfer_id: UUID, data: Revision, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        job = get_job(db, job_id, lock=True)
        transfer = get_transfer(db, "draft", job_id, transfer_id, lock=True)
        return complete_draft(db, storage(request), job, transfer, data.revision, user)


@router.delete("/transfers/{transfer_id}", response_model=dto.AbandonedTransfer, response_model_exclude_unset=True)
def abandon(job_id: UUID, transfer_id: UUID, data: AbandonRequest, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        job = get_job(db, job_id, lock=True)
        transfer = get_transfer(db, "draft", job_id, transfer_id, lock=True)
        result, delete_staging = abandon_draft(db, job, transfer, data.revision, user)
    if delete_staging:
        storage(request).abandon(transfer_id)
    return result


@router.delete("/files/{entry_id}", response_model=dto.RevisionInfo, response_model_exclude_unset=True)
def remove_input(job_id: UUID, entry_id: UUID, data: Revision, request: Request, user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        job = get_job(db, job_id, lock=True)
        require_draft(job, data.revision)
        entry = db.get(ManifestEntry, entry_id)
        remove_draft_entry(db, job.draft_manifest_id, entry_id)
        if entry.relative_path == job.main_input_path:
            job.main_input_path = None
        from orca_server.jobs.dependencies import validate_targets
        db.flush()
        validate_targets(db, job)
        touch_job(job)
        audit(db, user.id, "job", job.id, "remove_input", relative_path=entry.relative_path)
        return {"revision": job.revision}


@router.get("/files/{entry_id}", response_class=FileResponse, responses=dto.FILE_RESPONSE)
def download_input(job_id: UUID, entry_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        job = get_job(db, job_id)
        entry = db.get(ManifestEntry, entry_id)
        if entry is None or entry.manifest_id not in {job.frozen_manifest_id or job.draft_manifest_id, job.prepared_manifest_id}:
            raise ApiError(404, "entry_not_found", "File not found")
        blob = db.get(FileBlob, entry.blob_id)
        return FileResponse(storage(request).blob_path(blob.id), filename=PurePosixPath(entry.relative_path).name,
                            media_type="application/octet-stream", headers={"X-File-SHA256": blob.sha256})
