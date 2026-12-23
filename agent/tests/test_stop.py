import json
from uuid import uuid4

import pytest

from orca_agent import protocol
from orca_agent.state import State


def attempt(state, root):
    attempt_id = str(uuid4())
    state.accept_assignment({'attempt_id': attempt_id, 'job_id': str(uuid4()),
                             'prepared_manifest_id': str(uuid4()), 'manifest_digest': '0' * 64}, root)
    state.set_fields(attempt_id, stop_command_id=str(uuid4()))
    return state.active()


@pytest.mark.parametrize('reason,expected', [('exited', 'exited'), ('external_interruption', 'user_stop')])
def test_stop_confirmation_and_natural_completion(tmp_path, monkeypatch, reason, expected):
    root = tmp_path / 'attempt'
    metadata = root / 'metadata'
    metadata.mkdir(parents=True)
    with State(tmp_path / 'state.sqlite3', uuid4()) as state:
        row = attempt(state, root)
        state.set_fields(row['attempt_id'], state='running', boot_id='test-boot', unit_name=protocol.unit_name(row['attempt_id']))
        row = state.active()
        monkeypatch.setattr(protocol, 'boot_id', lambda: 'test-boot')
        active = True
        calls = []

        def control(action, attempt_id):
            nonlocal active
            assert (action, attempt_id) == ('stop', row['attempt_id'])
            calls.append(action)
            active = False
            (metadata / 'stop-applied.json').write_text(json.dumps({
                'attempt_id': attempt_id, 'command_id': row['stop_command_id'], 'no_active_process': True,
            }))
            (metadata / 'terminal.json').write_text(json.dumps({**{field: row[field] for field in ('attempt_id', 'authorization_id', 'boot_id', 'unit_name')},
                                                                'reason': reason, 'exit_code': 0 if reason == 'exited' else None}))

        monkeypatch.setattr(protocol, 'unit_active', lambda _: active)
        monkeypatch.setattr(protocol, 'control', control)
        monkeypatch.setattr(protocol, 'flush_events', lambda *args: None)
        protocol.supervise(state, None, state.active())
        assert calls == ['stop']
        assert state.active()['state'] == 'uploading'
        assert state.latest_event(row['attempt_id'], {'stop_applied'})['payload']['no_active_process']
        assert state.latest_event(row['attempt_id'], {'terminal'})['payload']['reason'] == expected


def test_unapplied_stop_does_not_turn_external_interruption_into_cancellation(tmp_path):
    with State(tmp_path / 'state.sqlite3', uuid4()) as state:
        row = attempt(state, tmp_path / 'attempt')
        protocol.terminal(state, row, {'reason': 'external_interruption'})
        assert state.latest_event(row['attempt_id'], {'terminal'})['payload']['reason'] == 'external_interruption'
