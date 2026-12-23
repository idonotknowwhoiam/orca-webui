"""Logical file manifests and pinned references."""

from hashlib import sha256
import json
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.db import utcnow
from orca_server.files.paths import PathError, validate_tree
from orca_server.models.jobs import Manifest, ManifestEntry
from orca_server.models.storage import FileBlob


def canonical_digest(document: dict) -> str:
    return sha256(json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def lock_blobs(db: Session, ids) -> dict[UUID, FileBlob]:
    ids = set(ids)
    if not ids:
        return {}
    blobs = db.scalars(select(FileBlob).where(FileBlob.id.in_(ids)).order_by(FileBlob.id).with_for_update()).all()
    if len(blobs) != len(ids) or any(blob.state != "committed" for blob in blobs):
        raise ApiError(409, "blob_unavailable", "One or more file objects are unavailable")
    return {blob.id: blob for blob in blobs}


def entries(db: Session, manifest_id: UUID | None):
    return db.execute(
        select(ManifestEntry, FileBlob).join(FileBlob, ManifestEntry.blob_id == FileBlob.id)
        .where(ManifestEntry.manifest_id == manifest_id).order_by(ManifestEntry.relative_path, ManifestEntry.file_kind)
    ).all()


def entry_info(entry: ManifestEntry, blob: FileBlob) -> dict:
    info = {"id": entry.id, "relative_path": entry.relative_path, "kind": entry.file_kind,
            "size_bytes": blob.size_bytes, "sha256": blob.sha256}
    if entry.source_job_uuid is not None:
        info["provenance"] = {"source_job_uuid": entry.source_job_uuid, "source_attempt_uuid": entry.source_attempt_uuid,
                              "source_path": entry.source_path, "source_digest": entry.source_digest}
    return info


def input_descriptor(db: Session, manifest: Manifest, main_input_path: str) -> dict:
    return {
        "manifest_id": str(manifest.id),
        "main_input_path": main_input_path,
        "entries": [
            {"entry_id": str(entry.id), "relative_path": entry.relative_path, "size_bytes": blob.size_bytes, "sha256": blob.sha256}
            for entry, blob in entries(db, manifest.id)
        ],
    }


def result_descriptor(declared_entries: list[dict], diagnostics: list[dict]) -> dict:
    return {
        "entries": sorted(declared_entries, key=lambda item: (item["kind"], item["relative_path"])),
        "diagnostics": sorted(diagnostics, key=lambda item: (item["code"], item.get("relative_path", ""), item["message"])),
    }


def clone_input(db: Session, source_id: UUID, job_id: UUID, kind: str, main_input_path: str, aliases: list[dict] | None = None) -> Manifest:
    source = entries(db, source_id)
    aliases = aliases or []
    validate_tree([entry.relative_path for entry, _ in source] + [alias["relative_path"] for alias in aliases])
    lock_blobs(db, [blob.id for _, blob in source] + [alias["blob_id"] for alias in aliases])
    manifest = Manifest(id=uuid4(), kind=kind, job_id=job_id)
    db.add(manifest)
    db.flush()
    for entry, blob in source:
        db.add(ManifestEntry(
            manifest_id=manifest.id, relative_path=entry.relative_path, file_kind="input", blob_id=blob.id,
            source_job_uuid=entry.source_job_uuid, source_attempt_uuid=entry.source_attempt_uuid,
            source_path=entry.source_path, source_digest=entry.source_digest,
        ))
    for alias in aliases:
        db.add(ManifestEntry(manifest_id=manifest.id, file_kind="input", **alias))
    db.flush()
    manifest.digest = canonical_digest(input_descriptor(db, manifest, main_input_path))
    manifest.sealed_at = utcnow()
    return manifest


def publish_draft(db: Session, manifest_id: UUID, path: str, blob_id: UUID) -> ManifestEntry:
    manifest = db.get(Manifest, manifest_id)
    if manifest is None or manifest.kind != "draft" or manifest.sealed_at is not None:
        raise ApiError(409, "immutable_manifest", "Input manifest is frozen")
    existing = db.scalars(select(ManifestEntry).where(ManifestEntry.manifest_id == manifest_id)).all()
    previous = next((entry for entry in existing if entry.relative_path == path), None)
    try:
        validate_tree([entry.relative_path for entry in existing if entry != previous] + [path])
    except PathError as exc:
        raise ApiError(422, "path_conflict", str(exc)) from None
    lock_blobs(db, [blob_id] + ([previous.blob_id] if previous else []))
    if previous is not None:
        db.delete(previous)
        db.flush()
    entry = ManifestEntry(manifest_id=manifest_id, relative_path=path, file_kind="input", blob_id=blob_id)
    db.add(entry)
    db.flush()
    return entry


def remove_draft_entry(db: Session, manifest_id: UUID, entry_id: UUID) -> None:
    entry = db.get(ManifestEntry, entry_id)
    if entry is None or entry.manifest_id != manifest_id:
        raise ApiError(404, "entry_not_found", "File not found")
    lock_blobs(db, [entry.blob_id])
    db.delete(entry)
