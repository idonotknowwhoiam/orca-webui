"""Read-only verification of all committed blobs and published file references."""
import sys

from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.config import load_settings
from orca_server.db import create_db_engine, session_factory
from orca_server.files.storage import Storage
from orca_server.models.jobs import ManifestEntry
from orca_server.models.storage import FileBlob, FileTransfer, LogStream


def verify_files(db, storage: Storage) -> int:
    references = set(db.scalars(select(ManifestEntry.blob_id).distinct()))
    references.update(db.scalars(select(FileTransfer.blob_id).where(FileTransfer.blob_id.is_not(None)).distinct()))
    references.update(db.scalars(select(LogStream.final_blob_id).where(LogStream.final_blob_id.is_not(None)).distinct()))
    verified = 0
    for blob in db.scalars(select(FileBlob).execution_options(yield_per=100)):
        if blob.state != 'committed':
            if blob.id in references:
                raise ValueError('Referenced blob is not committed')
            continue
        storage.verify(storage.blob_path(blob.id), blob.size_bytes, blob.sha256)
        references.discard(blob.id)
        verified += 1
    if references:
        raise ValueError('Blob references are missing')
    return verified


def main():
    settings = load_settings()
    engine = create_db_engine(settings)
    try:
        with session_factory(engine).begin() as db:
            print(f'Verified {verify_files(db, Storage(settings.server.file_root))} committed objects')
    except (ApiError, ValueError, OSError, RuntimeError) as exc:
        print(f'File verification failed ({type(exc).__name__})', file=sys.stderr)
        sys.exit(1)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
