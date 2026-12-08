from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class PolicyVersion(Base):
    __tablename__ = "institutional_policy_versions"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("series_id", "version"),
        tenant_link("institutional_policy_versions", "previous_id"),
        tenant_link("identity_memberships", "owner_id"),
        tenant_link("identity_memberships", "approver_id"),
        tenant_link("faculties", "faculty_id"),
        tenant_link("departments", "department_id"),
        tenant_link("academic_programs", "program_id"),
        tenant_link("semesters", "semester_id"),
        CheckConstraint(
            "num_nonnulls(faculty_id, department_id, program_id) <= 1",
            name="organizational_scope",
        ),
        CheckConstraint("starts_on < ends_before", name="date_range"),
        CheckConstraint("owner_id <> approver_id", name="distinct_reviewer"),
        CheckConstraint("priority >= 0 AND version >= 1", name="positive_sequence"),
        CheckConstraint(
            "category <> 'negotiable_conflicts' OR ("
            "(jsonb_typeof(payload->'budget') = 'number' AND "
            "payload->>'budget' IN ('0', '1', '2', '3', '4', '5')) IS TRUE)",
            name="negotiable_budget",
        ),
        Index("ix_policy_effective_lookup", "tenant_id", "category", "starts_on", "ends_before"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    series_id: Mapped[UUID]
    version: Mapped[int]
    previous_id: Mapped[UUID | None]
    owner_id: Mapped[UUID]
    approver_id: Mapped[UUID]
    category: Mapped[str] = mapped_column(String(32))
    faculty_id: Mapped[UUID | None]
    department_id: Mapped[UUID | None]
    program_id: Mapped[UUID | None]
    semester_id: Mapped[UUID | None]
    starts_on: Mapped[date]
    ends_before: Mapped[date]
    priority: Mapped[int]
    source: Mapped[str] = mapped_column(String(500))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PolicyDecision(Base):
    __tablename__ = "institutional_policy_decisions"
    __table_args__ = (
        tenant_key("policy_id", "sequence"),
        tenant_link("institutional_policy_versions", "policy_id"),
        tenant_link("institutional_policy_versions", "replacement_id"),
        tenant_link("identity_memberships", "actor_id"),
        CheckConstraint("sequence > 0", name="positive_sequence"),
        CheckConstraint(
            "action IN ('draft', 'submit', 'approve', 'reject', 'activate', 'supersede', 'expire')",
            name="action",
        ),
        CheckConstraint(
            "(action = 'supersede' AND replacement_id IS NOT NULL AND cutoff IS NOT NULL) OR "
            "(action <> 'supersede' AND replacement_id IS NULL AND cutoff IS NULL)",
            name="replacement",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    policy_id: Mapped[UUID]
    actor_id: Mapped[UUID]
    sequence: Mapped[int]
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(1000))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    replacement_id: Mapped[UUID | None]
    cutoff: Mapped[date | None]
