from alembic import context

from orca_server.config import load_settings
from orca_server.db import create_db_engine
from orca_server.models import Base


def run_migrations() -> None:
    settings = context.config.attributes.get("settings") or load_settings()
    if context.is_offline_mode():
        context.configure(
            url=settings.database.connection_url(),
            target_metadata=Base.metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
    else:
        engine = create_db_engine(settings)
        try:
            with engine.connect() as connection:
                context.configure(connection=connection, target_metadata=Base.metadata)
                with context.begin_transaction():
                    context.run_migrations()
        finally:
            engine.dispose()


run_migrations()
