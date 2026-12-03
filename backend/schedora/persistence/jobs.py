from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from schedora.application.jobs import JobAddress, JobKind, JobStatus, TenantContext
from schedora.persistence.database import Base, Database


class JobRow(Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_background_jobs_tenant_id"),
        UniqueConstraint("tenant_id", "actor_id", "kind", "idempotency_key", name="uq_job_intent"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="job_status",
        ),
        Index("ix_jobs_dispatch", "status", "dispatch_after"),
        Index("ix_jobs_deadline", "status", "deadline_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID]
    actor_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dispatch_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(40))


class JobStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    def submit(
        self,
        tenant: TenantContext,
        kind: JobKind,
        idempotency_key: str,
        *,
        transaction: Session | None = None,
    ) -> JobAddress:
        if not idempotency_key.strip() or len(idempotency_key) > 128:
            raise ValueError("idempotency key must contain 1 to 128 characters")
        now = datetime.now(UTC)
        statement = (
            insert(JobRow)
            .values(
                id=uuid4(),
                tenant_id=tenant.tenant_id,
                actor_id=tenant.actor_id,
                kind=kind,
                idempotency_key=idempotency_key,
                status=JobStatus.QUEUED,
                created_at=now,
                dispatch_after=now,
            )
            .on_conflict_do_nothing(constraint="uq_job_intent")
            .returning(JobRow.id)
        )
        context = (
            self.database.tenant_transaction(tenant.tenant_id)
            if transaction is None
            else nullcontext(transaction)
        )
        with context as session:
            job_id = session.scalar(statement)
            if job_id is None:
                job_id = session.scalars(
                    select(JobRow.id).filter_by(
                        tenant_id=tenant.tenant_id,
                        actor_id=tenant.actor_id,
                        kind=kind,
                        idempotency_key=idempotency_key,
                    )
                ).one()
        return JobAddress(tenant.tenant_id, job_id)

    def status(self, address: JobAddress) -> JobStatus | None:
        with self.database.tenant_transaction(address.tenant_id) as session:
            job = self._find(session, address)
            return JobStatus(job.status) if job else None

    def cancel(self, address: JobAddress, *, transaction: Session | None = None) -> bool:
        context = (
            self.database.tenant_transaction(address.tenant_id)
            if transaction is None
            else nullcontext(transaction)
        )
        with context as session:
            job = self._find(session, address, lock=True)
            if job is None or job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                return False
            job.status = JobStatus.CANCELLED
            job.finished_at = datetime.now(UTC)
            return True

    def reserve_dispatch(
        self,
        batch_size: int,
        redispatch_seconds: int,
        *,
        tenant_id: UUID | None = None,
    ) -> list[JobAddress]:
        now = datetime.now(UTC)
        context = (
            self.database.transaction()
            if tenant_id is None
            else self.database.tenant_transaction(tenant_id)
        )
        with context as session:
            statement = (
                select(JobRow)
                .where(JobRow.status == JobStatus.QUEUED, JobRow.dispatch_after <= now)
                .order_by(JobRow.dispatch_after, JobRow.id)
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
            if tenant_id is not None:
                statement = statement.where(JobRow.tenant_id == tenant_id)
            jobs = session.scalars(statement).all()
            for job in jobs:
                job.dispatch_after = now + timedelta(seconds=redispatch_seconds)
            return [JobAddress(job.tenant_id, job.id) for job in jobs]

    def expire_running(self, *, tenant_id: UUID | None = None) -> None:
        now = datetime.now(UTC)
        statement = update(JobRow).where(
            JobRow.status == JobStatus.RUNNING, JobRow.deadline_at <= now
        )
        context = (
            self.database.transaction()
            if tenant_id is None
            else self.database.tenant_transaction(tenant_id)
        )
        if tenant_id is not None:
            statement = statement.where(JobRow.tenant_id == tenant_id)
        with context as session:
            session.execute(
                statement.values(
                    status=JobStatus.FAILED,
                    finished_at=now,
                    failure_code="time_limit",
                )
            )

    def claim(
        self, address: JobAddress, hard_limit_seconds: int
    ) -> tuple[TenantContext, JobKind] | None:
        with self.database.tenant_transaction(address.tenant_id) as session:
            job = self._find(session, address, lock=True)
            if job is None or job.status != JobStatus.QUEUED:
                return None
            job.status = JobStatus.RUNNING
            job.deadline_at = datetime.now(UTC) + timedelta(seconds=hard_limit_seconds)
            return TenantContext(job.tenant_id, job.actor_id), JobKind(job.kind)

    def finish(self, address: JobAddress, failure_code: str | None = None) -> None:
        now = datetime.now(UTC)
        with self.database.tenant_transaction(address.tenant_id) as session:
            job = self._find(session, address, lock=True)
            if job is None or job.status != JobStatus.RUNNING:
                return
            if job.deadline_at and job.deadline_at <= now:
                failure_code = "time_limit"
            job.status = JobStatus.FAILED if failure_code else JobStatus.SUCCEEDED
            job.finished_at = now
            job.failure_code = failure_code

    @staticmethod
    def _find(session: Session, address: JobAddress, *, lock: bool = False) -> JobRow | None:
        statement = select(JobRow).filter_by(id=address.job_id, tenant_id=address.tenant_id)
        return session.scalar(statement.with_for_update() if lock else statement)
