"""Create configured identities and browser sessions."""

from alembic import op
import sqlalchemy as sa

revision = "0001_identity"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(128), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("csrf_token", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("expires_at > created_at", name="session_positive_ttl"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table(
        "computers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False, unique=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("installation_id", sa.Uuid()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("orca_version", sa.Text()),
        sa.Column("configured_cores", sa.BigInteger()),
        sa.Column("configured_memory_mib", sa.BigInteger()),
        sa.Column("cpu_pct", sa.Double()),
        sa.Column("ram_used_bytes", sa.BigInteger()),
        sa.Column("ram_total_bytes", sa.BigInteger()),
        sa.Column("disk_free_bytes", sa.BigInteger()),
        sa.Column("disk_total_bytes", sa.BigInteger()),
        sa.Column("health_message", sa.Text()),
        sa.Column("observed_at", sa.DateTime(timezone=True)),
        sa.Column("queue_paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("queue_revision", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("reconciliation_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reconciliation_reason", sa.Text()),
        sa.CheckConstraint("queue_revision >= 0", name="queue_revision_nonnegative"),
        sa.CheckConstraint("configured_cores > 0", name="positive_cores"),
        sa.CheckConstraint("configured_memory_mib > 0", name="positive_memory"),
        sa.CheckConstraint("cpu_pct BETWEEN 0 AND 100", name="cpu_pct_range"),
        sa.CheckConstraint("ram_used_bytes BETWEEN 0 AND ram_total_bytes", name="ram_used_range"),
        sa.CheckConstraint("ram_total_bytes >= 0", name="ram_total_nonnegative"),
        sa.CheckConstraint("disk_free_bytes BETWEEN 0 AND disk_total_bytes", name="disk_free_range"),
        sa.CheckConstraint("disk_total_bytes >= 0", name="disk_total_nonnegative"),
    )


def downgrade():
    op.drop_table("computers")
    op.drop_table("sessions")
    op.drop_table("users")
