"""Reservation and reconnect handling under the scheduler transaction lock."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.db import queue_lock, utcnow
from orca_server.files.manifests import clone_input
from orca_server.jobs.drafts import touch_job
from orca_server.models.attempts import Attempt, AttemptReceipt
from orca_server.models.identity import Computer
from orca_server.models.jobs import Job, Manifest
from orca_server.models.storage import LogStream


def reservation(db: Session, computer_id: UUID):
    return db.scalar(select(Attempt).where(Attempt.computer_id == computer_id, Attempt.finalized_at.is_(None)))


def assignment(db: Session, attempt: Attempt) -> dict:
    job = db.get(Job, attempt.job_id)
    manifest = db.get(Manifest, attempt.prepared_manifest_id)
    return {
        "attempt_id": attempt.id, "job_id": job.id, "attempt_number": attempt.number,
        "computer_id": attempt.computer_id, "prepared_manifest_id": manifest.id,
        "manifest_digest": manifest.digest, "main_input_path": job.main_input_path,
        "reserved_at": attempt.reserved_at, "state": attempt.state,
    }


def stop_info(attempt: Attempt) -> dict | None:
    if attempt.stop_command_id is None:
        return None
    return {"command_id": attempt.stop_command_id, "attempt_id": attempt.id, "requested_at": attempt.stop_requested_at}


def reserve(db: Session, computer: Computer) -> Attempt | None:
    if not computer.active or computer.queue_paused or computer.reconciliation_required:
        return None
    from orca_server.jobs.dependencies import readiness, refresh_waiting
    from orca_server.jobs.queue import renumber, waiting_jobs

    waiting = waiting_jobs(db, computer.id)
    refresh_waiting(db, waiting)
    job = next((item for item in waiting if item.state == "queued"), None)
    if job is None:
        return None
    if job.prepared_manifest_id is None:
        _, _, aliases = readiness(db, job)
        prepared = clone_input(db, job.frozen_manifest_id, job.id, "prepared", job.main_input_path, aliases)
        job.prepared_manifest_id = prepared.id
    number = db.scalar(select(func.coalesce(func.max(Attempt.number), 0)).where(Attempt.job_id == job.id)) + 1
    attempt = Attempt(job_id=job.id, number=number, computer_id=computer.id,
                      installation_id=computer.installation_id, prepared_manifest_id=job.prepared_manifest_id, state="reserved")
    db.add(attempt)
    db.flush()
    for channel in ("stdout", "stderr"):
        db.add(LogStream(attempt_id=attempt.id, channel=channel))
    job.latest_attempt_id = attempt.id
    job.state = "preparing"
    job.queue_position = None
    touch_job(job)
    db.flush()
    renumber(waiting_jobs(db, computer.id))
    computer.queue_revision += 1
    return attempt


def reconcile_problem(computer: Computer, reason: str) -> ApiError:
    if not computer.reconciliation_required or computer.reconciliation_reason != reason:
        computer.queue_revision += 1
    computer.reconciliation_required = True
    computer.reconciliation_reason = reason
    return ApiError(409, "reconciliation_required", "Computer state requires operator reconciliation", {"reason": reason})


def poll(db: Session, computer_id: UUID, data, heartbeat: int):
    from orca_server.jobs.finalize import receipt_info

    queue_lock(db)
    computer = db.get(Computer, computer_id, with_for_update=True)
    if computer is None or not computer.active:
        raise ApiError(401, "agent_authentication_required", "Computer disabled")
    if computer.installation_id != data.installation_id:
        return None, reconcile_problem(computer, "installation_mismatch")
    computer.last_seen_at = utcnow()
    for name in ("orca_version", "configured_cores", "configured_memory_mib", "cpu_pct", "ram_used_bytes",
                 "ram_total_bytes", "disk_free_bytes", "disk_total_bytes", "observed_at"):
        setattr(computer, name, getattr(data, name))
    if data.health_code is not None or computer.health_message in {"local_io_error", "server_exchange_deferred", "attempt_processing_deferred"}:
        computer.health_message = data.health_code
    result = {
        "computer_id": computer.id, "server_time": utcnow(), "poll_after_ms": heartbeat * 1000,
        "assignment": None, "stop": None, "receipt": None,
        "message": computer.reconciliation_reason if computer.reconciliation_required else None,
    }
    if data.last_receipt_id:
        receipt = db.get(AttemptReceipt, data.last_receipt_id, with_for_update=True)
        if receipt is None or receipt.computer_id != computer.id or receipt.installation_id != data.installation_id:
            return None, reconcile_problem(computer, "unknown_receipt")
        if receipt.acknowledged_at is None:
            receipt.acknowledged_at = utcnow()
        if db.get(Job, receipt.job_uuid) is None:
            from orca_server.jobs.history import compact_receipt
            compact_receipt(receipt)
    active = reservation(db, computer.id)
    if data.local_attempt_id:
        local = db.get(Attempt, data.local_attempt_id)
        if local is not None and local.computer_id == computer.id and local.installation_id == data.installation_id and local.finalized_at is None:
            result.update(assignment=assignment(db, local), stop=stop_info(local))
            return result, None
        receipt = db.scalar(select(AttemptReceipt).where(AttemptReceipt.attempt_uuid == data.local_attempt_id))
        if receipt is not None and receipt.computer_id == computer.id and receipt.installation_id == data.installation_id and receipt.file_descriptors is not None:
            result["receipt"] = receipt_info(receipt)
            return result, None
        return None, reconcile_problem(computer, "unknown_local_attempt")
    if active:
        if active.state != "reserved":
            return None, reconcile_problem(computer, "local_attempt_missing")
        result.update(assignment=assignment(db, active), stop=stop_info(active))
    elif data.ready_for_assignment and not computer.reconciliation_required:
        active = reserve(db, computer)
        if active is not None:
            result["assignment"] = assignment(db, active)
    return result, None
