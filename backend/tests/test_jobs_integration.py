import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, update

from schedora.application.jobs import JobAddress, JobKind, JobStatus, TenantContext
from schedora.config import Settings
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobRow, JobStore

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_INTEGRATION_TESTS") != "1",
        reason="requires running Compose PostgreSQL, Redis, worker, and dispatcher",
    ),
]


@pytest.fixture
def job_environment() -> Iterator[tuple[Database, JobStore, TenantContext]]:
    database = Database(Settings())  # type: ignore[call-arg]
    tenant = TenantContext(uuid4(), uuid4())
    try:
        yield database, JobStore(database), tenant
    finally:
        with database.transaction() as session:
            session.execute(delete(JobRow).where(JobRow.tenant_id == tenant.tenant_id))
        database.close()


def test_dispatch_executes_idempotent_tenant_job(
    job_environment: tuple[Database, JobStore, TenantContext],
) -> None:
    _, jobs, tenant = job_environment

    def submit(_: int) -> JobAddress:
        return jobs.submit(tenant, JobKind.HEALTH_PROBE, "test-replay")

    with ThreadPoolExecutor(max_workers=4) as executor:
        addresses = set(executor.map(submit, range(8)))
    assert len(addresses) == 1
    address = addresses.pop()
    alien = JobAddress(uuid4(), address.job_id)
    assert jobs.status(alien) is None
    assert not jobs.cancel(alien)
    assert jobs.claim(alien, 10) is None

    deadline = monotonic() + 35
    while jobs.status(address) in (JobStatus.QUEUED, JobStatus.RUNNING) and monotonic() < deadline:
        sleep(0.2)
    assert jobs.status(address) == JobStatus.SUCCEEDED
    assert jobs.claim(address, 10) is None
    assert not jobs.cancel(address)


def test_cancellation_and_timeout_prevent_late_completion(
    job_environment: tuple[Database, JobStore, TenantContext],
) -> None:
    database, jobs, tenant = job_environment
    cancelled = JobAddress(tenant.tenant_id, uuid4())
    expired = JobAddress(tenant.tenant_id, uuid4())
    now = datetime.now(UTC)
    # Keep these two test jobs outside the dispatch window before claiming them directly.
    with database.transaction() as session:
        for key, address in (("cancel", cancelled), ("expire", expired)):
            session.add(
                JobRow(
                    id=address.job_id,
                    tenant_id=tenant.tenant_id,
                    actor_id=tenant.actor_id,
                    kind=JobKind.HEALTH_PROBE,
                    status=JobStatus.QUEUED,
                    idempotency_key=key,
                    created_at=now,
                    dispatch_after=now + timedelta(hours=1),
                )
            )
    assert jobs.claim(cancelled, 10) is not None
    assert jobs.cancel(cancelled)
    jobs.finish(cancelled)
    assert jobs.status(cancelled) == JobStatus.CANCELLED

    assert jobs.claim(expired, 10) is not None
    with database.transaction() as session:
        session.execute(
            update(JobRow)
            .where(JobRow.id == expired.job_id)
            .values(deadline_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    jobs.expire_running()
    jobs.finish(expired)
    with database.transaction() as session:
        recorded = session.scalars(select(JobRow).where(JobRow.id == expired.job_id)).one()
        assert recorded.status == JobStatus.FAILED
        assert recorded.failure_code == "time_limit"
