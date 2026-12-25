"""Startup reconciliation of filesystem operations after transaction interruption."""
import logging
import os
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.db import lock_jobs, queue_lock, tree_lock
from orca_server.files.logs import log_object_id
from orca_server.files.metadata import MetadataError, Record, RelativePath, Sha256, read_record, revise, save_record
from orca_server.files.paths import PathError, open_directory, open_regular_at
from orca_server.files.storage import Storage, move_noreplace, sha256_stream
from orca_server.files.volume import open_volume
from orca_server.models.attempts import Reservation
from orca_server.models.jobs import OperationReceipt, QueueEntry
from orca_server.models.storage import FileBlob, FileTransfer, LogStream

logger = logging.getLogger(__name__)


class Operation(Record):
    kind: str
    volume_id: UUID
    created_at: AwareDatetime
    entity_ids: tuple[UUID, ...]
    expected_revisions: dict[UUID, int]
    source: RelativePath
    destination: RelativePath
    # For files hash the bytes. For directories hash the identifying record inside.
    record_name: Literal[".orca-project.json", ".orca-job.json", ".orca-attempt.json"] | None = None
    sha256: Sha256
    stage: Literal["planned", "moved", "conflict"] = "planned"
    reason: str | None = None

    @property
    def path(self) -> str:
        return f".ops/{self.id}.json"


def begin_operation(root: Path, operation: Operation) -> None:
    open_volume(root, expected_id=operation.volume_id)
    save_record(root, operation.path, operation)


def read_operations(root: Path, volume_id: UUID) -> tuple[Operation, ...]:
    open_volume(root, expected_id=volume_id)
    with open_directory(root, ".ops") as directory:
        names = sorted(os.listdir(directory))
    operations = []
    for name in names:
        if not name.endswith(".json") or name.startswith(("prepare-", "submit-", "reserve-")):
            continue
        operation = read_record(root, f".ops/{name}", Operation)
        if operation.volume_id != volume_id or operation.path != f".ops/{name}":
            raise MetadataError(f"Operation has an unexpected identity or volume: .ops/{name}")
        operations.append(operation)
    return tuple(sorted(operations, key=lambda operation: (operation.created_at, operation.id)))


def _entry_digest(root: Path, path: str, record_name: str | None) -> str | None:
    parent, _, name = path.rpartition("/")
    with open_directory(root, parent) as directory:
        try:
            os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if record_name is None:
            with open_regular_at(directory, name) as stream:
                return sha256_stream(stream)
        with open_directory(root, path) as folder, open_regular_at(folder, record_name) as stream:
            return sha256_stream(stream)


def apply_move(root: Path, operation: Operation) -> Operation:
    """Move once, or recognize the same content already at the destination."""
    if operation.stage == "conflict":
        return operation
    try:
        source = _entry_digest(root, operation.source, operation.record_name)
        destination = _entry_digest(root, operation.destination, operation.record_name)
        if operation.stage == "planned" and source == operation.sha256 and destination is None:
            move_noreplace(root, operation.source, operation.destination)
        elif source is not None or destination != operation.sha256:
            raise MetadataError("The source or destination differs from the saved intent")
        else:
            parents = {path.rpartition("/")[0] for path in (operation.source, operation.destination)}
            for parent in parents:
                with open_directory(root, parent) as directory:
                    os.fsync(directory)
        if operation.stage == "moved":
            return operation
        updated = revise(operation, stage="moved")
    except (MetadataError, PathError, FileExistsError) as exc:
        updated = revise(operation, stage="conflict", reason=str(exc))
    save_record(root, operation.path, updated, expected_revision=operation.revision)
    return updated


def resume_move(sessions, root: Path, operation: Operation, confirm) -> Operation:
    """Keep the move intent until the DB-side acknowledgement has committed."""
    operation_id = operation.id
    with sessions.begin() as db:
        tree_lock(db)
        lock_jobs(db, operation.entity_ids)
        open_volume(root, expected_id=operation.volume_id)
        operation = read_record(root, operation.path, Operation)
        receipt = db.get(OperationReceipt, operation_id)
        if receipt is None:
            operation = apply_move(root, operation)
            if operation.stage == "conflict":
                return operation
            queue_lock(db)
            confirm(db, operation)
            db.add(OperationReceipt(id=operation_id, volume_id=operation.volume_id, kind=operation.kind))
        elif receipt.volume_id != operation.volume_id or receipt.kind != operation.kind or operation.stage != "moved":
            raise MetadataError(f"Operation receipt conflicts with {operation.path}")
    with sessions.begin() as db:
        tree_lock(db)
        with open_directory(root, ".ops") as directory:
            try:
                os.unlink(f"{operation_id}.json", dir_fd=directory)
            except FileNotFoundError:
                pass
            os.fsync(directory)
    return operation


def reconcile_moves(sessions, root: Path, volume_id: UUID) -> dict[UUID, str]:
    conflicts = {}
    for operation in read_operations(root, volume_id):
        # Other operations have their own confirmation rules and must supply a handler.
        if operation.kind != "relocate_record" or operation.record_name is None:
            message = "No recovery handler for this move"
        else:
            try:
                result = resume_move(sessions, root, operation, _confirm_relocation)
            except (MetadataError, OSError) as exc:
                message = str(exc)
            else:
                if result.stage != "conflict":
                    continue
                message = result.reason or "Move could not be confirmed"
        for entity_id in operation.entity_ids:
            conflicts[entity_id] = f"{operation.path}: {message}"
    return conflicts


def _confirm_relocation(db, operation: Operation) -> None:
    for model, column in ((QueueEntry, QueueEntry.job_id), (Reservation, Reservation.job_id)):
        references = db.scalars(select(model).where(model.volume_id == operation.volume_id,
                                                   column.in_(operation.entity_ids)))
        for reference in references:
            if reference.last_path == operation.source or reference.last_path.startswith(f"{operation.source}/"):
                reference.last_path = operation.destination + reference.last_path[len(operation.source):]


def reconcile_storage(sessions, storage: Storage) -> int:
    failures = 0
    with sessions.begin() as db:
        transfer_ids = list(db.scalars(select(FileTransfer.id)))
        streams = list(db.execute(select(LogStream.attempt_id, LogStream.channel)))
        blob_ids = list(db.scalars(select(FileBlob.id).where(FileBlob.state == 'committed')))
    for transfer_id in transfer_ids:
        try:
            with sessions.begin() as db:
                transfer = db.get(FileTransfer, transfer_id, with_for_update=True)
                if transfer is None or transfer.blob_id is not None:
                    continue
                if transfer.state == 'complete' and transfer.published_revision is not None:
                    continue
                if transfer.state == 'abandoned':
                    if db.get(FileBlob, transfer.id) is None:
                        storage.abandon(transfer.id)
                    continue
                digest = transfer.sha256 if transfer.committed_offset == transfer.total_bytes else None
                storage.reconcile_prefix(transfer.id, transfer.committed_offset, digest)
        except (ApiError, OSError) as exc:
            failures += 1
            logger.error('Transfer recovery failed for %s (%s)', transfer_id, type(exc).__name__)
    for attempt_id, channel in streams:
        try:
            with sessions.begin() as db:
                stream = db.get(LogStream, (attempt_id, channel), with_for_update=True)
                if stream is not None and stream.final_blob_id is None:
                    storage.reconcile_prefix(log_object_id(attempt_id, channel), stream.committed_offset)
        except (ApiError, OSError) as exc:
            failures += 1
            logger.error('Log recovery failed for %s/%s (%s)', attempt_id, channel, type(exc).__name__)
    for blob_id in blob_ids:
        try:
            with sessions.begin() as db:
                blob = db.get(FileBlob, blob_id, with_for_update=True)
                if blob is not None and blob.state == 'committed':
                    storage.verify(storage.blob_path(blob.id), blob.size_bytes, blob.sha256)
        except (ApiError, OSError) as exc:
            failures += 1
            logger.error('Blob recovery failed for %s (%s)', blob_id, type(exc).__name__)
    return failures
