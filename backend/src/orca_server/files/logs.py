from uuid import UUID, uuid5

from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.db import utcnow
from orca_server.files.manifests import lock_blobs
from orca_server.files.paths import storage_key
from orca_server.files.storage import Storage, integrity_error
from orca_server.models.storage import FileBlob, LogStream


def log_object_id(attempt_id: UUID, channel: str) -> UUID:
    return uuid5(attempt_id, f"orca-log:{channel}")


def get_log(db: Session, attempt_id: UUID, channel: str, lock=False) -> LogStream:
    if channel not in {"stdout", "stderr"}:
        raise ApiError(404, "channel_not_found", "Log channel not found")
    stream = db.get(LogStream, (attempt_id, channel), with_for_update=lock)
    if stream is None:
        raise ApiError(404, "channel_not_found", "Log stream not found")
    return stream


def append_log(storage: Storage, stream: LogStream, offset: int, data: bytes, digest: str) -> int:
    if stream.final_blob_id and offset + len(data) > stream.committed_offset:
        raise integrity_error("Log is sealed", stream.committed_offset)
    stream.committed_offset = storage.append(log_object_id(stream.attempt_id, stream.channel), stream.committed_offset, offset, data, digest)
    stream.updated_at = utcnow()
    return stream.committed_offset


def seal_log(db: Session, storage: Storage, stream: LogStream, size: int, digest: str) -> FileBlob:
    if size != stream.committed_offset:
        raise integrity_error("Log seal size differs from committed offset", stream.committed_offset)
    if stream.final_blob_id:
        blob = lock_blobs(db, [stream.final_blob_id])[stream.final_blob_id]
        if (blob.size_bytes, blob.sha256) != (size, digest):
            raise ApiError(409, "log_seal_conflict", "Sealed log metadata differs")
        return blob
    object_id = log_object_id(stream.attempt_id, stream.channel)
    storage.seal(object_id, size, digest)
    blob = FileBlob(id=object_id, size_bytes=size, sha256=digest, storage_key=storage_key(object_id))
    db.add(blob)
    db.flush()
    stream.final_blob_id = blob.id
    stream.updated_at = utcnow()
    return blob
