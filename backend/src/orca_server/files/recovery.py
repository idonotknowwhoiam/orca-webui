"""Startup reconciliation of filesystem operations after transaction interruption."""
import logging

from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.files.logs import log_object_id
from orca_server.files.storage import Storage
from orca_server.models.storage import FileBlob, FileTransfer, LogStream

logger = logging.getLogger(__name__)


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
