from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class SchedulingAlternative(Base):
    __tablename__ = "scheduling_alternatives"
    __table_args__ = (
        tenant_key("job_id", "rank"),
        tenant_key("semester_id", "job_id", "id", "revision_id"),
        tenant_link("scheduling_jobs", "semester_id", "job_id", target=("semester_id", "id")),
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
        CheckConstraint("rank >= 1", name="rank"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    job_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    rank: Mapped[int]
    evidence: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    score: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class SchedulingJob(Base):
    __tablename__ = "scheduling_jobs"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_key("actor_id", "idempotency_key"),
        tenant_link(
            "semester_snapshots", "semester_id", "snapshot_id", target=("semester_id", "id")
        ),
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
        CheckConstraint("state IN ('queued', 'running', 'finished')", name="state"),
        CheckConstraint(
            "(state = 'running' AND active_attempt_id IS NOT NULL AND lease_until IS NOT NULL) "
            "OR (state <> 'running' AND active_attempt_id IS NULL AND lease_until IS NULL)",
            name="lease",
        ),
        CheckConstraint(
            "(state = 'finished') = (completed_at IS NOT NULL AND result IS NOT NULL)",
            name="terminal",
        ),
        CheckConstraint(
            "CASE WHEN COALESCE(configuration->'partial' = 'true'::jsonb, false) "
            "THEN revision_id IS NULL "
            "ELSE COALESCE(result->'partial_plan', 'null'::jsonb) = 'null'::jsonb END",
            name="partial_isolation",
        ),
        Index("ix_scheduling_jobs_ready", "tenant_id", "state", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    snapshot_id: Mapped[UUID]
    snapshot_digest: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    configuration: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(12))
    attempts: Mapped[int]
    active_attempt_id: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    revision_id: Mapped[UUID | None]


class SchedulingAttempt(Base):
    __tablename__ = "scheduling_attempts"
    __table_args__ = (
        tenant_link("scheduling_jobs", "job_id"),
        tenant_key("job_id", "sequence"),
        tenant_key("job_id", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    job_id: Mapped[UUID]
    sequence: Mapped[int]
    worker_id: Mapped[UUID]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    termination_reason: Mapped[str | None] = mapped_column(String(64))


class SchedulingEvent(Base):
    __tablename__ = "scheduling_events"
    __table_args__ = (
        tenant_link("scheduling_jobs", "job_id"),
        tenant_link("scheduling_attempts", "job_id", "attempt_id", target=("job_id", "id")),
        tenant_key("job_id", "sequence"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    job_id: Mapped[UUID]
    actor_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="RESTRICT")
    )
    attempt_id: Mapped[UUID | None]
    event: Mapped[str] = mapped_column(String(32))
    sequence: Mapped[int]
    reason: Mapped[str | None] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
