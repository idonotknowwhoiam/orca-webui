from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from pydantic import SecretStr

from orca_server.auth.identity import sync_identities
from orca_server.config import token_hash
from orca_server.main import create_app
from orca_server.models.identity import Computer
from test_draft_contract import authenticated, begin, chunk, create_draft


def test_shared_computers_and_attempt_scope(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as alice, api_client(app) as bob:
        headers = authenticated(alice)
        login = bob.post('/api/v1/session', headers={'Origin': 'https://orca.test'},
                         json={'username': 'bob', 'password': 'bob-password'})
        assert login.status_code == 200
        job = create_draft(alice, headers)
        data = b'! SP\n* xyz 0 1\nH 0 0 0\n*\n'
        transfer = begin(alice, headers, job, 'main.inp', data)
        assert chunk(alice, headers, transfer, data, 0).status_code == 200
        completed = alice.post(transfer + '/complete', headers=headers, json={'revision': job['revision']}).json()
        nodes = alice.get('/api/v1/computers').json()
        assert nodes == bob.get('/api/v1/computers').json()
        first, second = nodes
        base = f"/api/v1/jobs/{job['id']}"
        patched = alice.patch(base + '/draft', headers=headers, json={
            'revision': completed['revision'], 'main_input_path': 'main.inp', 'computer_id': first['id'],
        }).json()
        assert alice.post(base + '/submit', headers=headers, json={
            'revision': patched['revision'], 'computer_id': first['id'],
        }).status_code == 200
        assert bob.get(base).json() == alice.get(base).json()
        assert bob.get('/api/v1/projects').json() == alice.get('/api/v1/projects').json()
        frozen_entry = bob.get(base + '/input').json()['uploaded_entries'][0]
        assert bob.get(base + '/input/files/' + frozen_entry['id']).content == data
        installation = str(uuid4())
        other = str(uuid4())
        payload = {'installation_id': installation, 'agent_version': '0.1.0', 'orca_version': '6.1.1',
                   'configured_cores': 3, 'configured_memory_mib': 4096, 'cpu_pct': 13.5,
                   'ram_used_bytes': 500, 'ram_total_bytes': 1000, 'disk_free_bytes': 3000,
                   'disk_total_bytes': 4000, 'observed_at': datetime.now(timezone.utc).isoformat(),
                   'boot_id': str(uuid4()), 'ready_for_assignment': True}
        one = {'Authorization': 'Bearer token-one', 'X-Agent-Installation': installation}
        two = {'Authorization': 'Bearer token-two', 'X-Agent-Installation': other}
        poll_url = '/api/v1/agent/poll'
        assert alice.post(poll_url, json=payload, headers={'Authorization': 'Bearer wrong'}).status_code == 401
        response = alice.post(poll_url, json=payload, headers=one)
        assert response.status_code == 200, response.text
        attempt = response.json()['assignment']['attempt_id']
        assert alice.post(poll_url, json={**payload, 'installation_id': other}, headers=two).status_code == 200
        assert alice.get(f'/api/v1/agent/attempts/{attempt}', headers=two).status_code == 403
        node_url = f"/api/v1/computers/{first['id']}"
        info = bob.get(node_url).json()
        assert info['active_job']['attempt_id'] == attempt
        assert info['online'] and info['cpu_pct'] == 13.5 and info['configured_cores'] == 3
        assert info['queue_link'] == f"/jobs/queue?computer={first['id']}"
        assert alice.post(poll_url, json={**payload, 'installation_id': str(uuid4())}, headers=one).status_code == 409
        with app.state.sessions.begin() as db:
            node = db.get(Computer, UUID(first['id']))
            assert str(node.installation_id) == installation
            node.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        info = bob.get(node_url).json()
        assert not info['online'] and info['reconciliation_required']
        assert info['active_job']['attempt_id'] == attempt
        assert bob.get(base).json()['state'] == 'preparing'
        assert bob.get(f"/api/v1/computers/{second['id']}").json()['online']
        assert alice.post(poll_url, json={**payload, 'cpu_pct': 101}, headers=one).status_code == 422
        # Token rotation and removal preserve the installation and active reservation.
        rotated = migrated.computers[0].model_copy(update={'token_hash': SecretStr(token_hash('new-token'))})
        with app.state.sessions.begin() as db:
            sync_identities(db, migrated.model_copy(update={'computers': (rotated,)}))
        assert alice.post(poll_url, json=payload, headers=one).status_code == 401
        assert alice.post(poll_url, json={**payload, 'installation_id': other}, headers=two).status_code == 401
        response = alice.post(poll_url, json={**payload, 'local_attempt_id': attempt}, headers={
            'Authorization': 'Bearer new-token', 'X-Agent-Installation': installation,
        })
        assert response.status_code == 200
        assert response.json()['assignment']['attempt_id'] == attempt
        assert not bob.get(f"/api/v1/computers/{second['id']}").json()['active']
