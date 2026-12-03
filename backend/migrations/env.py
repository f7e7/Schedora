from alembic import context

from schedora.config import Settings
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobRow
from schedora.persistence.models import academic


def run_migrations() -> None:
    settings = Settings()  # type: ignore[call-arg]
    metadata = academic.University.metadata
    assert JobRow.metadata is metadata
    if context.is_offline_mode():
        context.configure(
            url=settings.database_url.get_secret_value(),
            target_metadata=metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    database = Database(settings)
    try:
        with database.engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        database.close()


run_migrations()
