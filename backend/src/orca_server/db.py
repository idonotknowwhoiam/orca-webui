"""Database sessions and migration entry points."""

from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from orca_server.config import Settings

QUEUE_LOCK = 0x4F524341


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_db_engine(settings: Settings):
    return create_engine(settings.database.connection_url(), pool_pre_ping=True, hide_parameters=True)


def session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def queue_lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": QUEUE_LOCK})


def alembic_config(settings: Settings) -> Config:
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["settings"] = settings
    return cfg


def migrate(settings: Settings) -> None:
    command.upgrade(alembic_config(settings), "head")
