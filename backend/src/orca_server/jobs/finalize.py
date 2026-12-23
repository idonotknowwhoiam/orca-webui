"""Terminal inventory and receipt lifecycle."""

from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.auth.dependencies import require_computer_scope
from orca_server.db import utcnow
from orca_server.files.logs import log_object_id
from orca_server.files.manifests import canonical_digest, lock_blobs, result_descriptor
from orca_server.files.paths import PathError, validate_tree
from orca_server.files.storage import Storage
from orca_server.files.transfers import begin_transfer, complete_blob
from orca_server.jobs.drafts import checked_path, touch_job
from orca_server.models.attempts import Attempt, AttemptEvent, AttemptReceipt
from orca_server.models.identity import Computer
from orca_server.models.jobs import Job, Manifest, ManifestEntry
from orca_server.models.monitoring import ResultCheck
from orca_server.models.storage import FileBlob, FileTransfer, LogStream
from orca_server.monitoring.checks import result_checks


def latest_inventory(db: Session, attempt: Attempt, digest: str) -> None:
    latest = db.scalar(
        select(AttemptEvent).where(AttemptEvent.attempt_id == attempt.id, or_(
            AttemptEvent.kind == "inventory_complete",
            and_(AttemptEvent.kind == "agent_problem", AttemptEvent.payload["code"].astext == "inventory_incomplete"),
        )).order_by(AttemptEvent.seq.desc()).limit(1)
    )
    if latest is None or latest.kind != "inventory_complete" or latest.payload.get("manifest_digest") != digest:
        raise ApiError(409, "inventory_incomplete", "A complete current result inventory is required")


def inventory_info(db: Session, manifest: Manifest) -> dict:
    transfers = db.scalars(select(FileTransfer).where(
        FileTransfer.owner_kind == "attempt", FileTransfer.owner_uuid == manifest.attempt_id,
    )).all()
    by_client = {str(transfer.client_transfer_id): transfer for transfer in transfers}
    rows = []
    for entry in manifest.declared_entries:
        transfer = by_client.get(entry["client_transfer_id"])
        if transfer is None:
            log = db.get(LogStream, (manifest.attempt_id, entry["kind"]))
            rows.append({"client_transfer_id": entry["client_transfer_id"], "transfer_id": None,
                         "committed_offset": log.committed_offset, "state": "complete" if log.final_blob_id else "receiving"})
        else:
            rows.append({"client_transfer_id": transfer.client_transfer_id, "transfer_id": transfer.id,
                         "committed_offset": transfer.committed_offset, "state": transfer.state})
    return {"manifest_id": manifest.id, "digest": manifest.digest, "entries": manifest.declared_entries,
            "diagnostics": manifest.diagnostics, "transfers": rows}


def declare_inventory(db: Session, attempt: Attempt, digest: str, declared: list[dict], diagnostics: list[dict]):
    if attempt.state != "uploading" and attempt.finalized_at is None:
        raise ApiError(409, "invalid_attempt_state", "Result inventory requires terminal process state")
    latest_inventory(db, attempt, digest)
    document = result_descriptor(declared, diagnostics)
    if canonical_digest(document) != digest:
        raise ApiError(409, "manifest_digest_mismatch", "Result manifest digest differs")
    if len({item["client_transfer_id"] for item in declared}) != len(declared):
        raise ApiError(422, "duplicate_transfer_id", "Result transfer identities must be unique")
    for entry in declared:
        checked_path(entry["relative_path"])
    try:
        for kind in ("work_file", "executed_input", "stdout", "stderr"):
            validate_tree([item["relative_path"] for item in declared if item["kind"] == kind])
    except PathError as exc:
        raise ApiError(422, "invalid_inventory", str(exc)) from None
    for channel in ("stdout", "stderr"):
        if sum(entry["kind"] == channel for entry in declared) != 1:
            raise ApiError(422, "invalid_inventory", "Both independent log channels are required")
    executed = [entry for entry in declared if entry["kind"] == "executed_input"]
    if len(executed) > 1 or (attempt.authorization_id and (
        len(executed) != 1 or executed[0]["sha256"] != attempt.executed_input_sha256
        or executed[0]["relative_path"] != db.get(Job, attempt.job_id).main_input_path
    )):
        raise ApiError(409, "executed_input_mismatch", "Executed input differs from authorization")
    if attempt.result_manifest_id:
        manifest = db.get(Manifest, attempt.result_manifest_id)
        if manifest.digest != digest:
            raise ApiError(409, "manifest_conflict", "A different terminal manifest has already been accepted")
        return inventory_info(db, manifest), False
    manifest = Manifest(kind="result", job_id=attempt.job_id, attempt_id=attempt.id, digest=digest,
                        declared_entries=document["entries"], diagnostics=document["diagnostics"])
    db.add(manifest)
    db.flush()
    attempt.result_manifest_id = manifest.id
    for item in manifest.declared_entries:
        if item["kind"] in {"stdout", "stderr"}:
            continue
        begin_transfer(db, "attempt", attempt.id, UUID(item["client_transfer_id"]), item["relative_path"],
                       item["kind"], item["size_bytes"], item["sha256"])
    db.flush()
    return inventory_info(db, manifest), True


def publish_result_file(db: Session, storage: Storage, attempt: Attempt, transfer: FileTransfer) -> dict:
    if transfer.published_entry_uuid is not None:
        return {"file_entry_id": transfer.published_entry_uuid, "size_bytes": transfer.total_bytes,
                "sha256": transfer.sha256, "state": "complete"}
    if attempt.state != "uploading" or not attempt.result_manifest_id:
        raise ApiError(409, "invalid_attempt_state", "Attempt is not receiving result files")
    blob = complete_blob(db, storage, transfer)
    lock_blobs(db, [blob.id])
    entry = ManifestEntry(manifest_id=attempt.result_manifest_id, relative_path=transfer.relative_path,
                          file_kind=transfer.file_kind, blob_id=blob.id)
    db.add(entry)
    db.flush()
    transfer.published_entry_uuid = entry.id
    transfer.published_revision = 0
    return {"file_entry_id": entry.id, "size_bytes": blob.size_bytes, "sha256": blob.sha256, "state": "complete"}


def receipt_info(receipt: AttemptReceipt) -> dict:
    if receipt.file_descriptors is None:
        raise ApiError(410, "receipt_compacted", "Full receipt has been compacted", {
            "receipt_id": str(receipt.receipt_id), "attempt_id": str(receipt.attempt_uuid),
            "manifest_digest": receipt.manifest_digest, "receipt_digest": receipt.receipt_digest,
            "outcome": receipt.outcome, "acknowledged_at": receipt.acknowledged_at.isoformat(),
        })
    return {
        "receipt_id": str(receipt.receipt_id), "attempt_id": str(receipt.attempt_uuid),
        "manifest_id": str(receipt.manifest_id), "manifest_digest": receipt.manifest_digest,
        "outcome": receipt.outcome, "finalized_at": receipt.finalized_at.isoformat(),
        "receipt_digest": receipt.receipt_digest, "files": receipt.file_descriptors,
        "technical_status": receipt.technical_status, "checks": receipt.checks,
    }


def existing_receipt(db: Session, attempt_id: UUID, computer: Computer) -> AttemptReceipt | None:
    receipt = db.scalar(select(AttemptReceipt).where(AttemptReceipt.attempt_uuid == attempt_id))
    if receipt is not None:
        require_computer_scope(computer, receipt.computer_id)
        if receipt.installation_id != computer.installation_id:
            raise ApiError(403, "wrong_installation", "Receipt belongs to another installation")
    return receipt


def terminal_data(db: Session, attempt: Attempt, manifest_id: UUID, digest: str, terminal_seq: int):
    if attempt.state != "uploading" or attempt.result_manifest_id != manifest_id:
        raise ApiError(409, "invalid_attempt_state", "Attempt has no matching terminal manifest")
    manifest = db.get(Manifest, manifest_id)
    if manifest.digest != digest:
        raise ApiError(409, "manifest_conflict", "Terminal manifest digest differs")
    latest_inventory(db, attempt, digest)
    terminal = db.get(AttemptEvent, (attempt.id, terminal_seq))
    if terminal is None or terminal.kind != "terminal" or terminal.payload.get("no_active_process") is not True:
        raise ApiError(409, "terminal_proof_missing", "Terminal event is required")
    by_path = {}
    for entry, blob in db.execute(select(ManifestEntry, FileBlob).join(FileBlob, ManifestEntry.blob_id == FileBlob.id)
                                  .where(ManifestEntry.manifest_id == manifest.id)):
        by_path[entry.file_kind, entry.relative_path] = blob
    for item in manifest.declared_entries:
        key = (item["kind"], item["relative_path"])
        if item["kind"] in ("stdout", "stderr"):
            log = db.get(LogStream, (attempt.id, item["kind"]))
            blob = db.get(FileBlob, log.final_blob_id) if log.final_blob_id else None
        else:
            blob = by_path.get(key)
        if blob is None or (blob.size_bytes, blob.sha256, blob.state) != (item["size_bytes"], item["sha256"], "committed"):
            raise ApiError(409, "results_incomplete", "A declared result or sealed log is missing", {"relative_path": item["relative_path"]})
        by_path[key] = blob
    return manifest, by_path


def evaluate(db: Session, storage: Storage, attempt: Attempt, manifest_id: UUID, digest: str, terminal_seq: int):
    manifest, files = terminal_data(db, attempt, manifest_id, digest, terminal_seq)
    for blob in files.values():
        storage.verify(storage.blob_path(blob.id), blob.size_bytes, blob.sha256)
    job = db.get(Job, attempt.job_id)
    original = db.scalar(select(ManifestEntry).where(ManifestEntry.manifest_id == attempt.prepared_manifest_id,
                                                      ManifestEntry.relative_path == job.main_input_path))
    main = storage.blob_path(original.blob_id).read_text(encoding="utf-8")
    logs = {kind: storage.blob_path(blob.id) for (kind, _), blob in files.items() if kind in ("stdout", "stderr")}
    return result_checks(attempt, logs["stdout"], logs["stderr"], main)


def finalize(db: Session, attempt: Attempt, manifest_id: UUID, digest: str, terminal_seq: int,
             technical: str, checks: list[dict]) -> dict:
    manifest, files = terminal_data(db, attempt, manifest_id, digest, terminal_seq)
    lock_blobs(db, [blob.id for blob in files.values()])
    # Seal declared log entries in the result manifest only once every file is available.
    for (kind, path), blob in files.items():
        if kind in ("stdout", "stderr"):
            db.add(ManifestEntry(id=log_object_id(attempt.id, kind), manifest_id=manifest.id, relative_path=path, file_kind=kind, blob_id=blob.id))
    for check in checks:
        db.add(ResultCheck(attempt_id=attempt.id, check_key=check["key"], required=check["required"],
                           status=check["status"], evidence=check["evidence"], checked_at=utcnow()))
    if attempt.termination_reason == "external_interruption":
        outcome = "interrupted"
    elif attempt.termination_reason == "user_stop":
        outcome = "cancelled"
    else:
        outcome = "succeeded" if technical == "succeeded" and all(
            item["status"] == "pass" for item in checks if item["required"]
        ) and not manifest.diagnostics else "failed"
    timestamp = utcnow()
    manifest.sealed_at = timestamp
    receipt = AttemptReceipt(
        receipt_id=uuid4(), attempt_uuid=attempt.id, job_uuid=attempt.job_id,
        computer_id=attempt.computer_id, installation_id=attempt.installation_id,
        manifest_id=manifest.id, manifest_digest=digest, finalized_at=timestamp,
        outcome=outcome, technical_status=technical, checks=checks,
        file_descriptors=[{"kind": kind, "relative_path": path, "size_bytes": blob.size_bytes, "sha256": blob.sha256}
                          for (kind, path), blob in sorted(files.items())],
        receipt_digest="",
    )
    body = receipt_info(receipt)
    body.pop("receipt_digest")
    receipt.receipt_digest = canonical_digest(body)
    db.add(receipt)
    attempt.state = outcome
    attempt.finalized_at = timestamp
    attempt.technical_status = technical
    attempt.receipt_id = receipt.receipt_id
    attempt.receipt_digest = receipt.receipt_digest
    job = db.get(Job, attempt.job_id, with_for_update=True)
    job.state = outcome
    touch_job(job)
    db.get(Computer, attempt.computer_id).queue_revision += 1
    from orca_server.jobs.dependencies import refresh_dependents
    refresh_dependents(db, job.id)
    return receipt_info(receipt)
