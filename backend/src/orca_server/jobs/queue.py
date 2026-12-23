from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.files.manifests import clone_input
from orca_server.files.storage import Storage
from orca_server.jobs.audit import audit
from orca_server.jobs.drafts import job_info, pending_transfers, require_draft, touch_job, validate_computer
from orca_server.jobs.input_validation import validate_input
from orca_server.models.identity import Computer, User
from orca_server.models.jobs import Job, WAITING_STATES


def enqueue(db: Session, job: Job, computer_id: UUID) -> None:
    computer = validate_computer(db, computer_id)
    position = db.scalar(select(func.coalesce(func.max(Job.queue_position), 0)).where(Job.computer_id == computer_id))
    job.queue_position = position + 1
    job.computer_id = computer.id
    job.state = "queued"
    computer.queue_revision += 1


def submit(db: Session, storage: Storage, job: Job, actor: User, revision: int, computer_id: UUID) -> None:
    require_draft(job, revision)
    if pending_transfers(db, job.id):
        raise ApiError(409, "pending_transfers", "Complete or abandon pending transfers before submit", {"revision": job.revision})
    validate_computer(db, computer_id)
    validate_input(db, storage, job)
    frozen = clone_input(db, job.draft_manifest_id, job.id, "frozen", job.main_input_path)
    job.frozen_manifest_id = frozen.id
    enqueue(db, job, computer_id)
    from orca_server.jobs.dependencies import readiness
    job.state = readiness(db, job)[0]
    touch_job(job)
    audit(db, actor.id, "job", job.id, "submit", computer_id=str(computer_id))


def get_computer(db: Session, computer_id: UUID) -> Computer:
    computer = db.get(Computer, computer_id)
    if computer is None:
        raise ApiError(404, "computer_not_found", "Computer not found")
    return computer


def waiting_jobs(db: Session, computer_id: UUID) -> list[Job]:
    return list(db.scalars(select(Job).where(Job.computer_id == computer_id, Job.state.in_(WAITING_STATES))
                           .order_by(Job.queue_position)))


def queue_info(db: Session, computer: Computer) -> dict:
    from orca_server.jobs.attempts import summary
    from orca_server.jobs.dispatch import reservation

    active = reservation(db, computer.id)
    return {"computer_id": computer.id, "queue_revision": computer.queue_revision, "paused": computer.queue_paused,
            "active_attempt": summary(active) if active else None,
            "waiting": [job_info(db, job) for job in waiting_jobs(db, computer.id)]}


def check_queue_revision(computer: Computer, revision: int) -> None:
    if computer.queue_revision != revision:
        raise ApiError(409, "queue_conflict", "Queue revision changed", {
            "computer_id": str(computer.id), "queue_revision": computer.queue_revision,
        })


def check_job_revision(job: Job, revision: int) -> None:
    if job.revision != revision:
        raise ApiError(409, "job_conflict", "Job revision changed", {"revision": job.revision, "state": job.state})


def renumber(jobs: list[Job]) -> None:
    for position, job in enumerate(jobs, 1):
        if job.queue_position != position:
            job.queue_position = position
            touch_job(job)


def reorder(db: Session, computer: Computer, actor: User, revision: int, job_ids: list[UUID]) -> None:
    check_queue_revision(computer, revision)
    indexed = {job.id: job for job in waiting_jobs(db, computer.id)}
    if len(job_ids) != len(indexed) or set(job_ids) != set(indexed):
        raise ApiError(409, "queue_membership_changed", "Order must contain every waiting job exactly once", {
            "queue_revision": computer.queue_revision, "job_ids": [str(job_id) for job_id in indexed],
        })
    if list(indexed) != job_ids:
        renumber([indexed[job_id] for job_id in job_ids])
        computer.queue_revision += 1
        audit(db, actor.id, "computer", computer.id, "reorder", job_ids=[str(job_id) for job_id in job_ids])


def pause(db: Session, computer: Computer, actor: User, revision: int, paused: bool) -> None:
    check_queue_revision(computer, revision)
    if computer.queue_paused != paused:
        computer.queue_paused = paused
        computer.queue_revision += 1
        audit(db, actor.id, "computer", computer.id, "pause" if paused else "resume")


def move(db: Session, job: Job, actor: User, data) -> dict:
    check_job_revision(job, data.revision)
    if job.state not in WAITING_STATES:
        raise ApiError(409, "invalid_job_state", "Only waiting jobs can be moved", {"state": job.state, "revision": job.revision})
    source = get_computer(db, job.computer_id)
    target = validate_computer(db, data.computer_id)
    check_queue_revision(source, data.from_queue_revision)
    check_queue_revision(target, data.to_queue_revision)
    if source.id == target.id:
        raise ApiError(422, "same_computer", "Use queue order to move within a computer")
    remaining = [item for item in waiting_jobs(db, source.id) if item.id != job.id]
    destination = waiting_jobs(db, target.id)
    position = data.position if data.position is not None else len(destination) + 1
    if not 1 <= position <= len(destination) + 1:
        raise ApiError(409, "invalid_position", "Destination queue position is no longer valid", {"queue_revision": target.queue_revision})
    job.computer_id = target.id
    job.queue_position = position
    touch_job(job)
    destination.insert(position - 1, job)
    renumber(remaining)
    renumber(destination)
    source.queue_revision += 1
    target.queue_revision += 1
    audit(db, actor.id, "job", job.id, "move", from_computer=str(source.id), to_computer=str(target.id), position=position)
    db.flush()
    return {"job": job_info(db, job), "from_queue": queue_info(db, source), "to_queue": queue_info(db, target)}


def cancel(db: Session, job: Job, actor: User, revision: int) -> None:
    from orca_server.jobs.attempts import request_stop
    from orca_server.models.attempts import Attempt

    if job.state == "cancelled":
        return
    if job.state in WAITING_STATES:
        check_job_revision(job, revision)
        computer = get_computer(db, job.computer_id)
        job.state = "cancelled"
        job.queue_position = None
        touch_job(job)
        db.flush()
        renumber(waiting_jobs(db, computer.id))
        computer.queue_revision += 1
        audit(db, actor.id, "job", job.id, "cancel")
        from orca_server.jobs.dependencies import refresh_dependents
        refresh_dependents(db, job.id)
        return
    attempt = db.get(Attempt, job.latest_attempt_id) if job.latest_attempt_id else None
    if attempt is not None and attempt.stop_command_id is not None and attempt.finalized_at is None:
        return
    check_job_revision(job, revision)
    if attempt is None or attempt.state not in ("reserved", "preparing", "launch_authorized", "running"):
        raise ApiError(409, "invalid_job_state", "Job cannot be cancelled in its current state", {"state": job.state, "revision": job.revision})
    request_stop(db, job, attempt, actor)


def retry(db: Session, job: Job, actor: User, revision: int) -> None:
    check_job_revision(job, revision)
    if job.state != "interrupted" or job.archived_at is not None or job.prepared_manifest_id is None:
        raise ApiError(409, "invalid_job_state", "Only an unarchived interrupted job can be retried", {
            "state": job.state, "revision": job.revision,
        })
    enqueue(db, job, job.computer_id)
    touch_job(job)
    audit(db, actor.id, "job", job.id, "retry", previous_attempt_id=str(job.latest_attempt_id))
    from orca_server.jobs.dependencies import refresh_dependents
    refresh_dependents(db, job.id)
