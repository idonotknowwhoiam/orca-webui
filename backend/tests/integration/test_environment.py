from sqlalchemy import create_engine, text


def test_isolated_postgres(database_url, file_root, api_client):
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            assert connection.execute(text("SELECT current_database()")).scalar_one().startswith("orca_test_")
            connection.execute(text("CREATE TABLE fixture_test (id bigint PRIMARY KEY)"))
    finally:
        engine.dispose()
    assert file_root.is_dir()
    assert callable(api_client)
