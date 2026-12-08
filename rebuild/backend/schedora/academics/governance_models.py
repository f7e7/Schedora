from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class GovernanceRound(Base):
    __tablename__ = "governance_rounds"
    __table_args__ = (
        tenant_key("semester_id", "id"),
        tenant_link("scheduling_jobs", "semester_id", "id", target=("semester_id", "id")),
        tenant_link(
            "semester_snapshots", "semester_id", "snapshot_id", target=("semester_id", "id")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    snapshot_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DepartmentSelection(Base):
    __tablename__ = "department_selections"
    __table_args__ = (
        tenant_key("semester_id", "round_id", "department_id", "version"),
        tenant_link("governance_rounds", "semester_id", "round_id", target=("semester_id", "id")),
        tenant_link("departments", "department_id"),
        tenant_link(
            "scheduling_alternatives",
            "semester_id",
            "round_id",
            "alternative_id",
            "revision_id",
            target=("semester_id", "job_id", "id", "revision_id"),
        ),
        CheckConstraint("version > 0", name="version"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    round_id: Mapped[UUID]
    department_id: Mapped[UUID]
    version: Mapped[int]
    alternative_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    reason: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UniversityComposite(Base):
    __tablename__ = "university_composites"
    __table_args__ = (
        tenant_key("semester_id", "round_id", "id", "revision_id"),
        CheckConstraint(
            "revision_id IS NULL OR ("
            "validation->'valid' = 'true'::jsonb "
            "AND validation->'complete' = 'true'::jsonb "
            "AND validation->'within_negotiable_budget' = 'true'::jsonb "
            "AND coverage->'missing_departments' = '[]'::jsonb "
            "AND coverage->'missing_occurrences' = '[]'::jsonb "
            "AND coverage->'duplicate_occurrences' = '[]'::jsonb) IS TRUE",
            name="valid_revision",
        ),
        tenant_link("governance_rounds", "semester_id", "round_id", target=("semester_id", "id")),
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    round_id: Mapped[UUID]
    revision_id: Mapped[UUID | None]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    selection_pins: Mapped[list[JsonValue]] = mapped_column(JSONB)
    placements: Mapped[list[JsonValue]] = mapped_column(JSONB)
    validation: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    coverage: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class PresidentialSubmission(Base):
    __tablename__ = "presidential_submissions"
    __table_args__ = (
        tenant_key("semester_id", "id", "revision_id"),
        tenant_key("semester_id", "composite_id"),
        tenant_link(
            "university_composites",
            "semester_id",
            "round_id",
            "composite_id",
            "revision_id",
            target=("semester_id", "round_id", "id", "revision_id"),
        ),
        tenant_link("governance_rounds", "semester_id", "round_id", target=("semester_id", "id")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    round_id: Mapped[UUID]
    composite_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PresidentialDecision(Base):
    __tablename__ = "presidential_decisions"
    __table_args__ = (
        tenant_key("semester_id", "submission_id"),
        tenant_key("semester_id", "submission_id", "id", "action"),
        tenant_link(
            "presidential_submissions",
            "semester_id",
            "submission_id",
            "revision_id",
            target=("semester_id", "id", "revision_id"),
        ),
        CheckConstraint("action IN ('approve', 'reject', 'request_revision')", name="action"),
        CheckConstraint(
            "action = 'approve' OR length(btrim(reason)) > 0 AND reason IS NOT NULL", name="reason"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    submission_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
