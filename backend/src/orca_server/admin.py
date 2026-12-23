"""Operator reconciliation with explicit evidence and compare-and-set state."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from orca_server.api.errors import ApiError
from orca_server.config import ConfigError, load_settings
from orca_server.db import create_db_engine, queue_lock, session_factory
from orca_server.jobs.audit import audit
from orca_server.jobs.dispatch import reservation
from orca_server.jobs.queue import get_computer
from orca_server.models.attempts import AttemptReceipt
from orca_server.models.identity import User


def inspect_computer(db, computer_id: UUID) -> dict:
    computer = get_computer(db, computer_id)
    active = reservation(db, computer_id)
    receipts = db.scalars(select(AttemptReceipt).where(AttemptReceipt.computer_id == computer_id)
                          .order_by(AttemptReceipt.finalized_at.desc()).limit(100))
    return {
        'computer_id': str(computer.id), 'installation_id': str(computer.installation_id) if computer.installation_id else None,
        'active_attempt_id': str(active.id) if active else None, 'state': active.state if active else None,
        'authorization_id': str(active.authorization_id) if active and active.authorization_id else None,
        'queue_revision': computer.queue_revision, 'reconciliation_required': computer.reconciliation_required,
        'reason': computer.reconciliation_reason,
        'receipts': [{'receipt_id': str(r.receipt_id), 'attempt_id': str(r.attempt_uuid), 'receipt_digest': r.receipt_digest,
                      'acknowledged': r.acknowledged_at is not None} for r in receipts],
    }


def apply_reconciliation(db, computer_id: UUID, operator: str, mode: str, expected_installation: UUID | None,
                         expected_attempt: UUID | None, expected_revision: int, installation: UUID, evidence: dict, reason: str):
    queue_lock(db)
    computer = get_computer(db, computer_id)
    actor = db.scalar(select(User).where(User.username == operator, User.active))
    if actor is None:
        raise ApiError(403, 'unknown_operator', 'Configured active operator required')
    active = reservation(db, computer_id)
    if (computer.installation_id, active.id if active else None, computer.queue_revision) != (
        expected_installation, expected_attempt, expected_revision
    ):
        raise ApiError(409, 'reconciliation_conflict', 'Computer binding, attempt or queue changed', inspect_computer(db, computer_id))
    if not computer.reconciliation_required or not reason.strip() or evidence.get('protected_copy_verified') is not True:
        raise ApiError(409, 'evidence_required', 'Hold, reason and verified protected copy required')
    if evidence.get('installation_id') != str(installation):
        raise ApiError(409, 'evidence_mismatch', 'Inspected installation differs')
    if mode == 'resume-known':
        if (active is None or installation != computer.installation_id or
            evidence.get('active_attempt_id') != str(active.id) or
            evidence.get('authorization_id') != (str(active.authorization_id) if active.authorization_id else None) or
            evidence.get('journal_verified') is not True or not isinstance(evidence.get('active_unit'), bool)):
            raise ApiError(409, 'unsafe_resume', 'Original binding and verified matching journal/unit evidence required')
    elif mode == 'rebind-idle':
        if (active is not None or evidence.get('active_attempt_id') is not None or
            evidence.get('active_unit') is not False or evidence.get('old_installation_inactive') is not True):
            raise ApiError(409, 'unsafe_rebind', 'No reservation or process may remain on either installation')
        computer.installation_id = installation
        computer.last_seen_at = None
    else:
        raise ApiError(422, 'unknown_mode', 'Unsupported reconciliation mode')
    computer.reconciliation_required = False
    computer.reconciliation_reason = None
    computer.health_message = None
    computer.queue_revision += 1
    audit(db, actor.id, 'computer', computer.id, 'reconcile', mode=mode, reason=reason,
          old_installation=str(expected_installation) if expected_installation else None, installation=str(installation),
          attempt_id=str(expected_attempt) if expected_attempt else None,
          evidence_sha256=sha256(json.dumps(evidence, sort_keys=True, separators=(',', ':')).encode()).hexdigest())
    db.flush()
    return inspect_computer(db, computer_id)


def nullable_uuid(value: str):
    return None if value.lower() == 'none' else UUID(value)


def main():
    parser = argparse.ArgumentParser(description='ORCA server operator reconciliation')
    commands = parser.add_subparsers(dest='command', required=True)
    reconcile = commands.add_parser('reconcile')
    reconcile.add_argument('--computer', type=UUID, required=True)
    reconcile.add_argument('--operator', required=True)
    action = reconcile.add_mutually_exclusive_group(required=True)
    action.add_argument('--inspect', action='store_true')
    action.add_argument('--apply', action='store_true')
    reconcile.add_argument('--mode', choices=['resume-known', 'rebind-idle'])
    reconcile.add_argument('--expected-installation', type=nullable_uuid, default=argparse.SUPPRESS)
    reconcile.add_argument('--expected-attempt', type=nullable_uuid, default=argparse.SUPPRESS)
    reconcile.add_argument('--expected-queue-revision', type=int)
    reconcile.add_argument('--installation', type=UUID)
    reconcile.add_argument('--evidence-file', type=Path)
    reconcile.add_argument('--reason')
    reconcile.add_argument('--confirm', action='store_true')
    args = parser.parse_args()
    if args.apply and (not args.confirm or not args.mode or not args.reason or not args.evidence_file or
                       not args.installation or args.expected_queue_revision is None or
                       not hasattr(args, 'expected_installation') or not hasattr(args, 'expected_attempt')):
        parser.error('Apply requires explicit expected IDs, revision, mode, installation, evidence, reason and confirmation')
    engine = None
    try:
        engine = create_db_engine(load_settings())
        with session_factory(engine).begin() as db:
            queue_lock(db)
            if args.inspect:
                if not db.scalar(select(User.id).where(User.username == args.operator, User.active)):
                    raise ApiError(403, 'unknown_operator', 'Configured active operator required')
                result = inspect_computer(db, args.computer)
            else:
                evidence = json.loads(args.evidence_file.read_text())
                if not isinstance(evidence, dict):
                    raise ValueError('Evidence must be an object')
                result = apply_reconciliation(db, args.computer, args.operator, args.mode, args.expected_installation,
                                              args.expected_attempt, args.expected_queue_revision, args.installation, evidence, args.reason)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except ApiError as exc:
        print(f'Reconciliation rejected: {exc.code}', file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, SQLAlchemyError, ConfigError) as exc:
        print(f'Reconciliation failed ({type(exc).__name__})', file=sys.stderr)
        sys.exit(1)
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    main()
