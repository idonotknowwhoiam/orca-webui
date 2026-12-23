"""Validation of declared input-file references in supported ORCA keywords."""

import re

from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.files.manifests import entries
from orca_server.files.paths import PathError, resolve_reference
from orca_server.files.storage import Storage
from orca_server.models.jobs import Job
from orca_server.jobs.dependencies import dependencies, validate_targets

REFERENCE_PATTERNS = (
    re.compile(r'^\s*\*\s*xyzfile\s+[+-]?\d+\s+\d+\s+("[^"]+"|\S+)', re.I),
    re.compile(r'\b(?:%moinp|inhessname|hessfile|neb_end_xyzfile|neb_ts_xyzfile)\s+("[^"]+"|\S+)', re.I),
)


def validate_input(db: Session, storage: Storage, job: Job) -> None:
    available = {entry.relative_path: blob for entry, blob in entries(db, job.draft_manifest_id)}
    validate_targets(db, job)
    declared_paths = set(available) | {item.canonical_target_path for item in dependencies(db, job.id)}
    main = job.main_input_path
    if main is None or not main.lower().endswith(".inp") or main not in available:
        raise ApiError(422, "main_input_required", "Select a saved .inp file")
    blob = available[main]
    if blob.size_bytes > 4 * 1024 * 1024:
        raise ApiError(422, "input_too_large", "Main input exceeds the validation limit")
    try:
        content = storage.blob_path(blob.id).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise ApiError(422, "invalid_input", "Main input is not readable UTF-8 text") from None
    if not content.strip():
        raise ApiError(422, "empty_input", "Main input is empty")
    for line in content.splitlines():
        code = line.split("#", 1)[0]
        for pattern in REFERENCE_PATTERNS:
            for match in pattern.finditer(code):
                reference = match.group(1).strip('"')
                try:
                    path = resolve_reference(main, reference)
                except PathError:
                    raise ApiError(422, "unsafe_input_reference", "Input reference escapes the working tree", {"reference": reference}) from None
                if path not in declared_paths:
                    raise ApiError(422, "missing_input_reference", "Referenced input file is missing", {"reference": reference})
