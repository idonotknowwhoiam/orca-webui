from hashlib import sha256
from uuid import UUID

from orca_server.files.storage import Storage
from orca_server.main import create_app
from test_draft_contract import authenticated, begin, chunk, create_draft


def test_restart_discards_only_uncommitted_tail_and_replays_renamed_blob(migrated, api_client):
    storage = Storage(migrated.server.file_root)
    content = b'confirmed prefix and suffix'
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        transfer = begin(client, headers, job, 'source.inp', content)
        object_id = UUID(transfer.split('/')[-1])
        assert chunk(client, headers, transfer, content[:9], 0).status_code == 200
        part = storage.part_path(object_id)
        with part.open('ab') as file:
            file.write(b'uncommitted bytes')
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        assert part.read_bytes() == content[:9]
        assert chunk(client, headers, transfer, content[9:], 9).status_code == 200
        # Simulate storage rename/fsync before database transaction commit.
        storage.seal(object_id, len(content), sha256(content).hexdigest())
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        assert client.get('/api/v1/health/ready').status_code == 200
        result = client.post(transfer + '/complete', headers=headers, json={'revision': job['revision']})
        assert result.status_code == 200, result.text
        assert client.post(transfer + '/complete', headers=headers, json={'revision': job['revision']}).json() == result.json()
        assert storage.blob_path(object_id).read_bytes() == content


def test_restart_diagnoses_missing_confirmed_bytes_without_recreating(migrated, api_client):
    storage = Storage(migrated.server.file_root)
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        transfer = begin(client, headers, job, 'source.inp', b'complete')
        assert chunk(client, headers, transfer, b'complete', 0).status_code == 200
        path = storage.part_path(UUID(transfer.split('/')[-1]))
        path.write_bytes(b'part')
    with api_client(create_app(migrated)) as client:
        assert client.get('/api/v1/health/ready').status_code == 503
        assert path.read_bytes() == b'part'


def test_deleting_blob_cannot_gain_reference_during_row_lock_race(migrated, api_client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from uuid import uuid4
    import pytest
    from orca_server.api.errors import ApiError
    from orca_server.files.manifests import lock_blobs
    from orca_server.files.paths import storage_key
    from orca_server.models.storage import FileBlob

    app = create_app(migrated)
    with api_client(app):
        blob_id = uuid4()
        with app.state.sessions.begin() as db:
            db.add(FileBlob(id=blob_id, storage_key=storage_key(blob_id), size_bytes=0, sha256=sha256(b'').hexdigest()))
        marked = Event()
        trying = Event()

        def mark():
            with app.state.sessions.begin() as db:
                lock_blobs(db, [blob_id])[blob_id].state = 'deleting'
                db.flush()
                marked.set()
                assert trying.wait(5)

        def create_reference():
            assert marked.wait(5)
            with pytest.raises(ApiError, match='unavailable'), app.state.sessions.begin() as db:
                trying.set()
                lock_blobs(db, [blob_id])

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(mark)
            second = pool.submit(create_reference)
            first.result(timeout=10)
            second.result(timeout=10)


def test_disk_full_does_not_advance_durable_cursor(migrated, api_client, monkeypatch):
    import errno
    storage = Storage(migrated.server.file_root)
    content = b'first-second-third'
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        transfer = begin(client, headers, job, 'data.bin', content)
        assert chunk(client, headers, transfer, content[:5], 0).status_code == 200
        normal_append = Storage.append
        def disk_full(self, object_id, committed, offset, data, digest):
            # Simulate a partial physical write before an ENOSPC error, before DB commit.
            with self.part_path(object_id).open('ab') as file:
                file.write(data[:3])
            raise OSError(errno.ENOSPC, 'simulated disk full')
        monkeypatch.setattr(Storage, 'append', disk_full)
        assert chunk(client, headers, transfer, content[5:], 5).status_code == 503
        assert client.get(transfer).json()['committed_offset'] == 5
        assert storage.part_path(UUID(transfer.split('/')[-1])).read_bytes().startswith(content[:5])
        monkeypatch.setattr(Storage, 'append', normal_append)
        assert chunk(client, headers, transfer, content[5:], 5).status_code == 200
        complete = client.post(transfer + '/complete', headers=headers, json={'revision': job['revision']})
        assert complete.status_code == 200
        assert storage.blob_path(UUID(transfer.split('/')[-1])).read_bytes() == content
