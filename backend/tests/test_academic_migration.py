import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text

from schedora.application.jobs import JobKind, JobStatus, TenantContext
from schedora.config import Settings
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobRow, JobStore

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_INTEGRATION_TESTS") != "1",
        reason="requires a PostgreSQL development or CI server",
    ),
]

PREVIOUS_REVISION = "20261203_01"
ACADEMIC_REVISION = "20261203_02"


@pytest.fixture
def migration_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Database]:
    settings = Settings()  # type: ignore[call-arg]
    admin = Database(settings)
    name = f"test_migrations_{uuid4().hex}"
    # Generated database name uses only trusted hexadecimal characters.
    with admin.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    url = admin.engine.url.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("SCHEDORA_DATABASE_URL", url)
    database = Database(Settings())  # type: ignore[call-arg]
    try:
        yield database
    finally:
        database.close()
        with admin.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f"DROP DATABASE {name}"))
        admin.close()


def test_upgrade_preserves_phase02_jobs_and_reapplies_cleanly(migration_database: Database) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, PREVIOUS_REVISION)
    jobs = JobStore(migration_database)
    address = jobs.submit(TenantContext(uuid4(), uuid4()), JobKind.HEALTH_PROBE, "legacy")
    for previous_install in (True, False):
        command.upgrade(config, ACADEMIC_REVISION)
        assert inspect(migration_database.engine).has_table("input_snapshots")
        assert jobs.status(address) == JobStatus.QUEUED
        assert migration_database.engine.dialect.name == "postgresql"
        with migration_database.transaction() as session:
            assert session.scalar(select(JobRow.id)) == address.job_id
        if previous_install:
            command.downgrade(config, PREVIOUS_REVISION)
            assert not inspect(migration_database.engine).has_table("input_snapshots")

    command.upgrade(config, "head")
    command.check(config)
    assert jobs.status(address) == JobStatus.QUEUED
    assert inspect(migration_database.engine).has_table("tenant_memberships")
    command.downgrade(config, ACADEMIC_REVISION)
    assert not inspect(migration_database.engine).has_table("tenant_memberships")
    command.upgrade(config, "head")
    command.check(config)
    assert jobs.status(address) == JobStatus.QUEUED
