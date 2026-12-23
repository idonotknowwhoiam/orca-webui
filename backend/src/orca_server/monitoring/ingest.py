"""Transactionally extend metric samples from the recorded committed stdout prefix."""
from collections import OrderedDict
from copy import copy
from threading import Lock

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orca_server.models.attempts import Attempt
from orca_server.models.monitoring import MetricSample
from orca_server.models.storage import LogStream
from orca_server.monitoring.parser import MAX_LINE, OrcaParser


_contexts = OrderedDict()
_context_lock = Lock()
_MAX_CONTEXTS = 128


def parse_progress(db: Session, stream: LogStream, path) -> OrcaParser:
    key = (stream.attempt_id, str(path))
    with _context_lock:
        cached = _contexts.get(key)
        if cached is not None and cached[0] == stream.parser_offset:
            parser = copy(cached[1])
            start = cached[0]
        else:
            parser = OrcaParser()
            start = 0
    if stream.channel != 'stdout' or not path.exists():
        return parser
    # Replaying the committed prefix reconstructs stage context even after server restart.
    # Only lines beyond parser_offset publish samples, in the same transaction as the cursor.
    pending_samples = 0
    with path.open('rb') as file:
        file.seek(start)
        while file.tell() < stream.committed_offset:
            offset = file.tell()
            remaining = stream.committed_offset - offset
            line = file.readline(min(remaining, MAX_LINE))
            if not line:
                break
            oversized = len(line) == MAX_LINE and not line.endswith(b'\n')
            if oversized:
                while file.tell() < stream.committed_offset and not line.endswith(b'\n'):
                    line = file.readline(min(stream.committed_offset - file.tell(), MAX_LINE))
                    if not line:
                        break
            if not line.endswith(b'\n') and stream.final_blob_id is None:
                break
            samples = [] if oversized else parser.feed(line.decode('utf-8', errors='replace'))
            if offset >= stream.parser_offset:
                for ordinal, sample in enumerate(samples):
                    db.add(MetricSample(attempt_id=stream.attempt_id, channel=stream.channel, source_offset=offset,
                                        sample_ordinal=ordinal, kind=sample.kind, stage=sample.stage,
                                        iteration=sample.iteration, point=sample.point, value=sample.value, unit=sample.unit))
                    pending_samples += 1
                stream.parser_offset = file.tell()
                if pending_samples >= 500:
                    db.flush()
                    pending_samples = 0
    with _context_lock:
        _contexts[key] = (stream.parser_offset, copy(parser))
        _contexts.move_to_end(key)
        while len(_contexts) > _MAX_CONTEXTS:
            _contexts.popitem(last=False)
    return parser


def recover_progress(sessions, storage):
    from sqlalchemy import select
    from orca_server.files.logs import log_object_id

    with sessions.begin() as db:
        attempt_ids = list(db.scalars(select(LogStream.attempt_id).where(
            LogStream.channel == 'stdout', LogStream.parser_offset < LogStream.committed_offset)))
    for attempt_id in attempt_ids:
        with sessions.begin() as db:
            stream = db.get(LogStream, (attempt_id, 'stdout'), with_for_update=True)
            if stream is not None:
                object_id = log_object_id(attempt_id, 'stdout')
                path = storage.blob_path(object_id) if stream.final_blob_id or storage.blob_path(object_id).exists() else storage.part_path(object_id)
                parse_progress(db, stream, path)


def final_metrics(db, attempt: Attempt):
    if attempt.finalized_at is None:
        return []
    latest_ids = select(func.max(MetricSample.id)).where(MetricSample.attempt_id == attempt.id,
                      MetricSample.kind.in_(["final_energy", "neb_barrier", "scan_completed", "opt_rms_gradient", "opt_max_gradient"])).group_by(MetricSample.kind)
    rows = db.scalars(select(MetricSample).where(MetricSample.id.in_(latest_ids)).order_by(MetricSample.kind))
    return [{"kind": row.kind, "value": row.value, "unit": row.unit, "stage": row.stage} for row in rows]
