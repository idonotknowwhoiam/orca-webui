"""Calculation metadata, file delivery and attempts."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_calculations"
down_revision = "0001_identity"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('file_blobs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('storage_key', sa.Text(), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('state', sa.Enum('committed', 'deleting', name='file_blob_state', native_enum=False, create_constraint=True), nullable=False),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name='blob_sha256'),
        sa.CheckConstraint('size_bytes >= 0', name='blob_size_nonnegative'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('storage_key')
    )
    op.create_table('attempt_receipts',
        sa.Column('receipt_id', sa.Uuid(), nullable=False),
        sa.Column('attempt_uuid', sa.Uuid(), nullable=False),
        sa.Column('job_uuid', sa.Uuid(), nullable=False),
        sa.Column('computer_id', sa.Uuid(), nullable=False),
        sa.Column('installation_id', sa.Uuid(), nullable=False),
        sa.Column('manifest_id', sa.Uuid(), nullable=False),
        sa.Column('manifest_digest', sa.String(length=64), nullable=False),
        sa.Column('receipt_digest', sa.String(length=64), nullable=False),
        sa.Column('outcome', sa.Enum('succeeded', 'failed', 'interrupted', 'cancelled', name='receipt_outcome', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('finalized_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('file_descriptors', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column('technical_status', sa.Text(), nullable=True),
        sa.Column('checks', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['computer_id'], ['computers.id'], ),
        sa.PrimaryKeyConstraint('receipt_id'),
        sa.UniqueConstraint('attempt_uuid')
    )
    op.create_index(op.f('ix_attempt_receipts_job_uuid'), 'attempt_receipts', ['job_uuid'], unique=False)
    op.create_table('file_transfers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_kind', sa.Enum('draft', 'attempt', name='transfer_owner_kind', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('owner_uuid', sa.Uuid(), nullable=False),
        sa.Column('file_kind', sa.Enum('input', 'work_file', 'stdout', 'stderr', 'executed_input', name='transfer_file_kind', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('relative_path', sa.Text(), nullable=False),
        sa.Column('total_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('committed_offset', sa.BigInteger(), nullable=False),
        sa.Column('blob_id', sa.Uuid(), nullable=True),
        sa.Column('state', sa.Enum('receiving', 'complete', 'abandoned', name='transfer_state', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('client_transfer_id', sa.Uuid(), nullable=False),
        sa.Column('expected_revision', sa.BigInteger(), nullable=True),
        sa.Column('published_entry_uuid', sa.Uuid(), nullable=True),
        sa.Column('published_revision', sa.BigInteger(), nullable=True),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name='transfer_sha256'),
        sa.CheckConstraint('(published_entry_uuid IS NULL) = (published_revision IS NULL)', name='transfer_publication_pair'),
        sa.CheckConstraint('committed_offset >= 0 AND committed_offset <= total_bytes', name='transfer_offset_range'),
        sa.CheckConstraint('expected_revision IS NULL OR expected_revision >= 0', name='transfer_revision_nonnegative'),
        sa.ForeignKeyConstraint(['blob_id'], ['file_blobs.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_kind', 'owner_uuid', 'client_transfer_id', name='transfer_client_unique')
    )
    op.create_index(op.f('ix_file_transfers_blob_id'), 'file_transfers', ['blob_id'], unique=False)
    op.create_index(op.f('ix_file_transfers_owner_uuid'), 'file_transfers', ['owner_uuid'], unique=False)
    op.create_table('projects',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_by', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('length(trim(name)) > 0', name='project_name_nonempty'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('user_actions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=False),
        sa.Column('target_kind', sa.Text(), nullable=False),
        sa.Column('target_uuid', sa.Uuid(), nullable=False),
        sa.Column('action', sa.Text(), nullable=False),
        sa.Column('happened_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_user_actions_target_uuid'), 'user_actions', ['target_uuid'], unique=False)
    op.create_table('jobs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('author_id', sa.Uuid(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revision', sa.BigInteger(), nullable=False),
        sa.Column('state', sa.Enum('draft', 'queued', 'waiting_dependency', 'blocked', 'preparing', 'running', 'transferring_results', 'succeeded', 'failed', 'interrupted', 'cancelled', name='job_state', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('computer_id', sa.Uuid(), nullable=True),
        sa.Column('queue_position', sa.BigInteger(), nullable=True),
        sa.Column('main_input_path', sa.Text(), nullable=True),
        sa.Column('draft_manifest_id', sa.Uuid(), nullable=True),
        sa.Column('frozen_manifest_id', sa.Uuid(), nullable=True),
        sa.Column('prepared_manifest_id', sa.Uuid(), nullable=True),
        sa.Column('latest_attempt_id', sa.Uuid(), nullable=True),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(state IN ('queued','waiting_dependency','blocked')) = (queue_position IS NOT NULL)", name='waiting_queue_position'),
        sa.CheckConstraint("state = 'draft' OR (computer_id IS NOT NULL AND main_input_path IS NOT NULL)", name='submitted_job_input'),
        sa.CheckConstraint('length(trim(title)) > 0', name='job_title_nonempty'),
        sa.CheckConstraint('queue_position IS NULL OR queue_position > 0', name='positive_queue_position'),
        sa.CheckConstraint('revision >= 0', name='job_revision_nonnegative'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['computer_id'], ['computers.id'], ),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('computer_id', 'queue_position', deferrable=True, initially='DEFERRED', name='job_queue_position_unique')
    )
    op.create_index(op.f('ix_jobs_computer_id'), 'jobs', ['computer_id'], unique=False)
    op.create_index(op.f('ix_jobs_project_id'), 'jobs', ['project_id'], unique=False)
    op.create_index(op.f('ix_jobs_state'), 'jobs', ['state'], unique=False)
    op.create_table('dependencies',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('target_job_id', sa.Uuid(), nullable=False),
        sa.Column('source_job_id', sa.Uuid(), nullable=True),
        sa.Column('source_job_uuid', sa.Uuid(), nullable=False),
        sa.Column('source_job_label', sa.Text(), nullable=False),
        sa.Column('source_path', sa.Text(), nullable=False),
        sa.Column('target_path', sa.Text(), nullable=False),
        sa.Column('canonical_target_path', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['source_job_id'], ['jobs.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('target_job_id', 'canonical_target_path', name='dependency_target_unique')
    )
    op.create_index(op.f('ix_dependencies_source_job_id'), 'dependencies', ['source_job_id'], unique=False)
    op.create_index(op.f('ix_dependencies_target_job_id'), 'dependencies', ['target_job_id'], unique=False)
    op.create_table('manifests',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.Enum('draft', 'frozen', 'prepared', 'result', name='manifest_kind', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('job_id', sa.Uuid(), nullable=True),
        sa.Column('attempt_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('sealed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('digest', sa.String(length=64), nullable=True),
        sa.Column('declared_entries', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column('diagnostics', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("(sealed_at IS NULL) = (digest IS NULL) OR kind = 'result'", name='manifest_seal_digest'),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_manifests_job_id'), 'manifests', ['job_id'], unique=False)
    op.create_table('attempts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('job_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.BigInteger(), nullable=False),
        sa.Column('computer_id', sa.Uuid(), nullable=False),
        sa.Column('installation_id', sa.Uuid(), nullable=False),
        sa.Column('prepared_manifest_id', sa.Uuid(), nullable=False),
        sa.Column('result_manifest_id', sa.Uuid(), nullable=True),
        sa.Column('state', sa.Enum('reserved', 'preparing', 'launch_authorized', 'running', 'uploading', 'succeeded', 'failed', 'interrupted', 'cancelled', name='attempt_state', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('reserved_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('launch_authorized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('authorization_id', sa.Uuid(), nullable=True),
        sa.Column('executed_input_sha256', sa.String(length=64), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('process_finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finalized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('orca_version', sa.Text(), nullable=True),
        sa.Column('nprocs', sa.BigInteger(), nullable=True),
        sa.Column('memory_budget_mib', sa.BigInteger(), nullable=True),
        sa.Column('maxcore_mib', sa.BigInteger(), nullable=True),
        sa.Column('stop_requested_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('stop_command_id', sa.Uuid(), nullable=True),
        sa.Column('stop_requested_by', sa.Uuid(), nullable=True),
        sa.Column('exit_code', sa.BigInteger(), nullable=True),
        sa.Column('signal', sa.BigInteger(), nullable=True),
        sa.Column('termination_reason', sa.Enum('exited', 'launch_error', 'external_interruption', 'user_stop', name='termination_reason', native_enum=False, create_constraint=True), nullable=True),
        sa.Column('technical_status', sa.Text(), nullable=True),
        sa.Column('last_event_seq', sa.BigInteger(), nullable=False),
        sa.Column('last_event_digest', sa.String(length=64), nullable=True),
        sa.Column('receipt_id', sa.Uuid(), nullable=True),
        sa.Column('receipt_digest', sa.String(length=64), nullable=True),
        sa.CheckConstraint("(state IN ('succeeded','failed','interrupted','cancelled')) = (finalized_at IS NOT NULL)", name='attempt_finalized_state'),
        sa.CheckConstraint('nprocs > 0 AND memory_budget_mib > 0 AND maxcore_mib > 0', name='attempt_positive_resources'),
        sa.CheckConstraint('number > 0 AND last_event_seq >= 0', name='attempt_number_seq'),
        sa.ForeignKeyConstraint(['computer_id'], ['computers.id'], ),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['prepared_manifest_id'], ['manifests.id'], ),
        sa.ForeignKeyConstraint(['result_manifest_id'], ['manifests.id'], ),
        sa.ForeignKeyConstraint(['stop_requested_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('job_id', 'number', name='attempt_job_number_unique')
    )
    op.create_index('attempt_one_active_computer', 'attempts', ['computer_id'], unique=True, postgresql_where=sa.text('finalized_at IS NULL'))
    op.create_index('attempt_one_active_job', 'attempts', ['job_id'], unique=True, postgresql_where=sa.text('finalized_at IS NULL'))
    op.create_table('manifest_entries',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('manifest_id', sa.Uuid(), nullable=False),
        sa.Column('relative_path', sa.Text(), nullable=False),
        sa.Column('file_kind', sa.Enum('input', 'work_file', 'stdout', 'stderr', 'executed_input', name='manifest_file_kind', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('blob_id', sa.Uuid(), nullable=False),
        sa.Column('source_job_uuid', sa.Uuid(), nullable=True),
        sa.Column('source_attempt_uuid', sa.Uuid(), nullable=True),
        sa.Column('source_path', sa.Text(), nullable=True),
        sa.Column('source_digest', sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(['blob_id'], ['file_blobs.id'], ),
        sa.ForeignKeyConstraint(['manifest_id'], ['manifests.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('manifest_id', 'file_kind', 'relative_path', name='manifest_entry_unique')
    )
    op.create_index(op.f('ix_manifest_entries_blob_id'), 'manifest_entries', ['blob_id'], unique=False)
    op.create_index(op.f('ix_manifest_entries_manifest_id'), 'manifest_entries', ['manifest_id'], unique=False)
    op.create_table('attempt_events',
        sa.Column('attempt_id', sa.Uuid(), nullable=False),
        sa.Column('seq', sa.BigInteger(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('payload_digest', sa.String(length=64), nullable=False),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint('seq > 0', name='event_positive_seq'),
        sa.ForeignKeyConstraint(['attempt_id'], ['attempts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('attempt_id', 'seq')
    )
    op.create_table('log_streams',
        sa.Column('attempt_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.Enum('stdout', 'stderr', name='log_channel', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('committed_offset', sa.BigInteger(), nullable=False),
        sa.Column('final_blob_id', sa.Uuid(), nullable=True),
        sa.Column('parser_offset', sa.BigInteger(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('parser_offset >= 0 AND parser_offset <= committed_offset', name='log_offset_range'),
        sa.ForeignKeyConstraint(['attempt_id'], ['attempts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['final_blob_id'], ['file_blobs.id'], ),
        sa.PrimaryKeyConstraint('attempt_id', 'channel')
    )
    op.create_index(op.f('ix_log_streams_final_blob_id'), 'log_streams', ['final_blob_id'], unique=False)
    op.create_table('metric_samples',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('attempt_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.Enum('stdout', 'stderr', name='metric_channel', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('source_offset', sa.BigInteger(), nullable=False),
        sa.Column('sample_ordinal', sa.BigInteger(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('stage', sa.Text(), nullable=False),
        sa.Column('iteration', sa.BigInteger(), nullable=True),
        sa.Column('point', sa.BigInteger(), nullable=True),
        sa.Column('value', sa.Double(), nullable=False),
        sa.Column('unit', sa.Text(), nullable=True),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("value > '-Infinity'::float8 AND value < 'Infinity'::float8", name='metric_value_finite'),
        sa.CheckConstraint('source_offset >= 0 AND sample_ordinal >= 0', name='metric_sample_offsets'),
        sa.ForeignKeyConstraint(['attempt_id'], ['attempts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('attempt_id', 'channel', 'source_offset', 'sample_ordinal', name='metric_sample_unique')
    )
    op.create_index(op.f('ix_metric_samples_attempt_id'), 'metric_samples', ['attempt_id'], unique=False)
    op.create_table('result_checks',
        sa.Column('attempt_id', sa.Uuid(), nullable=False),
        sa.Column('check_key', sa.Text(), nullable=False),
        sa.Column('required', sa.Boolean(), nullable=False),
        sa.Column('status', sa.Enum('not_run', 'pass', 'fail', name='result_check_status', native_enum=False, create_constraint=True), nullable=False),
        sa.Column('evidence', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['attempt_id'], ['attempts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('attempt_id', 'check_key')
    )

    # Cyclic references are added after both sides exist.
    op.create_foreign_key("fk_job_draft_manifest", "jobs", "manifests", ["draft_manifest_id"], ["id"])
    op.create_foreign_key("fk_job_frozen_manifest", "jobs", "manifests", ["frozen_manifest_id"], ["id"])
    op.create_foreign_key("fk_job_prepared_manifest", "jobs", "manifests", ["prepared_manifest_id"], ["id"])
    op.create_foreign_key("fk_job_latest_attempt", "jobs", "attempts", ["latest_attempt_id"], ["id"])
    op.create_foreign_key("fk_manifest_attempt", "manifests", "attempts", ["attempt_id"], ["id"], ondelete="CASCADE")


def downgrade():
    op.drop_constraint("fk_manifest_attempt", "manifests", type_="foreignkey")
    op.drop_constraint("fk_job_latest_attempt", "jobs", type_="foreignkey")
    op.drop_constraint("fk_job_prepared_manifest", "jobs", type_="foreignkey")
    op.drop_constraint("fk_job_frozen_manifest", "jobs", type_="foreignkey")
    op.drop_constraint("fk_job_draft_manifest", "jobs", type_="foreignkey")
    op.drop_table('result_checks')
    op.drop_index(op.f('ix_metric_samples_attempt_id'), table_name='metric_samples')
    op.drop_table('metric_samples')
    op.drop_index(op.f('ix_log_streams_final_blob_id'), table_name='log_streams')
    op.drop_table('log_streams')
    op.drop_table('attempt_events')
    op.drop_index(op.f('ix_manifest_entries_manifest_id'), table_name='manifest_entries')
    op.drop_index(op.f('ix_manifest_entries_blob_id'), table_name='manifest_entries')
    op.drop_table('manifest_entries')
    op.drop_index('attempt_one_active_job', table_name='attempts', postgresql_where=sa.text('finalized_at IS NULL'))
    op.drop_index('attempt_one_active_computer', table_name='attempts', postgresql_where=sa.text('finalized_at IS NULL'))
    op.drop_table('attempts')
    op.drop_index(op.f('ix_manifests_job_id'), table_name='manifests')
    op.drop_table('manifests')
    op.drop_index(op.f('ix_dependencies_target_job_id'), table_name='dependencies')
    op.drop_index(op.f('ix_dependencies_source_job_id'), table_name='dependencies')
    op.drop_table('dependencies')
    op.drop_index(op.f('ix_jobs_state'), table_name='jobs')
    op.drop_index(op.f('ix_jobs_project_id'), table_name='jobs')
    op.drop_index(op.f('ix_jobs_computer_id'), table_name='jobs')
    op.drop_table('jobs')
    op.drop_index(op.f('ix_user_actions_target_uuid'), table_name='user_actions')
    op.drop_table('user_actions')
    op.drop_table('projects')
    op.drop_index(op.f('ix_file_transfers_owner_uuid'), table_name='file_transfers')
    op.drop_index(op.f('ix_file_transfers_blob_id'), table_name='file_transfers')
    op.drop_table('file_transfers')
    op.drop_index(op.f('ix_attempt_receipts_job_uuid'), table_name='attempt_receipts')
    op.drop_table('attempt_receipts')
    op.drop_table('file_blobs')
