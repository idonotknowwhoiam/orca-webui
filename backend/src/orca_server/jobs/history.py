"""Terminal history operations under the same transaction lock as assignment."""
from sqlalchemy import select

from orca_server.api.errors import ApiError
from orca_server.db import utcnow
from orca_server.files.manifests import lock_blobs
from orca_server.jobs.audit import audit
from orca_server.jobs.dependencies import unfinished_dependents
from orca_server.jobs.drafts import touch_job
from orca_server.jobs.queue import check_job_revision
from orca_server.models.attempts import Attempt, AttemptReceipt
from orca_server.models.jobs import Job, Manifest, ManifestEntry, TERMINAL_STATES
from orca_server.models.storage import FileTransfer, LogStream


def require_terminal(job: Job, revision: int):
    check_job_revision(job, revision)
    if job.state not in TERMINAL_STATES:
        raise ApiError(409, 'invalid_job_state', 'Only terminal jobs can be archived or deleted', {'state': job.state, 'revision': job.revision})


def archive(db, job, actor, revision: int, archived: bool):
    require_terminal(job, revision)
    if (job.archived_at is not None) != archived:
        job.archived_at = utcnow() if archived else None
        touch_job(job)
        audit(db, actor.id, 'job', job.id, 'archive' if archived else 'unarchive')


def compact_receipt(receipt: AttemptReceipt) -> None:
    if receipt.acknowledged_at is not None:
        receipt.file_descriptors = None
        receipt.technical_status = None
        receipt.checks = None


def delete_job(db, job, actor, revision: int):
    require_terminal(job, revision)
    blocking = unfinished_dependents(db, job.id)
    if blocking:
        raise ApiError(409, 'dependent_jobs', 'Unfinished jobs depend on this calculation', {'blocking_job_ids': [str(job_id) for job_id in blocking]})
    attempt_ids = list(db.scalars(select(Attempt.id).where(Attempt.job_id == job.id)))
    manifests = select(Manifest.id).where(Manifest.job_id == job.id)
    blob_ids = set(db.scalars(select(ManifestEntry.blob_id).where(ManifestEntry.manifest_id.in_(manifests))))
    if attempt_ids:
        blob_ids.update(db.scalars(select(LogStream.final_blob_id).where(LogStream.attempt_id.in_(attempt_ids), LogStream.final_blob_id.is_not(None))))
    transfers = list(db.scalars(select(FileTransfer).where(
        ((FileTransfer.owner_kind == 'draft') & (FileTransfer.owner_uuid == job.id)) |
        ((FileTransfer.owner_kind == 'attempt') & FileTransfer.owner_uuid.in_(attempt_ids))
    ).with_for_update()))
    blob_ids.update(transfer.blob_id for transfer in transfers if transfer.blob_id is not None)
    lock_blobs(db, blob_ids)
    # Preserve staged records for restart-safe cleanup; no complete transfer can be published again for this job.
    for transfer in transfers:
        transfer.blob_id = None
        transfer.state = 'abandoned'
    receipts = list(db.scalars(select(AttemptReceipt).where(AttemptReceipt.job_uuid == job.id).with_for_update()))
    for receipt in receipts:
        compact_receipt(receipt)
    audit(db, actor.id, 'job', job.id, 'delete', title=job.title)
    db.delete(job)
    db.flush()
