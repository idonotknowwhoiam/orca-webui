def test_durable_sqlite(sqlite_connection, test_executable):
    assert sqlite_connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert sqlite_connection.execute("PRAGMA synchronous").fetchone() == (2,)
    assert sqlite_connection.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert test_executable.is_file()
