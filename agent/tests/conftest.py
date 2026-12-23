import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def sqlite_connection(tmp_path):
    with sqlite3.connect(tmp_path / "state.sqlite3") as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA foreign_keys=ON")
        yield connection
    connection.close()


@pytest.fixture
def test_executable():
    return Path(__file__).resolve().parents[2] / "tests/fixtures/orca/fake_orca.py"
