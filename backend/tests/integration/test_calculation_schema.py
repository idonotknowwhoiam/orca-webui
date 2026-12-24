from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from orca_server.db import alembic_config, create_db_engine, session_factory
from orca_server.models.attempts import Attempt
from orca_server.models.identity import Computer, User
from orca_server.models.jobs import Job, Manifest, Project


def test_upgrade_preserves_identities_and_enforces_reservations(settings):
    config = alembic_config(settings)
    command.upgrade(config, "0001_identity")
    engine = create_db_engine(settings)
    sessions = session_factory(engine)
    try:
        with sessions.begin() as db:
            db.add_all(User(username=user.username, password_hash=user.password_hash.get_secret_value())
                       for user in settings.users)
            for computer in settings.computers:
                # Seed revision 0001 using its columns, independently of the current ORM.
                db.execute(
                    text("INSERT INTO computers (id, name, token_hash) VALUES (:id, :name, :token_hash)"),
                    {"id": uuid4(), "name": computer.name, "token_hash": computer.token_hash.get_secret_value()},
                )
            user_ids = list(db.scalars(select(User.id).order_by(User.username)))
            computer_ids = list(db.scalars(select(Computer.id).order_by(Computer.name)))
        command.upgrade(config, "head")
        with sessions.begin() as db:
            assert list(db.scalars(select(User.id).order_by(User.username))) == user_ids
            assert list(db.scalars(select(Computer.id).order_by(Computer.name))) == computer_ids
            project = Project(name="Study", created_by=user_ids[0])
            db.add(project)
            db.flush()
            jobs = []
            for i in range(2):
                job = Job(project_id=project.id, author_id=user_ids[0], title=f"Job {i}", state="draft")
                db.add(job)
                db.flush()
                manifest = Manifest(kind="prepared", job_id=job.id)
                db.add(manifest)
                db.flush()
                jobs.append((job.id, manifest.id))
            db.add(Attempt(job_id=jobs[0][0], prepared_manifest_id=jobs[0][1], number=1,
                           computer_id=computer_ids[0], installation_id=uuid4(), state="reserved"))
        with pytest.raises(IntegrityError), sessions.begin() as db:
            db.add(Attempt(job_id=jobs[1][0], prepared_manifest_id=jobs[1][1], number=1,
                           computer_id=computer_ids[0], installation_id=uuid4(), state="reserved"))
        with pytest.raises(IntegrityError), sessions.begin() as db:
            db.add(Attempt(job_id=jobs[0][0], prepared_manifest_id=jobs[0][1], number=2,
                           computer_id=computer_ids[1], installation_id=uuid4(), state="reserved"))
        # Validate the deferred FK/queue constraints in the real schema.
        schema = inspect(engine)
        assert {"fk_job_draft_manifest", "fk_job_frozen_manifest", "fk_job_prepared_manifest", "fk_job_latest_attempt"} <= {
            item["name"] for item in schema.get_foreign_keys("jobs")
        }
        with sessions.begin() as db:
            assert db.execute(text("SELECT condeferrable FROM pg_constraint WHERE conname = 'job_queue_position_unique'")).scalar_one()
        command.downgrade(config, "0001_identity")
        with sessions.begin() as db:
            assert list(db.scalars(select(User.id).order_by(User.username))) == user_ids
    finally:
        engine.dispose()
