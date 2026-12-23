from uuid import UUID

from sqlalchemy.orm import Session

from orca_server.models.jobs import UserAction


def audit(db: Session, actor: UUID, kind: str, target: UUID, action: str, **details) -> None:
    db.add(UserAction(actor_id=actor, target_kind=kind, target_uuid=target, action=action, details=details))
