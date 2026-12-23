from uuid import uuid4

from orca_server.main import create_app
from test_draft_contract import authenticated
from test_queue_contract import queued


def test_dashboard_archive_filter_and_shared_history(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as alice, api_client(app) as bob:
        headers = authenticated(alice)
        login = bob.post('/api/v1/session', headers={'Origin': 'https://orca.test'}, json={'username': 'bob', 'password': 'bob-password'})
        login.raise_for_status()
        bob_headers = {'Origin': 'https://orca.test', 'X-CSRF-Token': login.json()['csrf_token']}
        node = alice.get('/api/v1/computers').json()[0]
        one = queued(alice, headers, node['id'])
        two = queued(alice, headers, node['id'])
        cancelled = alice.post(f"/api/v1/jobs/{one['id']}/cancel", headers=headers, json={'revision': one['revision']}).json()
        dashboard = bob.get('/api/v1/dashboard')
        assert dashboard.status_code == 200
        assert dashboard.json()['counts'] == {'waiting': 1, 'blocked': 0, 'completed': 1}
        assert len(dashboard.json()['computers']) == 2
        base = f"/api/v1/jobs/{one['id']}"
        archived = bob.post(base + '/archive', headers=bob_headers, json={'revision': cancelled['revision'], 'archived': True})
        assert archived.status_code == 200 and archived.json()['archived_at']
        assert one['id'] not in {job['id'] for job in alice.get('/api/v1/jobs').json()['items']}
        assert alice.get('/api/v1/jobs?view=archived').json()['items'][0]['id'] == one['id']
        assert alice.get('/api/v1/jobs?view=queue').json()['items'][0]['id'] == two['id']
        restored = bob.post(base + '/archive', headers=bob_headers, json={'revision': archived.json()['revision'], 'archived': False})
        assert restored.status_code == 200 and restored.json()['archived_at'] is None
        assert bob.get('/api/v1/jobs?search=Single&limit=1').json()['next_cursor']
        first = bob.get('/api/v1/jobs?limit=1').json()
        assert bob.get('/api/v1/jobs?limit=1&cursor=' + first['next_cursor']).json()['items'][0]['id'] != first['items'][0]['id']
        assert alice.request('DELETE', base, headers=headers, json={'revision': restored.json()['revision'], 'confirm': False}).status_code == 422
        assert alice.request('DELETE', base, headers=headers, json={'revision': restored.json()['revision'], 'confirm': True}).status_code == 204
        assert alice.get(base).status_code == 404
