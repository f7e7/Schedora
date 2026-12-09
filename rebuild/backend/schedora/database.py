from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )


class Database:
    def __init__(self, url: URL) -> None:
        self.engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_timeout=2,
            connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
        )
        self.sessions = sessionmaker(self.engine, class_=Session)

    @contextmanager
    def tenant_transaction(self, tenant_id: UUID) -> Iterator[Session]:
        with self.sessions.begin() as session:
            session.execute(
                text("SELECT set_config('schedora.tenant_id', :tenant, true)"),
                {"tenant": str(tenant_id)},
            )
            yield session

    def migration_revision(self) -> str | None:
        with self.engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('alembic_version')")) is None:
                return None
            revisions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
            return str(revisions[0][0]) if len(revisions) == 1 else None

    def close(self) -> None:
        self.engine.dispose()

    def require_restricted(self) -> None:
        with self.engine.connect() as connection:
            privileged = connection.scalar(
                text(
                    "SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb "
                    "OR pg_has_role(current_user, c.relowner, 'MEMBER') "
                    "FROM pg_roles JOIN pg_class c ON c.oid = 'public.auth_accounts'::regclass "
                    "WHERE rolname = current_user"
                )
            )
        if privileged is not False:
            raise RuntimeError("The application requires a restricted database role")
