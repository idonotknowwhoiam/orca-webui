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


def test_large_progress_ingest_flushes_in_bounded_batches(tmp_path):
    from uuid import uuid4
    from orca_server.models.storage import LogStream
    from orca_server.monitoring.ingest import parse_progress

    class Collector:
        def __init__(self):
            self.pending = 0
            self.count = 0
            self.max_pending = 0

        def add(self, sample):
            self.pending += 1
            self.count += 1
            self.max_pending = max(self.max_pending, self.pending)

        def flush(self):
            self.pending = 0

    path = tmp_path / 'stdout'
    content = b'Program Version 6.1.0\nSCF ITERATIONS\n' + b' 1 -10.000000 -0.001000\n' * 4000
    path.write_bytes(content)
    stream = LogStream(attempt_id=uuid4(), channel='stdout', committed_offset=len(content), parser_offset=0)
    collector = Collector()
    parse_progress(collector, stream, path)
    assert collector.count == 8000 and collector.max_pending <= 502
    assert stream.parser_offset == len(content)
