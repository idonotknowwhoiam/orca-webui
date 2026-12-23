from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest

from orca_agent.state import State


def test_v1_journal_migrates_and_keeps_verified_copy(tmp_path):
    installation = uuid4()
    path = tmp_path / 'state.sqlite3'
    with State(path, installation) as state:
        state.register(str(uuid4()))
        identity = dict(state.identity())
    # Represent the previous released schema and an already acknowledged cursor.
    previous = str(uuid4())
    with sqlite3.connect(path) as db:
        db.execute('UPDATE agent_state SET schema_version=1, last_receipt_id=?', (previous,))
        db.execute('DROP TABLE IF EXISTS local_reconciliation')
    with State(path, installation) as state:
        assert state.identity()['schema_version'] == 2
        assert state.identity()['computer_id'] == identity['computer_id']
        assert state.identity()['last_receipt_id'] == previous
        state.reconcile_cursor(None, 'Operator verified idle journal')
        assert state.identity()['last_receipt_id'] is None
        history = state.db.execute('SELECT old_receipt_id, new_receipt_id, reason FROM local_reconciliation').fetchone()
        assert tuple(history) == (previous, None, 'Operator verified idle journal')
    copies = list(tmp_path.glob('state.sqlite3.before-v1-*'))
    assert copies and all(copy.stat().st_mode & 0o777 == 0o600 for copy in copies)
    with sqlite3.connect(copies[0]) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('SELECT schema_version, last_receipt_id FROM agent_state').fetchone() == (1, previous)


def test_receipt_cursor_cannot_change_with_open_attempt(tmp_path):
    with State(tmp_path / 'state.sqlite3', uuid4()) as state:
        attempt = str(uuid4())
        state.accept_assignment({'attempt_id': attempt, 'job_id': str(uuid4()), 'prepared_manifest_id': str(uuid4()),
                                 'manifest_digest': '0' * 64}, tmp_path / attempt)
        with pytest.raises(ValueError):
            state.reconcile_cursor(None, 'test')
        assert state.active()['attempt_id'] == attempt


@pytest.mark.parametrize('changed', ['authorization_id', 'boot_id', 'unit_name'])
def test_recovery_holds_attempt_when_marker_identity_differs(tmp_path, monkeypatch, changed):
    import json
    from orca_agent import protocol
    from orca_agent.transfers import InventoryError

    root = tmp_path / 'work'
    metadata = root / 'metadata'
    metadata.mkdir(parents=True)
    with State(tmp_path / 'state.sqlite3', uuid4()) as state:
        attempt = str(uuid4())
        state.accept_assignment({'attempt_id': attempt, 'job_id': str(uuid4()), 'prepared_manifest_id': str(uuid4()),
                                 'manifest_digest': '0' * 64}, root)
        authorization = str(uuid4())
        state.set_once(attempt, 'authorization_id', authorization)
        state.set_fields(attempt, state='launch_intent', unit_name=protocol.unit_name(attempt), boot_id='boot-one')
        marker = {'attempt_id': attempt, 'authorization_id': authorization, 'boot_id': 'boot-one',
                  'unit_name': protocol.unit_name(attempt), 'started_at': protocol.now()}
        marker[changed] = 'wrong'
        (metadata / 'started.json').write_text(json.dumps(marker))
        monkeypatch.setattr(protocol, 'unit_active', lambda _: False)
        with pytest.raises(InventoryError):
            protocol.supervise(state, None, state.active())
        assert state.active()['state'] == 'launch_intent'
        assert state.pending_events(attempt) == []


def test_upload_reconnect_replays_only_remaining_bytes(tmp_path):
    import httpx
    from hashlib import sha256
    from orca_agent.transfers import upload
    import orca_agent.transfers as transfers

    path = tmp_path / 'result'
    path.write_bytes(b'abcdefgh')
    received = bytearray()
    cursors = []
    original_chunk = transfers.CHUNK_BYTES
    transfers.CHUNK_BYTES = 4
    try:
        def server(request):
            offset = int(request.headers['Upload-Offset'])
            assert sha256(request.content).hexdigest() == request.headers['X-Chunk-SHA256']
            assert offset == len(received)
            received.extend(request.content)
            if offset == 0:
                # Server committed the first chunk but the response was lost.
                raise httpx.ReadError('lost response', request=request)
            return httpx.Response(200, json={'committed_offset': len(received)})
        with httpx.Client(base_url='https://test', transport=httpx.MockTransport(server)) as client:
            with pytest.raises(httpx.ReadError):
                upload(client, path, '/transfer', 0, 8, cursors.append)
            upload(client, path, '/transfer', len(received), 8, cursors.append)
        assert bytes(received) == path.read_bytes()
        assert cursors == [0, 4, 8]
    finally:
        transfers.CHUNK_BYTES = original_chunk
