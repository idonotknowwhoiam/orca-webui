"""Persist archived computers while retaining their calculation history."""

from alembic import op
import sqlalchemy as sa

revision = "0004_computer_archive"
down_revision = "0003_agent_enrollment"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("computers", sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.create_check_constraint("archived_computer_inactive", "computers", "archived_at IS NULL OR NOT active")


def downgrade():
    op.drop_constraint("archived_computer_inactive", "computers", type_="check")
    op.drop_column("computers", "archived_at")
