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


def test_orca_611_neb_ts_reads_the_hei_and_climbing_image_tables():
    parser = OrcaParser()
    log = [
        'Program Version 6.1.1  -  RELEASE   -',
        'Optim.  Iteration  HEI  E(HEI)-E(0)  max(|Fp|)   RMS(Fp)    dS',
        'Switch-on CI threshold               0.020000',
        '   LBFGS     7      4    0.076408    0.018624   0.005127  4.3652',
        'Optim.  Iteration  CI   E(CI)-E(0)   max(|Fp|)   RMS(Fp)    dS     max(|FCI|)   RMS(FCI)',
        'Convergence thresholds               0.020000   0.010000            0.002000    0.001000',
        '   LBFGS     8      4    0.076485    0.021246   0.004967  4.3690    0.068677    0.020785',
        '   LBFGS    27      4    0.086682    0.003533   0.000758  5.0429    0.000819    0.000310',
        '***        THE NEB OPTIMIZATION HAS CONVERGED     ***',
        'PATH SUMMARY',
        '  1     0.734    -224.80140      5.52       0.00147   0.00033',
        'TS OPTIMIZATION',
        'GEOMETRY OPTIMIZATION CYCLE 1',
        'FINAL SINGLE POINT ENERGY      -224.723524073320',
    ]
    samples = [sample for line in log for sample in parser.feed(line)]
    assert [(sample.iteration, sample.value, sample.unit) for sample in samples if sample.kind == 'neb_barrier'] == [
        (7, 0.076408, 'Eh'), (8, 0.076485, 'Eh'), (27, 0.086682, 'Eh'),
    ]
    assert [(sample.iteration, sample.value) for sample in samples if sample.kind == 'neb_force'] == [
        (7, 0.018624), (8, 0.021246), (27, 0.003533),
    ]
    assert [(sample.iteration, sample.value) for sample in samples if sample.kind == 'neb_rms_force'] == [
        (7, 0.005127), (8, 0.004967), (27, 0.000758),
    ]
    assert all(sample.stage == 'neb' for sample in samples if sample.kind.startswith('neb_'))
    assert any(sample.kind == 'opt_energy' and sample.stage == 'ts' for sample in samples)


def test_orca_611_irc_reads_energy_by_direction_from_the_iteration_tables():
    parser = OrcaParser()
    log = [
        'Program Version 6.1.1  -  RELEASE   -',
        'Use the Hessian from the TS optimization if available',
        '*                          FORWARD IRC                           *',
        'Iteration    E(Eh)     dE(kcal/mol)  max(|G|)   RMS(G)',
        'Convergence thresholds              0.002000  0.000500',
        '    0      -224.725479    -1.226808  0.030715   0.010873',
        '   32      -224.809663   -54.052842  0.001224   0.000473',
        '***                    THE IRC HAS CONVERGED                     ***',
        '*                         BACKWARD IRC                           *',
        'Iteration    E(Eh)     dE(kcal/mol)  max(|G|)   RMS(G)',
        'Convergence thresholds              0.002000  0.000500',
        '    0      -224.725481    -1.228063  0.030712   0.010872',
        '***                    THE IRC HAS CONVERGED                     ***',
        '    9      -224.700000   -40.000000  0.000000   0.000000',
    ]
    samples = [sample for line in log for sample in parser.feed(line)]
    assert [(sample.stage, sample.iteration, sample.value, sample.unit) for sample in samples] == [
        ('irc:forward', 0, -224.725479, 'Eh'),
        ('irc:forward', 32, -224.809663, 'Eh'),
        ('irc:backward', 0, -224.725481, 'Eh'),
    ]
    assert parser.stage == 'irc:backward'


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
