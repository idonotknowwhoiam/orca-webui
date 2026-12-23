"""Idempotent file transfer metadata. Object row locks serialize durable writes."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.db import utcnow
from orca_server.files.manifests import lock_blobs, publish_draft
from orca_server.files.paths import storage_key
from orca_server.files.storage import Storage, integrity_error
from orca_server.jobs.audit import audit
from orca_server.jobs.drafts import require_draft, touch_job, checked_path
from orca_server.models.identity import User
from orca_server.models.jobs import Job
from orca_server.models.storage import FileBlob, FileTransfer


def transfer_info(transfer: FileTransfer) -> dict:
    return {
        "transfer_id": transfer.id, "client_transfer_id": transfer.client_transfer_id,
        "relative_path": transfer.relative_path, "size_bytes": transfer.total_bytes,
        "sha256": transfer.sha256, "committed_offset": transfer.committed_offset,
        "expected_revision": transfer.expected_revision, "state": transfer.state,
        "published_revision": transfer.published_revision,
    }


def get_transfer(db: Session, owner_kind: str, owner_id: UUID, transfer_id: UUID, lock=False) -> FileTransfer:
    transfer = db.get(FileTransfer, transfer_id, with_for_update=lock)
    if transfer is None or transfer.owner_kind != owner_kind or transfer.owner_uuid != owner_id:
        raise ApiError(404, "transfer_not_found", "Transfer not found")
    return transfer


def begin_transfer(
    db: Session, owner_kind: str, owner_id: UUID, client_id: UUID, path: str,
    file_kind: str, size: int, digest: str, revision: int | None = None,
) -> tuple[FileTransfer, bool]:
    checked_path(path)
    existing = db.scalar(select(FileTransfer).where(
        FileTransfer.owner_kind == owner_kind, FileTransfer.owner_uuid == owner_id,
        FileTransfer.client_transfer_id == client_id,
    ).with_for_update())
    if existing is not None:
        if (existing.relative_path, existing.file_kind, existing.total_bytes, existing.sha256) != (path, file_kind, size, digest):
            raise ApiError(409, "transfer_conflict", "Transfer identity has different metadata")
        return existing, False
    transfer = FileTransfer(
        owner_kind=owner_kind, owner_uuid=owner_id, client_transfer_id=client_id,
        relative_path=path, file_kind=file_kind, total_bytes=size, sha256=digest, expected_revision=revision,
    )
    db.add(transfer)
    db.flush()
    return transfer, True


def append_chunk(storage: Storage, transfer: FileTransfer, offset: int, data: bytes, digest: str) -> int:
    if transfer.state == "abandoned":
        raise ApiError(409, "transfer_abandoned", "Transfer was abandoned")
    if transfer.state == "complete" and transfer.blob_id is None:
        raise ApiError(409, "transfer_complete", "Transfer has already been published")
    if offset + len(data) > transfer.total_bytes:
        raise integrity_error("Chunk exceeds file size", transfer.committed_offset)
    transfer.committed_offset = storage.append(transfer.id, transfer.committed_offset, offset, data, digest)
    transfer.updated_at = utcnow()
    return transfer.committed_offset


def complete_blob(db: Session, storage: Storage, transfer: FileTransfer) -> FileBlob:
    if transfer.state == "abandoned":
        raise ApiError(409, "transfer_abandoned", "Transfer was abandoned")
    if transfer.committed_offset != transfer.total_bytes:
        raise integrity_error("Upload is incomplete", transfer.committed_offset)
    if transfer.blob_id is not None:
        return lock_blobs(db, [transfer.blob_id])[transfer.blob_id]
    storage.seal(transfer.id, transfer.total_bytes, transfer.sha256)
    blob = FileBlob(
        id=transfer.id, storage_key=storage_key(transfer.id),
        size_bytes=transfer.total_bytes, sha256=transfer.sha256, state="committed",
    )
    db.add(blob)
    db.flush()
    transfer.blob_id = blob.id
    transfer.state = "complete"
    transfer.updated_at = utcnow()
    return blob


def publication(transfer: FileTransfer) -> dict:
    return {
        "entry": {"id": transfer.published_entry_uuid, "relative_path": transfer.relative_path,
                  "kind": "input", "size_bytes": transfer.total_bytes, "sha256": transfer.sha256},
        "revision": transfer.published_revision,
    }


def complete_draft(db: Session, storage: Storage, job: Job, transfer: FileTransfer, revision: int, actor: User) -> dict:
    if transfer.published_revision is not None:
        return publication(transfer)
    require_draft(job, revision)
    blob = complete_blob(db, storage, transfer)
    entry = publish_draft(db, job.draft_manifest_id, transfer.relative_path, blob.id)
    from orca_server.jobs.dependencies import validate_targets
    validate_targets(db, job)
    touch_job(job)
    transfer.published_entry_uuid = entry.id
    transfer.published_revision = job.revision
    audit(db, actor.id, "job", job.id, "publish_input", relative_path=transfer.relative_path, sha256=transfer.sha256)
    return publication(transfer)


def abandon_draft(db: Session, job: Job, transfer: FileTransfer, revision: int, actor: User) -> tuple[dict, bool]:
    if transfer.state == "abandoned":
        return {"revision": job.revision, "state": "abandoned"}, db.get(FileBlob, transfer.id) is None
    require_draft(job, revision)
    if transfer.published_revision is not None:
        raise ApiError(409, "already_published", "Published files cannot be abandoned")
    delete_staging = db.get(FileBlob, transfer.id) is None
    if transfer.blob_id is not None:
        lock_blobs(db, [transfer.blob_id])
        transfer.blob_id = None
    transfer.state = "abandoned"
    transfer.updated_at = utcnow()
    touch_job(job)
    audit(db, actor.id, "job", job.id, "abandon_transfer", relative_path=transfer.relative_path)
    return {"revision": job.revision, "state": "abandoned"}, delete_staging
