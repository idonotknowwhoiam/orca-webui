from uuid import uuid4

from orca_server.models.storage import LogStream
from orca_server.monitoring.ingest import parse_progress, _contexts


class SampleCollector:
    def __init__(self):
        self.samples = []

    def add(self, sample):
        self.samples.append(sample)


def test_orca_61_scf_table_and_cursor_recovery(tmp_path):
    first = (
        "ORCA LEAN-SCF\n"
        "Iteration    Energy (Eh)   Delta-E    RMSDP     MaxDP\n"
        "    1     -1.1234567890     -1.23e-03  2.00e-04  1.00e-04\n"
    ).encode()
    rest = (
        "    2     -1.1245678901     -1.11e-03  1.00e-07  2.00e-07\n"
        "*** SCF CONVERGED AFTER 2 CYCLES ***\n"
        "MOLECULAR ORBITAL ENERGIES\n"
        "    0      2.0000     -0.1234\n"
        "FINAL SINGLE POINT ENERGY    -1.1245678901\n"
    ).encode()
    path = tmp_path / "stdout.log"
    path.write_bytes(first + rest)
    stream = LogStream(attempt_id=uuid4(), channel="stdout", committed_offset=len(first), parser_offset=0)
    db = SampleCollector()
    parse_progress(db, stream, path)
    assert [(sample.kind, sample.iteration) for sample in db.samples] == [
        ("scf_energy", 1), ("scf_delta_energy", 1), ("scf_rms_density", 1), ("scf_max_density", 1),
    ]
    assert stream.parser_offset == len(first)

    # A fresh parser must reconstruct the state from the durable prefix.
    _contexts.clear()
    stream.committed_offset = len(first + rest)
    db = SampleCollector()
    parse_progress(db, stream, path)
    assert [(sample.kind, sample.iteration, sample.value) for sample in db.samples] == [
        ("scf_energy", 2, -1.1245678901),
        ("scf_delta_energy", 2, -1.11e-3),
        ("scf_rms_density", 2, 1e-7),
        ("scf_max_density", 2, 2e-7),
        ("final_energy", None, -1.1245678901),
    ]
    assert stream.parser_offset == len(first + rest)
