"""Incremental parser for the synthetic and supported SCF/SP log patterns."""

import math
import re

from sqlalchemy.orm import Session

from orca_server.models.monitoring import MetricSample
from orca_server.models.storage import LogStream

SCF_ROW = re.compile(r"^\s*(\d+)\s+(-?\d+\.\d+(?:[Ee][+-]?\d+)?)\s+(-?\d+\.\d+(?:[Ee][+-]?\d+)?)")
SCF_HEADER = re.compile(r"^\s*iter(?:ation)?\s+Energy\s+\(Eh\)\s+Delta-E\b", re.I)
SCF_END = re.compile(r"\bSCF\s+(?:NOT\s+)?CONVERGED\b", re.I)
FINAL_ENERGY = re.compile(r"FINAL SINGLE POINT ENERGY\s+(-?\d+\.\d+(?:[Ee][+-]?\d+)?)")
MAX_LINE = 1024 * 1024


def parse_progress(db: Session, stream: LogStream, path) -> None:
    if stream.channel != "stdout" or not path.exists():
        return
    # Reconstruct context from the confirmed prefix, then publish only new rows.
    stage = "unknown"
    in_scf_table = False
    with path.open("rb") as file:
        while file.tell() < stream.committed_offset:
            offset = file.tell()
            remaining = stream.committed_offset - offset
            line = file.readline(min(remaining, MAX_LINE))
            if not line or (not line.endswith(b"\n") and stream.final_blob_id is None):
                break
            text = line.decode("utf-8", errors="replace")
            samples = []
            if "SCF ITERATIONS" in text or SCF_HEADER.match(text):
                stage = "scf"
                in_scf_table = True
            if SCF_END.search(text):
                in_scf_table = False
            if in_scf_table and (row := SCF_ROW.match(text)):
                iteration = int(row.group(1))
                samples = [("scf_energy", iteration, float(row.group(2))), ("scf_delta_energy", iteration, float(row.group(3)))]
            if energy := FINAL_ENERGY.search(text):
                samples.append(("final_energy", None, float(energy.group(1))))
            if offset >= stream.parser_offset:
                for ordinal, (kind, iteration, value) in enumerate(samples):
                    if math.isfinite(value):
                        db.add(MetricSample(attempt_id=stream.attempt_id, channel=stream.channel, source_offset=offset,
                                            sample_ordinal=ordinal, kind=kind, stage=stage,
                                            iteration=iteration, value=value, unit="Eh"))
                stream.parser_offset = file.tell()
