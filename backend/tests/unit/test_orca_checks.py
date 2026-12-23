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


@pytest.mark.parametrize('fixture,command,expected', [
    ('opt/converged.out', '! Opt', True),
    ('opt/ts_converged.out', '! OptTS', True),
    ('opt/unconverged.out', '! Opt', False),
    ('neb/neb_converged.out', '! NEB', True),
    ('scan/relaxed_complete.out', '! Opt\n%geom Scan B 1 2 = 1, 2, 2 end\nend', True),
    ('scan/relaxed_partial.out', '! Opt\n%geom Scan B 1 2 = 1, 2, 2 end\nend', False),
    ('scan/relaxed_complete.out', '! Opt\n%geom Scan B 1 2 = 1, 2, 3 end\nend', False),
    ('unsupported.out', '! Opt', False),
    ('unsupported.out', '! MD', True),
    ('unsupported.out', '! Unidentified', False),
])
def test_applicability_and_complete_convergence(fixture, command, expected, tmp_path):
    stderr = tmp_path / 'stderr'
    stderr.touch()
    attempt = SimpleNamespace(termination_reason='exited', exit_code=0, orca_version='6.1.0')
    technical, checks = result_checks(attempt, ROOT / fixture, stderr, command)
    assert technical == 'succeeded'
    assert all(check['status'] == 'pass' for check in checks if check['required']) == expected
    if fixture == 'unsupported.out' and 'Opt' in command:
        assert next(check for check in checks if check['key'] == 'optimization')['status'] == 'not_run'
