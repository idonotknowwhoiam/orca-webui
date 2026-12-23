from dataclasses import replace
from uuid import uuid4

import pytest

from orca_agent.config import Config, load_config, save_config
from orca_agent.protocol import poll_payload, reload_config
from orca_agent.state import State


def test_config_and_poll_telemetry(tmp_path, test_executable, monkeypatch):
    config = Config('https://orca.test', 'private-token', test_executable, 1, 128, uuid4(), tmp_path)
    path = tmp_path / 'agent.toml'
    save_config(path, config)
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_config(path) == config
    assert config.token not in repr(config)
    monkeypatch.setattr('orca_agent.protocol.boot_id', lambda: str(uuid4()))
    with State(tmp_path / 'state.sqlite3', config.installation_id) as state:
        payload = poll_payload(config, state, '6.1.1', ready=False)
        assert payload['installation_id'] == str(config.installation_id)
        assert not payload['ready_for_assignment']
        assert payload['orca_version'] == '6.1.1'
        assert 0 <= payload['cpu_pct'] <= 100
        assert 0 <= payload['ram_used_bytes'] <= payload['ram_total_bytes']
        assert 0 <= payload['disk_free_bytes'] <= payload['disk_total_bytes']
        assert config.token not in repr(payload)
        changed = replace(config, memory_mib=256)
        save_config(path, changed)
        assert load_config(path).installation_id == config.installation_id
        assert poll_payload(changed, state, '6.1.1')['configured_memory_mib'] == 256
        assert poll_payload(changed, state, '6.1.1')['ready_for_assignment']

        save_config(path, replace(changed, installation_id=uuid4()))
        with pytest.raises(ValueError, match="identity or storage changed"):
            reload_config(path, config)
