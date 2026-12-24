"""Persist one-time agent enrollment and enrolled computers."""

from alembic import op
import sqlalchemy as sa

revision = "0003_agent_enrollment"
down_revision = "0002_calculations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "computers",
        sa.Column("enrolled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "agent_enrollments",
        sa.Column("name", sa.String(128), primary_key=True),
        sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
    )


def downgrade():
    op.drop_table("agent_enrollments")
    op.drop_column("computers", "enrolled")
