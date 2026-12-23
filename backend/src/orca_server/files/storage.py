"""Durable server-side bytes; callers serialize an object's writes with its DB row."""

from hashlib import sha256
import os
from pathlib import Path
from uuid import UUID

from orca_server.api.errors import ApiError
from orca_server.files.paths import storage_key

BLOCK_BYTES = 1024 * 1024


def fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return sha256_stream(stream)


def sha256_stream(stream) -> str:
    digest = sha256()
    for block in iter(lambda: stream.read(BLOCK_BYTES), b""):
        digest.update(block)
    return digest.hexdigest()


def integrity_error(message: str, offset: int) -> ApiError:
    return ApiError(409, "storage_conflict", message, {"committed_offset": offset})


class Storage:
    def __init__(self, root: Path):
        self.root = root

    def blob_path(self, object_id: UUID) -> Path:
        return self.root / storage_key(object_id)

    def part_path(self, object_id: UUID) -> Path:
        return self.blob_path(object_id).with_suffix(".part")

    def ensure_parent(self, path: Path) -> None:
        for directory in (self.root / "objects", path.parent):
            directory.mkdir(exist_ok=True)
            # fsync even after an interrupted earlier directory creation.
            fsync_directory(directory.parent)

    def append(self, object_id: UUID, committed: int, offset: int, data: bytes, digest: str) -> int:
        if sha256(data).hexdigest() != digest:
            raise integrity_error("Chunk checksum mismatch", committed)
        if offset < 0 or offset > committed or (offset < committed < offset + len(data)):
            raise integrity_error("Unexpected upload offset", committed)
        final = self.blob_path(object_id)
        part = self.part_path(object_id)
        path = final if final.exists() else part
        if not path.exists() and committed:
            raise integrity_error("Committed file prefix is missing", committed)
        if path == final:
            if final.stat().st_size != committed or offset + len(data) > committed:
                raise integrity_error("Sealed file differs from committed prefix", committed)
            with final.open("rb") as stream:
                stream.seek(offset)
                if stream.read(len(data)) != data:
                    raise integrity_error("Repeated bytes differ", committed)
            return committed
        self.ensure_parent(part)
        try:
            stream = part.open("r+b")
        except FileNotFoundError:
            stream = part.open("x+b")
            fsync_directory(part.parent)
        with stream:
            size = os.fstat(stream.fileno()).st_size
            if size < committed:
                raise integrity_error("Committed file prefix is incomplete", committed)
            if size > committed:
                stream.truncate(committed)
                stream.flush()
                os.fsync(stream.fileno())
            stream.seek(offset)
            if offset < committed:
                if stream.read(len(data)) != data:
                    raise integrity_error("Repeated bytes differ", committed)
                return committed
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return offset + len(data)

    def seal(self, object_id: UUID, size: int, digest: str) -> Path:
        final = self.blob_path(object_id)
        part = self.part_path(object_id)
        self.ensure_parent(final)
        if final.exists():
            self.verify(final, size, digest)
            fsync_directory(final.parent)
            return final
        if not part.exists() and size == 0:
            with part.open("xb") as stream:
                stream.flush()
                os.fsync(stream.fileno())
        if not part.exists():
            raise integrity_error("Upload has no saved bytes", size)
        with part.open("r+b") as stream:
            actual = os.fstat(stream.fileno()).st_size
            if actual < size:
                raise integrity_error("Upload is incomplete", actual)
            if actual > size:
                stream.truncate(size)
            stream.seek(0)
            if sha256_stream(stream) != digest:
                raise integrity_error("Full checksum mismatch", size)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(part, final)
        fsync_directory(final.parent)
        return final

    @staticmethod
    def verify(path: Path, size: int, digest: str) -> None:
        if not path.is_file() or path.stat().st_size != size or file_digest(path) != digest:
            raise integrity_error("Saved object failed integrity verification", size)

    def abandon(self, object_id: UUID) -> None:
        part = self.part_path(object_id)
        part.unlink(missing_ok=True)
        # A rename before a rolled-back publication may have left staging bytes at the final path.
        self.blob_path(object_id).unlink(missing_ok=True)
        if part.parent.exists():
            fsync_directory(part.parent)

    def reconcile_prefix(self, object_id: UUID, committed: int, digest: str | None = None) -> None:
        """Recover only bytes beyond the committed database cursor."""
        final, part = self.blob_path(object_id), self.part_path(object_id)
        if final.exists():
            if part.exists() or final.stat().st_size != committed:
                raise integrity_error("Sealed object differs from committed cursor", committed)
            if digest is not None:
                self.verify(final, committed, digest)
            return
        if not part.exists():
            if committed:
                raise integrity_error("Committed file prefix is missing", committed)
            return
        with part.open("r+b") as stream:
            size = os.fstat(stream.fileno()).st_size
            if size < committed:
                raise integrity_error("Committed file prefix is incomplete", committed)
            if size > committed:
                stream.truncate(committed)
                stream.flush()
                os.fsync(stream.fileno())
            if digest is not None:
                stream.seek(0)
                if sha256_stream(stream) != digest:
                    raise integrity_error("Committed full checksum differs", committed)
