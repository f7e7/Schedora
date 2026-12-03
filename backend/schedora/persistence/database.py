from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from schedora.config import Settings


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Database:
    def __init__(self, settings: Settings, *, url: SecretStr | None = None) -> None:
        self.engine: Engine = create_engine(
            (url or settings.database_url).get_secret_value(),
            pool_pre_ping=True,
            pool_timeout=5,
            hide_parameters=True,
            connect_args={"connect_timeout": 3, "options": "-c timezone=UTC"},
        )
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        with self.sessions.begin() as session:
            yield session

    @contextmanager
    def tenant_transaction(
        self, tenant_id: UUID, *, repeatable_read: bool = False
    ) -> Iterator[Session]:
        with self.transaction() as session:
            if repeatable_read:
                session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            session.execute(
                text("SELECT set_config('schedora.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            yield session

    def assert_runtime_role(self, expected: str) -> None:
        with self.engine.connect() as connection:
            role = connection.execute(
                text(
                    "SELECT rolname, rolsuper, rolbypassrls, rolinherit "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            ).one()
            if role.rolname != expected or role.rolsuper or role.rolbypassrls or role.rolinherit:
                raise RuntimeError(f"database connection requires the restricted {expected} role")

    def ping(self) -> None:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    def close(self) -> None:
        self.engine.dispose()
