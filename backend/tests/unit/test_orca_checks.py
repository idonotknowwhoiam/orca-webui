from pathlib import Path
from types import SimpleNamespace

import pytest

from orca_server.monitoring.checks import result_checks

ROOT = Path(__file__).resolve().parents[3] / 'tests/fixtures/orca'


@pytest.mark.parametrize('fixture,command,expected', [
    ('neb/neb_ts_converged.out', '! NEB-TS B3LYP def2-SVP', True),
    ('neb/neb_ts_unconverged.out', '! NEB-TS B3LYP def2-SVP', False),
    ('freq/imaginary.out', '! FREQ B3LYP def2-SVP', True),
    ('irc/complete.out', '! IRC B3LYP def2-SVP', True),
    ('irc/error.out', '! IRC B3LYP def2-SVP', False),
])
def test_specialized_checks(fixture, command, expected, tmp_path):
    stderr = tmp_path / 'stderr'
    stderr.touch()
    attempt = SimpleNamespace(termination_reason='exited', exit_code=0, orca_version='6.1.0')
    technical, checks = result_checks(attempt, ROOT / fixture, stderr, command)
    assert technical == 'succeeded'
    assert all(check['status'] == 'pass' for check in checks if check['required']) == expected
    if 'FREQ' in command:
        assert any(check['key'] == 'frequency' and not check['required'] for check in checks)
