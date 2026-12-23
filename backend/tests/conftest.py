import os
import uuid
from pathlib import Path

import psycopg
from psycopg import sql
import pytest
from sqlalchemy.engine import make_url


@pytest.fixture
def database_url():
    """An isolated, disposable database on a real test PostgreSQL instance."""
    admin_url = os.environ.get("ORCA_TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("ORCA_TEST_DATABASE_URL is required for PostgreSQL integration tests")
    url = make_url(admin_url)
    db_name = f"orca_test_{uuid.uuid4().hex}"
    dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
        try:
            yield url.set(database=db_name, drivername="postgresql+psycopg").render_as_string(hide_password=False)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(db_name)))


@pytest.fixture
def file_root(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    return root


@pytest.fixture
def test_executable():
    return Path(__file__).resolve().parents[2] / "tests/fixtures/orca/fake_orca.py"


@pytest.fixture
def api_client():
    from fastapi.testclient import TestClient

    def client(app, **kwargs):
        return TestClient(app, base_url="https://orca.test", **kwargs)

    return client
