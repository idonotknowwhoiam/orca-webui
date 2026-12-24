import os
from contextlib import contextmanager
from pathlib import Path
import ssl
import subprocess
from uuid import uuid4

import httpx
import pytest

from test_systemd_stop import submit

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / 'deploy/backup/backup.sh'
RESTORE = ROOT / 'deploy/backup/restore.sh'


def command(path, *args, env=None, check=True):
    return subprocess.run([str(path), *args], cwd=ROOT, env=env, check=check, capture_output=True, text=True)


@contextmanager
def browser(origin, ca):
    client = httpx.Client(base_url=origin + '/api/v1', verify=ssl.create_default_context(cafile=ca),
                          headers={'Origin': origin}, trust_env=False)
    response = client.post('/session', json={'username': 'researcher-one', 'password': 'alice-password'})
    response.raise_for_status()
    client.headers['X-CSRF-Token'] = response.json()['csrf_token']
    try:
        yield client
    finally:
        client.close()


def test_missing_and_overdue_backup_status(tmp_path):
    env = {**os.environ, 'ORCA_BACKUP_DIR': str(tmp_path)}
    assert command(BACKUP, '--status', env=env, check=False).returncode != 0
    snapshot = tmp_path / 'snapshot-1-1'
    snapshot.mkdir()
    (snapshot / 'snapshot_at').write_text('1\n')
    (tmp_path / 'last-verified').write_text(snapshot.name + '\n')
    (tmp_path / 'status').write_text('result=success\n')
    result = command(BACKUP, '--status', env=env, check=False)
    assert result.returncode != 0 and 'age_seconds=' in result.stdout


@pytest.mark.skipif(os.environ.get('ORCA_TEST_BACKUP_RESTORE') != '1', reason='Requires disposable Compose source and new restore project')
def test_compose_backup_failure_and_isolated_restore():
    origin = os.environ['ORCA_TEST_BACKUP_ORIGIN']
    target = os.environ['ORCA_TEST_RESTORE_ORIGIN']
    ca = os.environ['ORCA_TEST_BACKUP_CA']
    backup_dir = Path(os.environ['ORCA_BACKUP_DIR'])
    with browser(origin, ca) as client:
        computer = client.get('/computers').json()[0]['id']
        project = client.post('/projects', json={'name': f'Backup {uuid4()}'})
        project.raise_for_status()
        path = submit(client, project.json()['id'], computer, 0)
        before = client.get(path).json()
        entry = client.get(path + '/input').json()['uploaded_entries'][0]
        before_bytes = client.get(path + '/input/files/' + entry['id']).content
    result = command(BACKUP)
    assert 'Verified backup:' in result.stdout
    snapshot_id = (backup_dir / 'last-verified').read_text().strip()
    snapshot = backup_dir / snapshot_id
    assert command(BACKUP, '--status').returncode == 0
    failure = command(BACKUP, env={**os.environ, 'ORCA_CONFIG': '/nonexistent/orca-test-config.toml'}, check=False)
    assert failure.returncode != 0
    assert (backup_dir / 'last-verified').read_text().strip() == snapshot_id
    assert command(BACKUP, '--status', check=False).returncode != 0
    with browser(origin, ca) as client:
        assert client.get(path).json() == before
    target_config = Path(os.environ['ORCA_TEST_RESTORE_CONFIG'])
    target_config.write_text((snapshot / 'config.toml').read_text().replace(origin, target))
    target_config.chmod(0o600)
    command(RESTORE, str(snapshot))
    with browser(target, ca) as client:
        assert client.get(path).json() == before
        assert client.get(path + '/input/files/' + entry['id']).content == before_bytes
    assert command(RESTORE, str(snapshot), check=False).returncode != 0


@pytest.mark.skipif(os.environ.get('ORCA_TEST_BACKUP_TIMER') != '1', reason='Requires dedicated Linux Docker host with installed test backup timer')
def test_scheduled_backup_uses_same_verified_snapshot():
    """The test host has its timer configured with a short calendar interval and isolated volumes."""
    import time
    backup_dir = Path(os.environ['ORCA_BACKUP_DIR'])
    previous = (backup_dir / 'last-verified').read_text() if (backup_dir / 'last-verified').exists() else None
    subprocess.run(['systemctl', 'start', 'orca-webui-backup.timer'], check=True)
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            result = command(BACKUP, '--status', check=False)
            marker = backup_dir / 'last-verified'
            if result.returncode == 0 and marker.exists() and marker.read_text() != previous:
                # Read microseconds from D-Bus instead of systemctl's formatted duration.
                trigger = subprocess.run([
                    'busctl', 'get-property', 'org.freedesktop.systemd1',
                    '/org/freedesktop/systemd1/unit/orca_2dwebui_2dbackup_2etimer',
                    'org.freedesktop.systemd1.Timer', 'LastTriggerUSecMonotonic',
                ], check=True, capture_output=True, text=True)
                value_type, microseconds = trigger.stdout.split()
                assert value_type == 't' and int(microseconds) > 0
                return
            time.sleep(2)
        pytest.fail('Scheduled backup did not create a new verified snapshot')
    finally:
        subprocess.run(['systemctl', 'stop', 'orca-webui-backup.timer'], check=True)
