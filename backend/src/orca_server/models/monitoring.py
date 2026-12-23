from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Double, ForeignKey, Identity, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orca_server.db import utcnow
from orca_server.models import Base
from orca_server.models.jobs import choices


class MetricSample(Base):
    __tablename__ = "metric_samples"
    __table_args__ = (
        UniqueConstraint("attempt_id", "channel", "source_offset", "sample_ordinal", name="metric_sample_unique"),
        CheckConstraint("source_offset >= 0 AND sample_ordinal >= 0", name="metric_sample_offsets"),
        CheckConstraint("value > '-Infinity'::float8 AND value < 'Infinity'::float8", name="metric_value_finite"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("attempts.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(choices("metric_channel", ("stdout", "stderr")))
    source_offset: Mapped[int] = mapped_column(BigInteger)
    sample_ordinal: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text)
    iteration: Mapped[int | None] = mapped_column(BigInteger)
    point: Mapped[int | None] = mapped_column(BigInteger)
    value: Mapped[float] = mapped_column(Double)
    unit: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResultCheck(Base):
    __tablename__ = "result_checks"

    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("attempts.id", ondelete="CASCADE"), primary_key=True)
    check_key: Mapped[str] = mapped_column(Text, primary_key=True)
    required: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(choices("result_check_status", ("not_run", "pass", "fail")))
    evidence: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
