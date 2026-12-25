"""Dependency graph and readiness. Mutations run under the scheduler lock."""
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from orca_server.api.errors import ApiError
from orca_server.files.manifests import entries
from orca_server.files.metadata import AttemptRecord, DependencyRecord, JobRecord, ResultFile
from orca_server.files.paths import PathError, canonical_path, input_path, resolve_reference, validate_tree
from orca_server.files.tree import TreeEntry, TreeIndex
from orca_server.jobs.audit import audit
from orca_server.models.attempts import Attempt, AttemptReceipt
from orca_server.models.identity import Computer, User
from orca_server.models.jobs import Dependency, Job, Manifest, ManifestEntry, TERMINAL_STATES, WAITING_STATES
from orca_server.models.storage import FileBlob


@dataclass(frozen=True)
class ResolvedDependency:
    declaration: DependencyRecord
    attempt: TreeEntry
    file: ResultFile


def resolve_tree_dependency(index: TreeIndex, dependency: DependencyRecord) -> ResolvedDependency:
    def problem(code: str, message: str):
        return ApiError(409, code, message, {
            "source_job_id": str(dependency.source_job_id), "source_path": dependency.source_path,
        })

    source = index.get(dependency.source_job_id)
    if source is None or not isinstance(source.record, JobRecord):
        raise problem("source_deleted", "The source calculation cannot be found")
    if dependency.result_id is None:
        if source.record.status != "succeeded":
            code = "source_pending" if source.record.status not in TERMINAL_STATES else f"source_{source.record.status}"
            raise problem(code, "The source calculation has no successful result")
        attempt = index.get(source.record.latest_attempt_id) if source.record.latest_attempt_id else None
    else:
        attempt = next((entry for entry in index.entries.values()
                        if isinstance(entry.record, AttemptRecord) and entry.record.job_id == source.id
                        and entry.record.result_manifest_id == dependency.result_id), None)
        if attempt:
            attempt = index.get(attempt.id)
    if (attempt is None or not isinstance(attempt.record, AttemptRecord) or attempt.record.job_id != source.id
        or attempt.record.state != "succeeded" or attempt.record.result_manifest_id is None or attempt.record.receipt is None):
        raise problem("source_receipt_missing", "The source calculation has no confirmed result")
    result = next((file for file in attempt.record.files
                   if file.relative_path == dependency.source_path and file.kind == "work_file"), None)
    if result is None:
        raise problem("source_file_missing", "The requested result is absent from the source inventory")
    return ResolvedDependency(dependency, attempt, result)


def tree_dependency_target(main_input: str, target: str) -> str:
    try:
        return input_path(resolve_reference(main_input, target))
    except PathError as exc:
        raise ApiError(422, "unsafe_path", str(exc), {"relative_path": target}) from exc


def dependencies(db: Session, job_id: UUID) -> list[Dependency]:
    return list(db.scalars(select(Dependency).where(Dependency.target_job_id == job_id).order_by(Dependency.canonical_target_path)))


def dependency_info(item: Dependency) -> dict:
    return {key: getattr(item, key) for key in ('id', 'source_job_id', 'source_job_uuid', 'source_job_label',
                                                'source_path', 'target_path', 'canonical_target_path')}


def validate_targets(db: Session, job: Job, items: list[Dependency] | None = None) -> None:
    items = dependencies(db, job.id) if items is None else items
    if not items:
        return
    if not job.main_input_path:
        raise ApiError(422, 'main_input_required', 'Select a main input before declaring dependencies')
    paths = [entry.relative_path for entry, _ in entries(db, job.draft_manifest_id)]
    try:
        resolved = []
        for item in items:
            canonical_path(item.source_path)
            resolved.append(resolve_reference(job.main_input_path, item.target_path))
        validate_tree(paths + resolved)
    except PathError as exc:
        raise ApiError(422, 'dependency_path_conflict', str(exc)) from None
    changed = [(item, path) for item, path in zip(items, resolved) if item.canonical_target_path != path]
    # Existing assignments can shift into another old target when the main input moves.
    for item, _ in changed:
        if item.id is not None:
            item.canonical_target_path = '/' + str(item.id)
    db.flush()
    for item, path in changed:
        item.canonical_target_path = path


def replace_dependencies(db: Session, job: Job, actor: User, revision: int, proposed) -> None:
    from orca_server.jobs.drafts import get_job, require_draft, touch_job

    require_draft(job, revision)
    items = []
    graph = defaultdict(list)
    for target, source in db.execute(select(Dependency.target_job_id, Dependency.source_job_id)
                                     .where(Dependency.target_job_id != job.id, Dependency.source_job_id.is_not(None))):
        graph[target].append(source)
    for item in proposed:
        source = get_job(db, item.source_job_id)
        items.append(Dependency(target_job_id=job.id, source_job_id=source.id, source_job_uuid=source.id,
                                source_job_label=source.title, source_path=item.source_path, target_path=item.target_path,
                                canonical_target_path=''))
        pending, visited = [source.id], set()
        while pending:
            node = pending.pop()
            if node == job.id:
                raise ApiError(422, 'dependency_cycle', 'Dependencies would create a cycle')
            if node not in visited:
                visited.add(node)
                pending.extend(graph[node])
    validate_targets(db, job, items)
    db.execute(delete(Dependency).where(Dependency.target_job_id == job.id))
    db.flush()
    db.add_all(items)
    touch_job(job)
    audit(db, actor.id, 'job', job.id, 'replace_dependencies', count=len(items))


def source_file(db: Session, item: Dependency):
    source = db.get(Job, item.source_job_id) if item.source_job_id else None
    if source is None:
        return 'source_deleted', None, None
    if source.state not in TERMINAL_STATES:
        return 'source_pending', None, None
    if source.state != 'succeeded':
        return 'source_' + source.state, None, None
    attempt = db.get(Attempt, source.latest_attempt_id) if source.latest_attempt_id else None
    if attempt is None or attempt.state != 'succeeded' or not attempt.receipt_id:
        return 'source_receipt_missing', None, None
    receipt = db.get(AttemptReceipt, attempt.receipt_id)
    manifest = db.get(Manifest, attempt.result_manifest_id) if attempt.result_manifest_id else None
    if not receipt or not manifest or not manifest.sealed_at or receipt.manifest_id != manifest.id:
        return 'source_receipt_missing', None, None
    entry = db.scalar(select(ManifestEntry).where(ManifestEntry.manifest_id == manifest.id,
                        ManifestEntry.file_kind == 'work_file', ManifestEntry.relative_path == item.source_path))
    blob = db.get(FileBlob, entry.blob_id) if entry else None
    if blob is None or blob.state != 'committed':
        return 'source_file_missing', None, None
    return None, attempt, blob


def readiness(db: Session, job: Job) -> tuple[str, dict | None, list[dict]]:
    if job.prepared_manifest_id:
        return 'queued', None, []
    waiting = None
    aliases = []
    for item in dependencies(db, job.id):
        reason, attempt, blob = source_file(db, item)
        if reason:
            messages = {
                'source_pending': 'Ожидание завершения исходного расчёта',
                'source_failed': 'Исходный расчёт завершился ошибкой',
                'source_interrupted': 'Исходный расчёт прерван',
                'source_cancelled': 'Исходный расчёт отменён',
                'source_deleted': 'Исходный расчёт удалён',
                'source_receipt_missing': 'Результаты исходного расчёта не подтверждены',
                'source_file_missing': 'Нужный выходной файл отсутствует',
            }
            detail = {'source_job_id': str(item.source_job_uuid), 'source_path': item.source_path,
                      'code': reason, 'message': f'{item.source_job_label}: {messages.get(reason, reason)} ({item.source_path})'}
            if reason != 'source_pending':
                return 'blocked', detail, []
            waiting = detail
        else:
            aliases.append({'relative_path': item.canonical_target_path, 'blob_id': blob.id,
                            'source_job_uuid': item.source_job_uuid, 'source_attempt_uuid': attempt.id,
                            'source_path': item.source_path, 'source_digest': blob.sha256})
    if waiting:
        return 'waiting_dependency', waiting, []
    return 'queued', None, aliases


def refresh_waiting(db: Session, jobs: list[Job]) -> None:
    from orca_server.jobs.drafts import touch_job

    for job in jobs:
        if job.state not in WAITING_STATES:
            continue
        state, _, _ = readiness(db, job)
        if job.state != state:
            job.state = state
            touch_job(job)
            db.get(Computer, job.computer_id).queue_revision += 1


def refresh_dependents(db: Session, source_id: UUID) -> None:
    db.flush()
    jobs = list(db.scalars(select(Job).join(Dependency, Dependency.target_job_id == Job.id)
                          .where(Dependency.source_job_id == source_id, Job.state.in_(WAITING_STATES)).distinct()))
    refresh_waiting(db, jobs)


def unfinished_dependents(db: Session, source_id: UUID) -> list[UUID]:
    return list(db.scalars(select(Job.id).join(Dependency, Dependency.target_job_id == Job.id)
                          .where(Dependency.source_job_id == source_id, Job.state.not_in(TERMINAL_STATES)).distinct()))
