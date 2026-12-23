from datetime import datetime, timezone
from uuid import uuid4

from orca_server.main import create_app
from test_draft_contract import authenticated, chunk
from test_queue_contract import queued


def test_progress_replays_partial_line_and_stage_context_on_restart(migrated, api_client):
    app = create_app(migrated)
    node = None
    auth = None
    attempt = None
    prefix = b'Program Version 6.1.0\nNEB ITERATIONS\n ITERATION 1\n MAX FORCE 0.0'
    suffix = b'80000\n BARRIER 0.020000 Eh\n ITERATION 2\n MAX FORCE 0.001000\n'
    with api_client(app) as client:
        headers = authenticated(client)
        node = client.get('/api/v1/computers').json()[0]
        queued(client, headers, node['id'])
        installation = str(uuid4())
        auth = {'Authorization': 'Bearer token-one', 'X-Agent-Installation': installation}
        poll = client.post('/api/v1/agent/poll', headers=auth, json={'installation_id': installation, 'agent_version': '0.1.0',
            'configured_cores': 1, 'configured_memory_mib': 512, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'boot_id': str(uuid4()), 'ready_for_assignment': True})
        poll.raise_for_status()
        attempt = poll.json()['assignment']['attempt_id']
        log_url = f'/api/v1/agent/attempts/{attempt}/logs/stdout'
        chunk(client, auth, log_url, prefix, 0).raise_for_status()
        progress = client.get(f'/api/v1/attempts/{attempt}/progress').json()
        assert progress['samples'] == []
        assert progress['current_stage'] == 'neb' and progress['iteration'] == 1
        assert progress['total_points'] is None
    from orca_server.monitoring.ingest import _contexts
    _contexts.clear()
    with api_client(create_app(migrated)) as client:
        authenticated(client)
        chunk(client, auth, log_url, suffix, len(prefix)).raise_for_status()
        response = client.get(f'/api/v1/attempts/{attempt}/progress?limit=1')
        response.raise_for_status()
        page = response.json()
        assert [(sample['kind'], sample['value']) for sample in page['samples']] == [('neb_force', 0.08)]
        next_page = client.get(f"/api/v1/attempts/{attempt}/progress?after_cursor={page['next_cursor']}").json()
        assert [(sample['kind'], sample['value']) for sample in next_page['samples']] == [('neb_barrier', 0.02), ('neb_force', 0.001)]
        assert next_page['iteration'] == 2
        assert client.get(f"/api/v1/attempts/{attempt}/progress?after_cursor={next_page['next_cursor']}").json()['samples'] == []
        logs = client.get(f'/api/v1/attempts/{attempt}/logs/stdout?offset=3&limit_bytes=5').json()
        import base64
        assert base64.b64decode(logs['data_base64']) == (prefix+suffix)[3:8]
        assert logs['next_offset'] == 8
