from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


class Database:
    def __init__(self, url: URL) -> None:
        self.engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_timeout=2,
            connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
        )
        self.sessions = sessionmaker(self.engine, class_=Session)

    def migration_revision(self) -> str | None:
        with self.engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('alembic_version')")) is None:
                return None
            revisions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
            return str(revisions[0][0]) if len(revisions) == 1 else None

    def close(self) -> None:
        self.engine.dispose()
