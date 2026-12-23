from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.files.manifests import clone_input
from orca_server.files.storage import Storage
from orca_server.jobs.audit import audit
from orca_server.jobs.drafts import pending_transfers, require_draft, touch_job, validate_computer
from orca_server.jobs.input_validation import validate_input
from orca_server.models.identity import User
from orca_server.models.jobs import Job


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
    touch_job(job)
    audit(db, actor.id, "job", job.id, "submit", computer_id=str(computer_id))
