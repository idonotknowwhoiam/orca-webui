from base64 import b64encode
from pathlib import PurePosixPath
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.api.input import storage
from orca_server.auth.dependencies import browser_user
from orca_server.db import utcnow
from orca_server.files.logs import get_log, log_object_id
from orca_server.files.manifests import entries, entry_info
from orca_server.jobs.attempts import get_attempt, summary
from orca_server.jobs.drafts import get_job
from orca_server.models.attempts import Attempt
from orca_server.models.identity import User
from orca_server.models.jobs import ManifestEntry, Job
from orca_server.models.monitoring import MetricSample, ResultCheck
from orca_server.models.storage import FileBlob
from orca_server.monitoring.ingest import parse_progress
from orca_server.monitoring.checks import classify_input

router = APIRouter(tags=["attempts"])


def elapsed(attempt: Attempt):
    return (max(0, ((attempt.process_finished_at or utcnow()) - attempt.started_at).total_seconds())
            if attempt.started_at else None)


def checks(db, attempt_id):
    return [{"key": check.check_key, "required": check.required, "status": check.status,
             "evidence": check.evidence, "checked_at": check.checked_at}
            for check in db.scalars(select(ResultCheck).where(ResultCheck.attempt_id == attempt_id).order_by(ResultCheck.check_key))]


def current_checks(db, attempt: Attempt, files):
    result = checks(db, attempt.id)
    if result:
        return result
    job = db.get(Job, attempt.job_id)
    entry = db.scalar(select(ManifestEntry).where(ManifestEntry.manifest_id == attempt.prepared_manifest_id,
                                                  ManifestEntry.relative_path == job.main_input_path))
    required = {"technical", "error_markers"}
    if entry is not None:
        try:
            text = files.blob_path(entry.blob_id).read_text(encoding="utf-8")
            required.update(classify_input(text))
        except (OSError, UnicodeError):
            required.add("applicability")
    return [{"key": key, "required": True, "status": "not_run", "evidence": {"message": "Awaiting complete result inventory and log"},
             "checked_at": None} for key in sorted(required)]


def final_metrics(db, attempt: Attempt):
    if attempt.finalized_at is None:
        return []
    rows = db.scalars(select(MetricSample).where(MetricSample.attempt_id == attempt.id,
                      MetricSample.kind.in_(["final_energy", "neb_barrier", "scan_completed", "opt_rms_gradient", "opt_max_gradient"]))
                      .distinct(MetricSample.kind).order_by(MetricSample.kind, MetricSample.id.desc()))
    return [{"kind": row.kind, "value": row.value, "unit": row.unit, "stage": row.stage} for row in rows]


def scoped_entry(db, attempt: Attempt, entry_id: UUID):
    entry = db.get(ManifestEntry, entry_id)
    if entry is None or entry.manifest_id not in {attempt.prepared_manifest_id, attempt.result_manifest_id}:
        raise ApiError(404, "entry_not_found", "File does not belong to this attempt")
    return entry, db.get(FileBlob, entry.blob_id)


@router.get("/jobs/{job_id}/attempts")
def list_attempts(job_id: UUID, request: Request, cursor: int | None = Query(None, ge=0),
                  limit: int = Query(50, ge=1, le=200), _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        get_job(db, job_id)
        query = select(Attempt).where(Attempt.job_id == job_id).order_by(Attempt.number).limit(limit + 1)
        if cursor:
            query = query.where(Attempt.number > cursor)
        rows = db.scalars(query).all()
        return {"items": [summary(row) for row in rows[:limit]], "next_cursor": rows[limit - 1].number if len(rows) > limit else None}


@router.get("/attempts/{attempt_id}")
def detail(attempt_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        attempt = get_attempt(db, attempt_id)
        return {**summary(attempt), "checks": current_checks(db, attempt, storage(request)),
                "provenance": [entry_info(entry, blob) for entry, blob in entries(db, attempt.prepared_manifest_id) if entry.source_job_uuid],
                "elapsed_seconds": elapsed(attempt), "last_update": attempt.process_finished_at or attempt.started_at or attempt.reserved_at,
                "final_metrics": final_metrics(db, attempt)}


@router.get("/attempts/{attempt_id}/files")
def files(attempt_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        attempt = get_attempt(db, attempt_id)
        prepared = [entry_info(entry, blob) for entry, blob in entries(db, attempt.prepared_manifest_id)]
        result = [entry_info(entry, blob) for entry, blob in entries(db, attempt.result_manifest_id)]
        return {"prepared_input_entries": prepared, "result_entries": result,
                "executed_input_entry": next((item for item in result if item["kind"] == "executed_input"), None)}


@router.get("/attempts/{attempt_id}/files/{entry_id}")
def download(attempt_id: UUID, entry_id: UUID, request: Request, _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        attempt = get_attempt(db, attempt_id)
        entry, blob = scoped_entry(db, attempt, entry_id)
        return FileResponse(storage(request).blob_path(blob.id), media_type="application/octet-stream",
                            filename=PurePosixPath(entry.relative_path).name, headers={"X-File-SHA256": blob.sha256})


def read_prefix(path, offset: int, count: int):
    if count == 0:
        return b""
    try:
        with path.open("rb") as stream:
            stream.seek(offset)
            data = stream.read(count)
        if len(data) != count:
            raise OSError
        return data
    except OSError:
        raise ApiError(503, "storage_unavailable", "Committed file bytes unavailable") from None


@router.get("/attempts/{attempt_id}/files/{entry_id}/text")
def text_file(attempt_id: UUID, entry_id: UUID, request: Request, offset: int = Query(0, ge=0),
              limit_bytes: int = Query(65536, ge=1, le=1024*1024), _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        attempt = get_attempt(db, attempt_id)
        _, blob = scoped_entry(db, attempt, entry_id)
        data = read_prefix(storage(request).blob_path(blob.id), offset, min(limit_bytes, max(0, blob.size_bytes - offset)))
        next_offset = min(blob.size_bytes, offset + len(data))
        return {"text": data.decode("utf-8", errors="replace"), "next_offset": next_offset, "eof": next_offset == blob.size_bytes, "encoding": "utf-8"}


@router.get("/attempts/{attempt_id}/logs/{channel}")
def log_page(attempt_id: UUID, channel: str, request: Request, offset: int = Query(0, ge=0),
             limit_bytes: int = Query(65536, ge=1, le=1024*1024), _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        get_attempt(db, attempt_id)
        log = get_log(db, attempt_id, channel, lock=True)
        files = storage(request)
        blob_id = log_object_id(attempt_id, channel)
        blob_path = files.blob_path(blob_id)
        path = blob_path if blob_path.exists() else files.part_path(blob_id)
        offset = min(offset, log.committed_offset)
        data = read_prefix(path, offset, min(limit_bytes, log.committed_offset - offset))
        return {"data_base64": b64encode(data).decode("ascii"), "next_offset": offset + len(data),
                "committed_offset": log.committed_offset, "final": log.final_blob_id is not None}


@router.get("/attempts/{attempt_id}/progress")
def progress(attempt_id: UUID, request: Request, after_cursor: int = Query(0, ge=0),
             limit: int = Query(200, ge=1, le=1000), _user: User = Depends(browser_user)):
    with request.app.state.sessions.begin() as db:
        attempt = get_attempt(db, attempt_id)
        log = get_log(db, attempt.id, "stdout", lock=True)
        files = storage(request)
        path = files.blob_path(log_object_id(attempt.id, "stdout"))
        if not path.exists():
            path = files.part_path(log_object_id(attempt.id, "stdout"))
        parser = parse_progress(db, log, path)
        db.flush()
        rows = db.scalars(select(MetricSample).where(MetricSample.attempt_id == attempt.id, MetricSample.id > after_cursor)
                          .order_by(MetricSample.id).limit(limit)).all()
        latest = db.scalar(select(MetricSample).where(MetricSample.attempt_id == attempt.id).order_by(MetricSample.id.desc()).limit(1))
        return {"samples": [{"cursor": row.id, **{field: getattr(row, field) for field in (
            "kind", "stage", "iteration", "point", "value", "unit", "observed_at",
        )}} for row in rows], "next_cursor": rows[-1].id if rows else after_cursor,
            "current_stage": parser.stage if parser.stage != 'unknown' else (latest.stage if latest else None),
            "iteration": parser.iteration or (latest.iteration if latest else None),
            "completed_points": parser.completed_points if parser.total_points or parser.completed_points else None,
            "total_points": parser.total_points,
            "elapsed_seconds": elapsed(attempt), "checks": current_checks(db, attempt, storage(request)),
            "last_update": log.updated_at, "final": attempt.finalized_at is not None}
