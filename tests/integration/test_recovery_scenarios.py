import os
import ssl
import subprocess
from uuid import uuid4

import httpx
import pytest

from test_systemd_stop import submit, wait_for


def systemctl(container, *args):
    subprocess.run(['docker', 'exec', container, 'systemctl', *args], check=True, capture_output=True)


@pytest.mark.skipif(os.environ.get('ORCA_TEST_RECOVERY') != '1', reason='Requires two disposable systemd agent containers')
def test_agent_disconnect_external_interruption_and_retry():
    origin = os.environ['ORCA_TEST_ORIGIN']
    containers = os.environ['ORCA_TEST_SYSTEMD_CONTAINERS'].split()
    assert len(containers) == 2
    with httpx.Client(base_url=origin + '/api/v1', verify=ssl.create_default_context(cafile=os.environ['ORCA_TEST_CA_FILE']),
                      headers={'Origin': origin}, timeout=15, trust_env=False) as client:
        login = client.post('/session', json={'username': 'researcher-one', 'password': 'alice-password'})
        login.raise_for_status()
        client.headers['X-CSRF-Token'] = login.json()['csrf_token']
        nodes = client.get('/computers').json()
        assert len(nodes) == 2 and all(n['online'] for n in nodes)
        project = client.post('/projects', json={'name': f'Recovery {uuid4()}'})
        project.raise_for_status()
        first = submit(client, project.json()['id'], nodes[0]['id'], 60)
        second = submit(client, project.json()['id'], nodes[1]['id'], 60)
        running = wait_for(client, first, lambda job: job['state'] == 'running')
        other = wait_for(client, second, lambda job: job['state'] == 'running')
        attempt = running['latest_attempt_id']
        systemctl(containers[0], 'stop', 'orca-agent.service')
        try:
            systemctl(containers[0], 'is-active', f'orca-attempt@{attempt}.service')
            persisted = client.get(first).json()
            assert persisted['state'] == 'running' and persisted['latest_attempt_id'] == attempt
            # External unit interruption (no user stop request) while transport is down.
            systemctl(containers[0], 'stop', f'orca-attempt@{attempt}.service')
        finally:
            systemctl(containers[0], 'start', 'orca-agent.service')
        interrupted = wait_for(client, first, lambda job: job['state'] == 'interrupted')
        assert interrupted['latest_attempt_id'] == attempt
        retry = client.post(first + '/retry', json={'revision': interrupted['revision']})
        retry.raise_for_status()
        assert retry.json()['prepared_manifest_id'] == interrupted['prepared_manifest_id']
        renewed = wait_for(client, first, lambda job: job['state'] == 'running')
        assert renewed['latest_attempt_id'] != attempt and len(renewed['attempts']) == 2
        assert renewed['prepared_manifest_id'] == interrupted['prepared_manifest_id']
        current_other = client.get(second).json()
        assert current_other['latest_attempt_id'] == other['latest_attempt_id']
        # Explicitly stop the remaining synthetic jobs and wait for durable receipts.
        for path, job in [(first, renewed), (second, current_other)]:
            if job['state'] == 'running':
                client.post(path + '/cancel', json={'revision': job['revision']}).raise_for_status()
                wait_for(client, path, lambda j: j['state'] == 'cancelled')
