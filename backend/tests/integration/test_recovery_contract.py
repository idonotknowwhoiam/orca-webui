from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.files.manifests import canonical_digest, result_descriptor
from orca_server.main import create_app
from orca_server.models.identity import Computer
from orca_server.models.jobs import UserAction
from test_draft_contract import authenticated
from test_queue_contract import queued


def test_retry_retains_prepared_manifest_and_history(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as client:
        headers = authenticated(client)
        node = client.get('/api/v1/computers').json()[0]
        job = queued(client, headers, node['id'])
        install = str(uuid4())
        auth = {'Authorization': 'Bearer token-one', 'X-Agent-Installation': install}
        payload = {'installation_id': install, 'agent_version': '0.1.0', 'configured_cores': 1,
                   'configured_memory_mib': 1024, 'observed_at': datetime.now(timezone.utc).isoformat(),
                   'boot_id': str(uuid4()), 'ready_for_assignment': True}
        url = '/api/v1/agent/poll'
        assignment = client.post(url, headers=auth, json=payload).json()['assignment']
        attempt_id = UUID(assignment['attempt_id'])
        attempt_url = f"/api/v1/agent/attempts/{attempt_id}"
        def post(path, data):
            r = client.post(attempt_url + path, headers=auth, json=data)
            assert r.status_code in (200, 201), r.text
            return r.json()
        observed = datetime.now(timezone.utc).isoformat()
        post('/events', {'seq': 1, 'kind': 'terminal', 'observed_at': observed,
                         'payload': {'reason': 'external_interruption', 'no_active_process': True}})
        entries = [{'client_transfer_id': str(uuid4()), 'kind': kind, 'relative_path': kind + '.log',
                    'size_bytes': 0, 'sha256': sha256(b'').hexdigest()} for kind in ('stdout', 'stderr')]
        digest = canonical_digest(result_descriptor(entries, []))
        post('/events', {'seq': 2, 'kind': 'inventory_complete', 'observed_at': observed, 'payload': {'manifest_digest': digest}})
        manifest = post('/result-manifest', {'manifest_digest': digest, 'entries': entries, 'diagnostics': []})
        for entry in entries:
            post('/logs/' + entry['kind'] + '/seal', {'size_bytes': 0, 'sha256': entry['sha256']})
        final = {'manifest_id': manifest['manifest_id'], 'manifest_digest': digest, 'terminal_event_seq': 1}
        receipt = post('/finalize', final)
        assert receipt['outcome'] == 'interrupted'
        assert post('/finalize', final) == receipt
        assert client.post(url, headers=auth, json={**payload, 'ready_for_assignment': False, 'last_receipt_id': receipt['receipt_id']}).status_code == 200
        base = f"/api/v1/jobs/{job['id']}"
        current = client.get(base).json()
        result = client.post(base + '/retry', headers=headers, json={'revision': current['revision']})
        assert result.status_code == 200, result.text
        assert result.json()['prepared_manifest_id'] == assignment['prepared_manifest_id']
        assert len(result.json()['attempts']) == 1
        assert client.post(base + '/retry', headers=headers, json={'revision': current['revision']}).status_code == 409
        renewed = client.post(url, headers=auth, json=payload).json()['assignment']
        assert renewed['attempt_id'] != str(attempt_id) and renewed['attempt_number'] == 2
        assert renewed['prepared_manifest_id'] == assignment['prepared_manifest_id']
        assert client.get(base).json()['attempts'][0]['state'] == 'interrupted'


def test_unknown_receipt_hold_and_operator_rebind(migrated, api_client):
    from orca_server.admin import apply_reconciliation, inspect_computer

    app = create_app(migrated)
    with api_client(app) as client:
        headers = authenticated(client)
        computer_id = UUID(client.get('/api/v1/computers').json()[0]['id'])
        installation = uuid4()
        body = {'installation_id': str(installation), 'agent_version': '0.1.0', 'configured_cores': 1,
                'configured_memory_mib': 1024, 'observed_at': datetime.now(timezone.utc).isoformat(),
                'boot_id': str(uuid4()), 'ready_for_assignment': True, 'last_receipt_id': str(uuid4())}
        auth = {'Authorization': 'Bearer token-one'}
        assert client.post('/api/v1/agent/poll', json=body, headers=auth).status_code == 409
        queued(client, headers, str(computer_id))
        with app.state.sessions.begin() as db:
            snapshot = inspect_computer(db, computer_id)
            assert snapshot['reconciliation_required'] and snapshot['reason'] == 'unknown_receipt'
        assert client.post('/api/v1/agent/poll', json={**body, 'last_receipt_id': None}, headers=auth).json()['assignment'] is None
        new_installation = uuid4()
        evidence = {'installation_id': str(new_installation), 'active_attempt_id': None,
                    'active_unit': False, 'old_installation_inactive': True, 'protected_copy_verified': True}
        with pytest.raises(ApiError), app.state.sessions.begin() as db:
            apply_reconciliation(db, computer_id, 'alice', 'rebind-idle', installation, None,
                                 snapshot['queue_revision'] - 1, new_installation, evidence, 'Stale')
        with app.state.sessions.begin() as db:
            apply_reconciliation(db, computer_id, 'alice', 'rebind-idle', installation, None,
                                 snapshot['queue_revision'], new_installation, evidence, 'Restored idle node')
        result = client.post('/api/v1/agent/poll', json={**body, 'installation_id': str(new_installation), 'last_receipt_id': None}, headers=auth)
        assert result.status_code == 200 and result.json()['assignment']
        with app.state.sessions.begin() as db:
            assert db.get(Computer, computer_id).installation_id == new_installation
            assert db.scalar(select(UserAction).where(UserAction.action == 'reconcile')) is not None


def test_reservation_and_reconciliation_survive_app_restart(migrated, api_client):
    from orca_server.admin import apply_reconciliation, inspect_computer

    installation = uuid4()
    auth = {'Authorization': 'Bearer token-one'}
    body = {'installation_id': str(installation), 'agent_version': '0.1.0', 'configured_cores': 1,
            'configured_memory_mib': 1024, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'boot_id': str(uuid4()), 'ready_for_assignment': True}
    app = create_app(migrated)
    with api_client(app) as client:
        headers = authenticated(client)
        node = UUID(client.get('/api/v1/computers').json()[0]['id'])
        job = queued(client, headers, str(node))
        assignment = client.post('/api/v1/agent/poll', headers=auth, json=body).json()['assignment']
        attempt = UUID(assignment['attempt_id'])
        client.post(f'/api/v1/agent/attempts/{attempt}/accept', headers={**auth, 'X-Agent-Installation': str(installation)},
                    json={'manifest_id': assignment['prepared_manifest_id'], 'digest': assignment['manifest_digest']}).raise_for_status()
        assert client.post('/api/v1/agent/poll', headers=auth, json=body).status_code == 409
    restarted = create_app(migrated)
    with api_client(restarted) as client:
        authenticated(client)
        snapshot = client.get(f'/api/v1/computers/{node}').json()
        assert snapshot['reconciliation_required'] and snapshot['active_job']['attempt_id'] == str(attempt)
        evidence = {'installation_id': str(installation), 'active_attempt_id': str(attempt), 'authorization_id': None,
                    'active_unit': False, 'journal_verified': True, 'protected_copy_verified': True, 'old_installation_inactive': True}
        with pytest.raises(ApiError), restarted.state.sessions.begin() as db:
            apply_reconciliation(db, node, 'alice', 'rebind-idle', installation, attempt, snapshot['queue_revision'],
                                 installation, evidence, 'Unsafe rebind')
        with restarted.state.sessions.begin() as db:
            apply_reconciliation(db, node, 'alice', 'resume-known', installation, attempt, snapshot['queue_revision'],
                                 installation, evidence, 'Verified original journal')
        recovered = client.post('/api/v1/agent/poll', headers=auth, json={**body, 'local_attempt_id': str(attempt), 'ready_for_assignment': False})
        assert recovered.status_code == 200
        assert recovered.json()['assignment']['attempt_id'] == str(attempt)
        assert client.get(f"/api/v1/jobs/{job['id']}").json()['latest_attempt_id'] == str(attempt)
