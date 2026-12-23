from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from orca_server.db import utcnow
from orca_server.models import Base
from orca_server.models.jobs import FILE_KINDS, choices


class FileBlob(Base):
    __tablename__ = "file_blobs"
    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="blob_size_nonnegative"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="blob_sha256"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    state: Mapped[str] = mapped_column(choices("file_blob_state", ("committed", "deleting")), default="committed")


class FileTransfer(Base):
    __tablename__ = "file_transfers"
    __table_args__ = (
        UniqueConstraint("owner_kind", "owner_uuid", "client_transfer_id", name="transfer_client_unique"),
        CheckConstraint("committed_offset >= 0 AND committed_offset <= total_bytes", name="transfer_offset_range"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="transfer_sha256"),
        CheckConstraint("expected_revision IS NULL OR expected_revision >= 0", name="transfer_revision_nonnegative"),
        CheckConstraint("(published_entry_uuid IS NULL) = (published_revision IS NULL)", name="transfer_publication_pair"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_kind: Mapped[str] = mapped_column(choices("transfer_owner_kind", ("draft", "attempt")))
    owner_uuid: Mapped[UUID] = mapped_column(Uuid, index=True)
    file_kind: Mapped[str] = mapped_column(choices("transfer_file_kind", FILE_KINDS))
    relative_path: Mapped[str] = mapped_column(Text)
    total_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    committed_offset: Mapped[int] = mapped_column(BigInteger, default=0)
    blob_id: Mapped[UUID | None] = mapped_column(ForeignKey("file_blobs.id"), index=True)
    state: Mapped[str] = mapped_column(choices("transfer_state", ("receiving", "complete", "abandoned")), default="receiving")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    client_transfer_id: Mapped[UUID] = mapped_column(Uuid)
    expected_revision: Mapped[int | None] = mapped_column(BigInteger)
    published_entry_uuid: Mapped[UUID | None] = mapped_column(Uuid)
    published_revision: Mapped[int | None] = mapped_column(BigInteger)


class LogStream(Base):
    __tablename__ = "log_streams"
    __table_args__ = (CheckConstraint("parser_offset >= 0 AND parser_offset <= committed_offset", name="log_offset_range"),)

    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("attempts.id", ondelete="CASCADE"), primary_key=True)
    channel: Mapped[str] = mapped_column(choices("log_channel", ("stdout", "stderr")), primary_key=True)
    committed_offset: Mapped[int] = mapped_column(BigInteger, default=0)
    final_blob_id: Mapped[UUID | None] = mapped_column(ForeignKey("file_blobs.id"), index=True)
    parser_offset: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
