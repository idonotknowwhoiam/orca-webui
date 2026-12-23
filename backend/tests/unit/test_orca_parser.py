import json
from pathlib import Path

import pytest

from orca_server.monitoring.parser import OrcaParser

ROOT = Path(__file__).resolve().parents[3] / 'tests/fixtures/orca'
EXPECTED = json.loads((ROOT / 'expected.json').read_text())


@pytest.mark.parametrize('fixture,expected', EXPECTED.items())
def test_parser_numeric_anchors(fixture, expected):
    parser = OrcaParser()
    samples = [sample for line in (ROOT / fixture).read_text().splitlines() for sample in parser.feed(line)]
    for kind, value in expected.items():
        assert any(sample.kind == kind and sample.value == pytest.approx(value) for sample in samples), (kind, samples)
    if fixture == 'freq/imaginary.out':
        assert len([sample for sample in samples if sample.kind == 'frequency']) == 3
    if fixture.startswith('scan/'):
        assert parser.total_points == parser.completed_points == 2


def test_unknown_version_produces_no_specialized_data():
    parser = OrcaParser()
    for line in (ROOT / 'unsupported.out').read_text().splitlines():
        assert parser.feed(line) == []
    assert parser.total_points is None
