from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Double, ForeignKey, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from orca_server.db import utcnow
from orca_server.models import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String(128), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (CheckConstraint("expires_at > created_at", name="session_positive_ttl"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Computer(Base):
    __tablename__ = "computers"
    __table_args__ = (
        CheckConstraint("archived_at IS NULL OR NOT active", name="archived_computer_inactive"),
        CheckConstraint("queue_revision >= 0", name="queue_revision_nonnegative"),
        CheckConstraint("configured_cores > 0", name="positive_cores"),
        CheckConstraint("configured_memory_mib > 0", name="positive_memory"),
        CheckConstraint("cpu_pct BETWEEN 0 AND 100", name="cpu_pct_range"),
        CheckConstraint("ram_used_bytes BETWEEN 0 AND ram_total_bytes", name="ram_used_range"),
        CheckConstraint("ram_total_bytes >= 0", name="ram_total_nonnegative"),
        CheckConstraint("disk_free_bytes BETWEEN 0 AND disk_total_bytes", name="disk_free_range"),
        CheckConstraint("disk_total_bytes >= 0", name="disk_total_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    enrolled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    installation_id: Mapped[UUID | None] = mapped_column(Uuid)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    orca_version: Mapped[str | None] = mapped_column(Text)
    configured_cores: Mapped[int | None] = mapped_column(BigInteger)
    configured_memory_mib: Mapped[int | None] = mapped_column(BigInteger)
    cpu_pct: Mapped[float | None] = mapped_column(Double)
    ram_used_bytes: Mapped[int | None] = mapped_column(BigInteger)
    ram_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    disk_free_bytes: Mapped[int | None] = mapped_column(BigInteger)
    disk_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    health_message: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queue_paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    queue_revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
    reconciliation_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    reconciliation_reason: Mapped[str | None] = mapped_column(Text)


class AgentEnrollment(Base):
    __tablename__ = "agent_enrollments"

    name: Mapped[str] = mapped_column(String(128), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
